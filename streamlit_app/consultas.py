"""Consulta predefinida y proyección pública del dashboard; sin documentos originales."""

import math
import os
import re
import time
from dataclasses import dataclass

import boto3
import pandas as pd
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

CAMPOS = ('isin', 'nombre_producto', 'nombre_clase', 'gestora', 'fecha_documento', 'sri',
          'periodo_mantenimiento_anios', 'gastos_corrientes_pct', 'costes_entrada_pct', 'costes_salida_pct')
NUMERICOS = ('periodo_mantenimiento_anios', 'gastos_corrientes_pct', 'costes_entrada_pct', 'costes_salida_pct')
VERIFICACIONES = tuple(c + '_verificada' for c in CAMPOS)
CONDICIONES = tuple(c + '_condicionado' for c in NUMERICOS[1:])
BOOLEANOS = (*VERIFICACIONES, *CONDICIONES, 'isin_formato_valido', 'isin_duplicado_captura')
PUBLICAS = ('fuente', 'fecha_captura', *CAMPOS, 'modelo', 'campos_informados', *BOOLEANOS)
CSV_COLUMNAS = ('fuente', 'fecha_captura', *CAMPOS)
MAX_FILAS = 2000
CAPTURAS_POR_FUENTE = 5


class ErrorConsulta(RuntimeError):
    """Mensaje apto para la interfaz pública; nunca incluye errores brutos de AWS."""


@dataclass(frozen=True)
class Configuracion:
    region: str = 'eu-west-3'
    base: str = 'pipeline_fondos'
    tabla: str = 'fondos_kid'
    catalogo: str = 'AwsDataCatalog'
    workgroup: str = 'pipeline-fondos'

    @classmethod
    def entorno(cls):
        return cls(region=os.getenv('FUND_REGION', 'eu-west-3'),
                   base=os.getenv('FUND_DATABASE', 'pipeline_fondos'),
                   tabla=os.getenv('FUND_TABLE', 'fondos_kid'),
                   workgroup=os.getenv('FUND_WORKGROUP', 'pipeline-fondos'))


def sql_datos(config):
    # Configuración del operador, nunca texto SQL introducido por un visitante.
    if any(not re.fullmatch(r'[a-z][a-z0-9_]*', x) for x in (config.base, config.tabla)):
        raise ErrorConsulta('Configuración de tabla no válida.')
    tabla = f'"{config.base}"."{config.tabla}"'
    particiones = f'"{config.base}"."{config.tabla}$partitions"'
    columnas = ', '.join(f'f."{c}"' for c in PUBLICAS)
    return f'''WITH capturas AS (
      SELECT fuente, fecha_captura,
             dense_rank() OVER (PARTITION BY fuente ORDER BY fecha_captura DESC) AS orden
      FROM {particiones}
    )
    SELECT {columnas} FROM {tabla} f
    JOIN capturas c ON f.fuente = c.fuente AND f.fecha_captura = c.fecha_captura
    WHERE c.orden <= {CAPTURAS_POR_FUENTE}
    ORDER BY f.fuente, f.fecha_captura DESC, f.isin, f.nombre_producto
    LIMIT {MAX_FILAS + 1}'''


def convertir_filas(filas):
    # Se proyecta de nuevo por seguridad, incluso con dobles de prueba o cambios del proveedor.
    df = pd.DataFrame(filas).reindex(columns=PUBLICAS)
    for campo in PUBLICAS:
        if campo in BOOLEANOS:
            def booleano(valor):
                if pd.isna(valor):
                    return pd.NA
                if valor is True or valor == 'true':
                    return True
                if valor is False or valor == 'false':
                    return False
                raise ErrorConsulta('Los datos contienen un indicador no válido.')
            df[campo] = df[campo].map(booleano).astype('boolean')
        elif campo in (*NUMERICOS, 'sri', 'campos_informados'):
            try:
                df[campo] = pd.to_numeric(df[campo], errors='raise').astype(
                    'Int64' if campo in ('sri', 'campos_informados') else 'Float64')
                if any(not math.isfinite(float(x)) for x in df[campo].dropna()):
                    raise ValueError('no finito')
            except (TypeError, ValueError, OverflowError) as error:
                raise ErrorConsulta('Los datos contienen un número no válido.') from error
        elif campo == 'fecha_documento':
            try:
                df[campo] = pd.to_datetime(df[campo], format='%Y-%m-%d', errors='raise')
            except (ValueError, TypeError) as error:
                raise ErrorConsulta('Los datos contienen una fecha no válida.') from error
        else:
            df[campo] = df[campo].astype('string')
    if not df.empty and (df[['fuente', 'fecha_captura']].isna().any().any()
                         or not df.fecha_captura.str.fullmatch(r'[0-9]{8}').all()):
        raise ErrorConsulta('Las capturas no tienen una identificación válida.')
    return df


def leer_resultados(cliente, identificador):
    filas, token, vistos, primera = [], None, set(), True
    while True:
        parametros = {'QueryExecutionId': identificador, 'MaxResults': 1000}
        if token:
            parametros['NextToken'] = token
        pagina = cliente.get_query_results(**parametros)
        resultado = pagina['ResultSet']
        columnas = [c['Name'] for c in resultado['ResultSetMetadata']['ColumnInfo']]
        if tuple(columnas) != PUBLICAS:
            raise ErrorConsulta('El esquema analítico no coincide con el dashboard.')
        registros = resultado.get('Rows', [])
        if primera:
            if not registros or [c.get('VarCharValue') for c in registros[0]['Data']] != columnas:
                raise ErrorConsulta('La respuesta analítica no tiene una cabecera válida.')
            registros, primera = registros[1:], False
        for registro in registros:
            valores = registro['Data']
            if len(valores) != len(columnas):
                raise ErrorConsulta('La respuesta analítica está incompleta.')
            filas.append(dict(zip(columnas, (v.get('VarCharValue') for v in valores))))
            if len(filas) > MAX_FILAS:
                raise ErrorConsulta('Se ha superado el límite de registros del dashboard.')
        token = pagina.get('NextToken')
        if not token:
            return convertir_filas(filas)
        if token in vistos:
            raise ErrorConsulta('La paginación analítica no es válida.')
        vistos.add(token)


def cargar_datos(config=None, *, cliente=None, timeout=60, intervalo=1):
    config = config or Configuracion.entorno()
    sql = sql_datos(config)
    identificador, terminado = None, False
    try:
        cliente = cliente or boto3.client('athena', region_name=config.region,
                                         config=Config(connect_timeout=5, read_timeout=10,
                                                       retries={'total_max_attempts': 2}))
        identificador = cliente.start_query_execution(
            QueryString=sql, QueryExecutionContext={'Database': config.base, 'Catalog': config.catalogo},
            WorkGroup=config.workgroup)['QueryExecutionId']
        limite = time.monotonic() + timeout
        while time.monotonic() < limite:
            estado = cliente.get_query_execution(QueryExecutionId=identificador)['QueryExecution']['Status']['State']
            if estado == 'SUCCEEDED':
                terminado = True
                return leer_resultados(cliente, identificador)
            if estado in ('FAILED', 'CANCELLED'):
                terminado = True
                raise ErrorConsulta('La consulta no se ha completado. Reintente más tarde o contacte con el responsable.')
            time.sleep(min(intervalo, max(0, limite - time.monotonic())))
        raise ErrorConsulta('La consulta ha superado el tiempo de espera y se ha solicitado su cancelación.')
    except (BotoCoreError, ClientError) as error:
        raise ErrorConsulta('El servicio de consulta no está disponible. Contacte con el responsable.') from error
    finally:
        if identificador and not terminado:
            try:
                cliente.stop_query_execution(QueryExecutionId=identificador)
            except (BotoCoreError, ClientError):
                pass  # El timeout sigue siendo un error; nunca se informa éxito.


def seleccionar_capturas(df, elecciones=None):
    elecciones = elecciones or {}
    if df.empty:
        return df.copy()
    partes = []
    for fuente, filas in df.groupby('fuente', sort=True):
        fecha = elecciones.get(fuente, filas.fecha_captura.max())
        partes.append(filas[filas.fecha_captura == fecha])
    return pd.concat(partes, ignore_index=True)


def filtrar(df, *, fuentes=(), gestoras=(), isin='', nombre='', sris=(), gastos_max=None, periodo_min=None):
    mascara = pd.Series(True, index=df.index)
    for campo, valores in (('fuente', fuentes), ('gestora', gestoras), ('sri', sris)):
        if valores:
            mascara &= df[campo].isin(valores)
    for campo, texto in (('isin', isin), ('nombre_producto', nombre)):
        if texto.strip():
            mascara &= df[campo].str.contains(texto.strip(), case=False, regex=False, na=False)
    if gastos_max is not None:
        mascara &= df.gastos_corrientes_pct.le(gastos_max).fillna(False)
    if periodo_min is not None:
        mascara &= df.periodo_mantenimiento_anios.ge(periodo_min).fillna(False)
    return df.loc[mascara].copy()


def indicadores(df):
    return {'kids': len(df), 'fuentes': df.fuente.nunique(),
            'sri_medio': df.sri.mean(),
            'cobertura': 100 * df[list(CAMPOS)].notna().sum().sum() / (len(CAMPOS) * len(df)) if len(df) else pd.NA}


def exportar_csv(df):
    exportacion = df.reindex(columns=CSV_COLUMNAS).copy()
    for campo in exportacion.select_dtypes(include=['string', 'object']).columns:
        exportacion[campo] = exportacion[campo].map(
            lambda x: "'" + x if isinstance(x, str) and x.lstrip().startswith(('=', '+', '-', '@', '\t', '\r')) else x)
    return exportacion.to_csv(index=False).encode('utf-8-sig')
