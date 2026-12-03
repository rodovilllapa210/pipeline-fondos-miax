"""Capa de acceso a datos del dashboard.

Separa la interfaz (app.py) del origen de los datos. Hay tres modos, elegidos con la
variable DASHBOARD_MODO (o el secreto del mismo nombre en Streamlit):

- demo:   CSV o Parquet tabular (por defecto, el fixture sintético de dashboard/fixtures).
- json:   carpeta local con los JSON de la etapa 3 (extraction/<fuente>/<AAAAMMDD>/*.json),
          útil para probar con extracciones reales descargadas sin pasar por Athena.
- athena: tabla del Glue Data Catalog consultada con Athena (solo lectura, consulta fija).

Todos los modos devuelven el mismo DataFrame normalizado (ver CONTRATO_DATOS.md), de modo
que la interfaz no sabe de dónde vienen los datos. Este módulo no depende de Streamlit
para poder probarlo con unittest.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import pandas as pd

DIRECTORIO = Path(__file__).resolve().parent
FIXTURE_POR_DEFECTO = DIRECTORIO / "fixtures" / "fondos_sinteticos.csv"

# Los diez campos financieros de DatosKID (structured_output/extractor_kid.py), en orden.
CAMPOS = (
    "isin",
    "nombre_producto",
    "nombre_clase",
    "gestora",
    "fecha_documento",
    "sri",
    "periodo_mantenimiento_anios",
    "gastos_corrientes_pct",
    "costes_entrada_pct",
    "costes_salida_pct",
)
CAMPOS_COSTES = ("gastos_corrientes_pct", "costes_entrada_pct", "costes_salida_pct")
CAMPOS_FLOAT = ("periodo_mantenimiento_anios",) + CAMPOS_COSTES
CAMPOS_TEXTO = ("isin", "nombre_producto", "nombre_clase", "gestora")

# Columnas de procedencia (no vienen de DatosKID sino de la ruta del fichero y del JSON).
COLUMNAS_PROCEDENCIA = (
    "fuente",          # carpeta normalizada de la gestora en el bucket (bestinver, azvalor...)
    "fecha_captura",   # carpeta AAAAMMDD de la ejecución, NO la fecha del documento
    "tipo_documento",  # datos_fundamentales | ficha_fondo
    "slug",
    "markdown_origen",
    "modelo",
)

NOMBRES_CAMPOS = {
    "isin": "ISIN",
    "nombre_producto": "Fondo",
    "nombre_clase": "Clase",
    "gestora": "Gestora (extraída)",
    "fecha_documento": "Fecha del documento",
    "sri": "SRI",
    "periodo_mantenimiento_anios": "Horizonte (años)",
    "gastos_corrientes_pct": "Gastos corrientes",
    "costes_entrada_pct": "Costes de entrada",
    "costes_salida_pct": "Costes de salida",
    "fuente": "Fuente",
    "fecha_captura": "Fecha de captura",
    "tipo_documento": "Tipo de documento",
    "slug": "Identificador del fichero",
    "markdown_origen": "Markdown de origen",
    "modelo": "Modelo",
}

ESTADOS = ("verificada", "no_verificada", "sin_comprobar", "sin_evidencia", "nulo")
NOMBRES_ESTADOS = {
    "verificada": "Evidencia verificada",
    "no_verificada": "Evidencia no encontrada en el texto",
    "sin_comprobar": "Evidencia sin comprobar",
    "sin_evidencia": "Valor sin evidencia",
    "nulo": "Dato ausente",
}

PATRON_ISIN = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
PATRON_IDENTIFICADOR = re.compile(r"^[A-Za-z0-9_]+$")
PATRON_RUTA = re.compile(
    r"(?:^|/)(?:markdown|extraction|download)/(?P<fuente>[^/]+)/(?P<fecha>\d{8})/"
    r"(?P<slug>.+?)_(?P<tipo>datos_fundamentales|ficha_fondo)\.\w+$"
)

NO_DISPONIBLE = "No disponible"


# --------------------------------------------------------------------------- configuración


@dataclass
class Config:
    modo: str = "demo"
    ruta: str | None = None
    region: str = "eu-west-3"
    athena_database: str = "pipeline_fondos"
    athena_tabla: str = "fondos_kid"
    athena_workgroup: str = "primary"
    athena_salida: str | None = None
    athena_limite: int = 5000
    cache_segundos: int = 3600

    @classmethod
    def desde_entorno(cls, secretos: dict | None = None) -> "Config":
        """Lee la configuración de los secretos de Streamlit y, si faltan, de variables de entorno."""
        secretos = secretos or {}

        def valor(nombre, defecto=None):
            if nombre in secretos and secretos[nombre] not in (None, ""):
                return str(secretos[nombre])
            return os.getenv(nombre, defecto)

        config = cls(
            modo=(valor("DASHBOARD_MODO", "demo") or "demo").strip().lower(),
            ruta=valor("DASHBOARD_RUTA"),
            region=valor("AWS_REGION", valor("AWS_DEFAULT_REGION", "eu-west-3")),
            athena_database=valor("ATHENA_DATABASE", "pipeline_fondos"),
            athena_tabla=valor("ATHENA_TABLA", "fondos_kid"),
            athena_workgroup=valor("ATHENA_WORKGROUP", "primary"),
            athena_salida=valor("ATHENA_SALIDA"),
            athena_limite=int(valor("ATHENA_LIMITE", "5000")),
            cache_segundos=int(valor("DASHBOARD_CACHE_SEGUNDOS", "3600")),
        )
        if config.modo not in ("demo", "json", "athena"):
            raise ValueError(f"DASHBOARD_MODO desconocido: {config.modo!r} (demo, json o athena)")
        return config


def cargar(config: Config) -> pd.DataFrame:
    """Carga y normaliza los datos según el modo configurado."""
    if config.modo == "demo":
        crudo = cargar_fichero(config.ruta or FIXTURE_POR_DEFECTO)
    elif config.modo == "json":
        if not config.ruta:
            raise ValueError("El modo json necesita DASHBOARD_RUTA con la carpeta de los JSON")
        crudo = cargar_json_dir(config.ruta)
    else:
        crudo = cargar_athena(config)
    return normalizar(crudo)


# --------------------------------------------------------------------------- orígenes


def cargar_fichero(ruta) -> pd.DataFrame:
    """CSV o Parquet con el esquema tabular de CONTRATO_DATOS.md."""
    ruta = Path(ruta)
    if not ruta.exists():
        raise FileNotFoundError(f"No existe el fichero de datos: {ruta}")
    if ruta.suffix.lower() == ".parquet":
        return pd.read_parquet(ruta)
    return pd.read_csv(ruta, dtype=str, keep_default_na=False, na_values=[""])


def info_ruta(clave: str | None) -> dict:
    """Extrae fuente, fecha de captura, slug y tipo de una clave del bucket."""
    if not clave:
        return {}
    coincidencia = PATRON_RUTA.search(str(clave).replace("\\", "/"))
    if not coincidencia:
        return {}
    return {
        "fuente": coincidencia["fuente"],
        "fecha_captura": coincidencia["fecha"],
        "slug": coincidencia["slug"],
        "tipo_documento": coincidencia["tipo"],
    }


def registro_desde_json(contenido: dict, clave: str | None = None) -> dict:
    """Aplana un JSON de la etapa 3 a una fila del esquema tabular.

    La procedencia sale de markdown_origen y, si falta, de la ruta del propio JSON.
    """
    if not isinstance(contenido, dict) or not isinstance(contenido.get("datos"), dict):
        raise ValueError("JSON sin el objeto 'datos'")
    datos = contenido["datos"]
    verificacion = contenido.get("verificacion_evidencias") or {}

    fila = info_ruta(clave)
    fila.update(info_ruta(contenido.get("markdown_origen")))
    fila["markdown_origen"] = contenido.get("markdown_origen")
    fila["modelo"] = contenido.get("modelo")
    for campo in CAMPOS:
        fila[campo] = datos.get(campo)
        fila[f"{campo}_evidencia"] = datos.get(f"{campo}_evidencia")
        fila[f"{campo}_verificada"] = verificacion.get(campo)
    return fila


def cargar_json_dir(ruta) -> pd.DataFrame:
    """Lee todos los JSON de una carpeta (recursivo). Los ilegibles se ignoran con aviso."""
    ruta = Path(ruta)
    if not ruta.is_dir():
        raise FileNotFoundError(f"No existe la carpeta de JSON: {ruta}")
    filas = []
    for fichero in sorted(ruta.rglob("*.json")):
        try:
            contenido = json.loads(fichero.read_text(encoding="utf-8-sig"))
            clave = fichero.relative_to(ruta.parent).as_posix()
            filas.append(registro_desde_json(contenido, clave))
        except (OSError, ValueError) as error:
            print(f"AVISO: se ignora {fichero}: {error}")
    return pd.DataFrame(filas)


def consulta_athena(config: Config) -> str:
    """Única consulta que lanza la web. No admite SQL del usuario: los identificadores
    vienen de la configuración del despliegue y se validan."""
    for nombre in (config.athena_database, config.athena_tabla):
        if not PATRON_IDENTIFICADOR.match(nombre or ""):
            raise ValueError(f"Identificador de Athena no válido: {nombre!r}")
    limite = max(1, min(int(config.athena_limite), 100_000))
    return f'SELECT * FROM "{config.athena_database}"."{config.athena_tabla}" LIMIT {limite}'


def cargar_athena(config: Config, cliente=None, espera_max: int = 60) -> pd.DataFrame:
    """Lanza la consulta fija en Athena y devuelve el resultado como DataFrame (texto).

    Con un volumen de decenas o cientos de filas basta con una consulta por carga; la
    app la cachea `cache_segundos` para no repetirla en cada interacción.
    """
    if cliente is None:
        import boto3  # solo se importa en modo athena

        cliente = boto3.client("athena", region_name=config.region)

    parametros = {
        "QueryString": consulta_athena(config),
        "QueryExecutionContext": {"Database": config.athena_database},
        "WorkGroup": config.athena_workgroup,
    }
    if config.athena_salida:
        parametros["ResultConfiguration"] = {"OutputLocation": config.athena_salida}
    ejecucion = cliente.start_query_execution(**parametros)["QueryExecutionId"]

    inicio = time.monotonic()
    pausa = 0.5
    while True:
        estado = cliente.get_query_execution(QueryExecutionId=ejecucion)["QueryExecution"]["Status"]
        if estado["State"] == "SUCCEEDED":
            break
        if estado["State"] in ("FAILED", "CANCELLED"):
            motivo = estado.get("StateChangeReason", "sin detalle")
            raise RuntimeError(f"La consulta de Athena ha terminado en {estado['State']}: {motivo}")
        if time.monotonic() - inicio > espera_max:
            cliente.stop_query_execution(QueryExecutionId=ejecucion)
            raise TimeoutError(f"La consulta de Athena supera {espera_max} s")
        time.sleep(pausa)
        pausa = min(pausa * 2, 4)

    columnas, filas = None, []
    paginador = cliente.get_paginator("get_query_results")
    for pagina in paginador.paginate(QueryExecutionId=ejecucion):
        resultado = pagina["ResultSet"]
        if columnas is None:
            columnas = [c["Name"] for c in resultado["ResultSetMetadata"]["ColumnInfo"]]
            datos = resultado["Rows"][1:]  # la primera fila de la primera página es la cabecera
        else:
            datos = resultado["Rows"]
        for fila in datos:
            filas.append([celda.get("VarCharValue") for celda in fila["Data"]])
    return pd.DataFrame(filas, columns=columnas or [])


# --------------------------------------------------------------------------- normalización


def _a_booleano(valor):
    if valor is None or (isinstance(valor, float) and pd.isna(valor)) or valor is pd.NA:
        return pd.NA
    if isinstance(valor, bool):
        return valor
    texto = str(valor).strip().lower()
    if texto in ("true", "1", "t", "si", "sí", "yes"):
        return True
    if texto in ("false", "0", "f", "no"):
        return False
    return pd.NA


def _a_fecha(serie: pd.Series) -> pd.Series:
    """Admite AAAAMMDD (carpetas del bucket) y AAAA-MM-DD (DatosKID y Athena)."""
    texto = serie.astype("string").str.strip().str.replace("-", "", regex=False).str.slice(0, 8)
    return pd.to_datetime(texto, format="%Y%m%d", errors="coerce")


def _texto(serie: pd.Series) -> pd.Series:
    serie = serie.astype("string").str.strip()
    return serie.mask(serie.isin(["", "None", "null", "nan", "NaN"]))


def estado_campo(valor, evidencia, verificada) -> str:
    """Mismos estados que utils/validar_extracciones.py, más 'sin_comprobar'."""
    if valor is None or valor is pd.NA or (not isinstance(valor, str) and pd.isna(valor)):
        return "nulo"
    if evidencia is None or evidencia is pd.NA or (isinstance(evidencia, float) and pd.isna(evidencia)) \
            or not str(evidencia).strip():
        return "sin_evidencia"
    if verificada is True:
        return "verificada"
    if verificada is False:
        return "no_verificada"
    return "sin_comprobar"


def normalizar(crudo: pd.DataFrame) -> pd.DataFrame:
    """Lleva cualquier origen al esquema común con tipos correctos y columnas derivadas.

    - Las columnas que falten se crean vacías (nulos visibles, nunca ceros).
    - Los porcentajes se mantienen en puntos porcentuales: 1.8 significa 1,8 %.
    - Se añaden clave_clase, etiqueta, estado_<campo> y contadores de calidad.
    """
    df = crudo.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]

    # Si Athena o el CSV traen la verificación como un JSON en una sola columna, se expande.
    if "verificacion_evidencias" in df.columns:
        expandida = df["verificacion_evidencias"].map(
            lambda v: v if isinstance(v, dict) else (json.loads(v) if isinstance(v, str) and v.strip() else {})
        )
        for campo in CAMPOS:
            columna = f"{campo}_verificada"
            if columna not in df.columns:
                df[columna] = expandida.map(lambda d, c=campo: d.get(c))
        df = df.drop(columns="verificacion_evidencias")

    # Procedencia a partir de markdown_origen si la tabla no la trae explícita.
    if "markdown_origen" in df.columns:
        info = df["markdown_origen"].map(info_ruta)
        for columna in ("fuente", "fecha_captura", "slug", "tipo_documento"):
            derivada = info.map(lambda d, c=columna: d.get(c))
            df[columna] = df[columna].where(df[columna].notna(), derivada) if columna in df.columns else derivada

    esperadas = list(COLUMNAS_PROCEDENCIA)
    for campo in CAMPOS:
        esperadas += [campo, f"{campo}_evidencia", f"{campo}_verificada"]
    for columna in esperadas:
        if columna not in df.columns:
            df[columna] = pd.NA

    for columna in list(CAMPOS_TEXTO) + ["fuente", "tipo_documento", "slug", "markdown_origen", "modelo"]:
        df[columna] = _texto(df[columna])
    df["isin"] = df["isin"].str.upper()
    df["fuente"] = df["fuente"].str.lower()
    df["tipo_documento"] = df["tipo_documento"].fillna("datos_fundamentales")

    df["fecha_documento"] = _a_fecha(df["fecha_documento"])
    df["fecha_captura"] = _a_fecha(df["fecha_captura"])

    sri = pd.to_numeric(df["sri"], errors="coerce")
    df["sri"] = sri.where(sri.between(1, 7) & (sri % 1 == 0)).astype("Int64")
    for columna in CAMPOS_FLOAT:
        df[columna] = pd.to_numeric(df[columna], errors="coerce").astype("Float64")

    for campo in CAMPOS:
        df[f"{campo}_evidencia"] = _texto(df[f"{campo}_evidencia"])
        df[f"{campo}_verificada"] = df[f"{campo}_verificada"].map(_a_booleano).astype("boolean")

    # Clave lógica: el ISIN identifica la clase; sin ISIN válido se usa fuente + slug del fichero,
    # que es único dentro de una fuente, para no fusionar clases distintas.
    isin_ok = df["isin"].fillna("").str.match(PATRON_ISIN)
    alternativa = df["fuente"].fillna("sin_fuente") + ":" + df["slug"].fillna("sin_slug")
    df["isin_valido"] = isin_ok.astype(bool)
    df["clave_clase"] = df["isin"].where(isin_ok, alternativa)

    nombre = df["nombre_producto"].fillna("Fondo sin nombre")
    clase = df["nombre_clase"].map(lambda c: f" · {c}" if isinstance(c, str) and c else "")
    df["etiqueta"] = nombre + clase + " (" + df["isin"].fillna("sin ISIN") + ")"

    for campo in CAMPOS:
        df[f"estado_{campo}"] = [
            estado_campo(v, e, (None if pd.isna(x) else bool(x)))
            for v, e, x in zip(df[campo], df[f"{campo}_evidencia"], df[f"{campo}_verificada"])
        ]
    estados = df[[f"estado_{c}" for c in CAMPOS]]
    df["campos_ausentes"] = (estados == "nulo").sum(axis=1).astype(int)
    df["evidencias_verificadas"] = (estados == "verificada").sum(axis=1).astype(int)
    df["evidencias_no_verificadas"] = (estados == "no_verificada").sum(axis=1).astype(int)

    return df.sort_values(["fuente", "nombre_producto", "nombre_clase", "fecha_captura"],
                          na_position="last").reset_index(drop=True)


def vista_actual(df: pd.DataFrame) -> pd.DataFrame:
    """Último registro por clase: mayor fecha de captura y, a igualdad, mayor fecha de documento.

    Solo KID (las fichas comerciales no tienen el esquema DatosKID)."""
    kid = df[df["tipo_documento"] == "datos_fundamentales"]
    ordenado = kid.sort_values(["fecha_captura", "fecha_documento"], na_position="first")
    return (ordenado.drop_duplicates("clave_clase", keep="last")
            .sort_values(["fuente", "nombre_producto", "nombre_clase"], na_position="last")
            .reset_index(drop=True))


# --------------------------------------------------------------------------- filtros y métricas


@dataclass
class Filtros:
    fuentes: list[str] = field(default_factory=list)
    gestoras: list[str] = field(default_factory=list)
    texto: str = ""
    sri: tuple[int, int] = (1, 7)
    incluir_sri_nulo: bool = True
    gastos_max: float | None = None
    incluir_gastos_nulos: bool = True
    horizonte: tuple[float, float] | None = None
    incluir_horizonte_nulo: bool = True


def filtrar(df: pd.DataFrame, filtros: Filtros) -> pd.DataFrame:
    """Aplica los filtros de la barra lateral. Los nulos se incluyen o excluyen explícitamente."""
    mascara = pd.Series(True, index=df.index)
    if filtros.fuentes:
        mascara &= df["fuente"].isin(filtros.fuentes)
    if filtros.gestoras:
        mascara &= df["gestora"].isin(filtros.gestoras)
    texto = filtros.texto.strip().lower()
    if texto:
        buscable = (df["nombre_producto"].fillna("") + " " + df["nombre_clase"].fillna("") + " "
                    + df["isin"].fillna("")).str.lower()
        mascara &= buscable.str.contains(texto, regex=False)

    def rango(serie, minimo, maximo, incluir_nulo):
        dentro = serie.between(minimo, maximo).fillna(False).astype(bool)
        return dentro | serie.isna() if incluir_nulo else dentro

    mascara &= rango(df["sri"], filtros.sri[0], filtros.sri[1], filtros.incluir_sri_nulo)
    if filtros.gastos_max is not None:
        mascara &= rango(df["gastos_corrientes_pct"], 0, filtros.gastos_max, filtros.incluir_gastos_nulos)
    elif not filtros.incluir_gastos_nulos:
        mascara &= df["gastos_corrientes_pct"].notna()
    if filtros.horizonte is not None:
        mascara &= rango(df["periodo_mantenimiento_anios"], filtros.horizonte[0], filtros.horizonte[1],
                         filtros.incluir_horizonte_nulo)
    elif not filtros.incluir_horizonte_nulo:
        mascara &= df["periodo_mantenimiento_anios"].notna()
    return df[mascara.astype(bool)]


def resumen(df: pd.DataFrame) -> dict:
    """Indicadores de la portada. Las medias solo usan registros con dato (los nulos no son 0)."""
    gastos = df["gastos_corrientes_pct"].dropna()
    return {
        "clases": int(df["clave_clase"].nunique()),
        "fondos": int(df[["fuente", "nombre_producto"]].dropna().drop_duplicates().shape[0]),
        "fuentes": int(df["fuente"].nunique()),
        "gestoras": int(df["gestora"].nunique()),
        "gastos_medios": float(gastos.mean()) if len(gastos) else None,
        "gastos_mediana": float(gastos.median()) if len(gastos) else None,
        "gastos_n": int(len(gastos)),
        "ultima_captura": df["fecha_captura"].max() if df["fecha_captura"].notna().any() else None,
        "ultimo_documento": df["fecha_documento"].max() if df["fecha_documento"].notna().any() else None,
    }


def distribucion_sri(df: pd.DataFrame) -> pd.DataFrame:
    """Número de clases por SRI 1-7 y fuente (incluye los SRI sin registros)."""
    filas = []
    for fuente, grupo in df.groupby(df["fuente"].fillna("sin fuente")):
        conteo = grupo["sri"].value_counts()
        for nivel in range(1, 8):
            filas.append({"fuente": fuente, "sri": nivel, "clases": int(conteo.get(nivel, 0))})
    return pd.DataFrame(filas, columns=["fuente", "sri", "clases"])


def calidad_por_campo(df: pd.DataFrame) -> pd.DataFrame:
    """Conteo de estados por campo (filas: campos; columnas: estados)."""
    filas = []
    for campo in CAMPOS:
        conteo = df[f"estado_{campo}"].value_counts()
        fila = {"campo": campo, "nombre": NOMBRES_CAMPOS[campo]}
        fila.update({estado: int(conteo.get(estado, 0)) for estado in ESTADOS})
        filas.append(fila)
    return pd.DataFrame(filas)


def incidencias(df: pd.DataFrame) -> pd.DataFrame:
    """Una fila por (registro, campo) con dato ausente o evidencia no verificada."""
    filas = []
    for _, registro in df.iterrows():
        for campo in CAMPOS:
            estado = registro[f"estado_{campo}"]
            if estado != "verificada":
                filas.append({
                    "etiqueta": registro["etiqueta"],
                    "fuente": registro["fuente"],
                    "fecha_captura": registro["fecha_captura"],
                    "campo": NOMBRES_CAMPOS[campo],
                    "estado": NOMBRES_ESTADOS[estado],
                })
    return pd.DataFrame(filas, columns=["etiqueta", "fuente", "fecha_captura", "campo", "estado"])


# --------------------------------------------------------------------------- formato


def es_nulo(valor) -> bool:
    try:
        return valor is None or bool(pd.isna(valor))
    except (TypeError, ValueError):
        return False


def fmt_numero(valor, decimales: int = 2) -> str:
    """Número con coma decimal y punto de miles (formato español)."""
    if es_nulo(valor):
        return NO_DISPONIBLE
    texto = f"{float(valor):,.{decimales}f}"
    return texto.replace(",", "§").replace(".", ",").replace("§", ".")


def fmt_pct(valor, decimales: int = 2) -> str:
    """1.8 -> '1,80 %'. El valor ya está en puntos porcentuales; nunca se multiplica por 100."""
    return NO_DISPONIBLE if es_nulo(valor) else f"{fmt_numero(valor, decimales)} %"


def fmt_anios(valor) -> str:
    if es_nulo(valor):
        return NO_DISPONIBLE
    numero = float(valor)
    texto = fmt_numero(numero, 0 if numero.is_integer() else 1)
    return f"{texto} año" if numero == 1 else f"{texto} años"


def fmt_fecha(valor) -> str:
    return NO_DISPONIBLE if es_nulo(valor) else pd.Timestamp(valor).strftime("%d/%m/%Y")


def fmt_texto(valor) -> str:
    return NO_DISPONIBLE if es_nulo(valor) or not str(valor).strip() else str(valor)


def fmt_sri(valor) -> str:
    return NO_DISPONIBLE if es_nulo(valor) else f"{int(valor)} / 7"


def fmt_campo(campo: str, valor) -> str:
    if campo in CAMPOS_COSTES:
        return fmt_pct(valor)
    if campo == "periodo_mantenimiento_anios":
        return fmt_anios(valor)
    if campo in ("fecha_documento", "fecha_captura"):
        return fmt_fecha(valor)
    if campo == "sri":
        return fmt_sri(valor)
    return fmt_texto(valor)


def nombre_fuente(fuente) -> str:
    return NO_DISPONIBLE if es_nulo(fuente) else str(fuente).replace("_", " ").replace("-", " ").title()


def clave_relativa(clave) -> str:
    """Nombre corto del fichero de origen para mostrar."""
    return NO_DISPONIBLE if es_nulo(clave) else PurePosixPath(str(clave)).name
