"""Pruebas específicas con resultados sintéticos; todo acceso externo está bloqueado."""

import csv
import io
import socket
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import boto3
import pandas as pd
from botocore.client import BaseClient
from botocore.exceptions import ClientError

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
import consultas as q
from datos_demo import cargar_demo


def pagina(filas, cabecera=True, token=None):
    registros = [[{'VarCharValue': c} for c in q.PUBLICAS]] if cabecera else []
    for fila in filas:
        registros.append([{} if fila.get(c) is None else {'VarCharValue': str(fila[c])} for c in q.PUBLICAS])
    resultado = {'ResultSet': {'ResultSetMetadata': {'ColumnInfo': [{'Name': c, 'Type': 'varchar'} for c in q.PUBLICAS]},
                               'Rows': [{'Data': r} for r in registros]}}
    if token:
        resultado['NextToken'] = token
    return resultado


class TestDashboard(unittest.TestCase):
    def setUp(self):
        def prohibido(*args, **kwargs):
            raise AssertionError('Acceso externo sin simular')
        # asyncio en Windows necesita un socketpair local; solo se permite loopback literal.
        conectar_original = socket.socket.connect
        conectar_ex_original = socket.socket.connect_ex
        def conectar(sock, direccion):
            if isinstance(direccion, tuple) and direccion[0] in ('127.0.0.1', '::1'):
                return conectar_original(sock, direccion)
            return prohibido()
        def conectar_ex(sock, direccion):
            if isinstance(direccion, tuple) and direccion[0] in ('127.0.0.1', '::1'):
                return conectar_ex_original(sock, direccion)
            return prohibido()
        for atributo, funcion in (('connect', conectar), ('connect_ex', conectar_ex)):
            parche = patch.object(socket.socket, atributo, new=funcion)
            parche.start()
            self.addCleanup(parche.stop)
        for objeto, atributo in ((boto3, 'client'), (boto3.session.Session, 'client'),
                                 (BaseClient, '_make_api_call'), (socket, 'getaddrinfo')):
            parche = patch.object(objeto, atributo, side_effect=prohibido)
            parche.start()
            self.addCleanup(parche.stop)
        self.cliente = Mock()
        self.cliente.start_query_execution.return_value = {'QueryExecutionId': 'consulta-sintetica'}
        self.cliente.get_query_execution.return_value = {'QueryExecution': {'Status': {'State': 'SUCCEEDED'}}}
        self.cliente.get_query_results.return_value = pagina([
            {'fuente': 'alfa', 'fecha_captura': '20261130', 'costes_entrada_pct': '0',
             'sri': '4', 'isin_verificada': 'false', 'fecha_documento': '2026-10-01'}])

    def test_consulta_predefinida_paginacion_tipos_y_nulos(self):
        self.cliente.get_query_results.side_effect = [
            pagina([{'fuente': 'alfa', 'fecha_captura': '20261130', 'sri': '4', 'costes_entrada_pct': '0'}], token='siguiente'),
            pagina([{'fuente': 'beta', 'fecha_captura': '20261201', 'isin_verificada': 'false'}], cabecera=False)]
        df = q.cargar_datos(cliente=self.cliente)
        self.assertEqual(len(df), 2)
        self.assertEqual(df.loc[0, 'costes_entrada_pct'], 0)
        self.assertTrue(pd.isna(df.loc[1, 'costes_entrada_pct']))
        self.assertFalse(df.loc[1, 'isin_verificada'])
        self.assertEqual(df.sri.dtype, 'Int64')
        self.assertEqual(self.cliente.get_query_results.call_args.kwargs['NextToken'], 'siguiente')
        parametros = self.cliente.start_query_execution.call_args.kwargs
        self.assertEqual(parametros['WorkGroup'], 'pipeline-fondos')
        self.assertNotIn('ResultConfiguration', parametros)  # Se aplica la ubicación forzada del workgroup.
        self.assertNotIn('SELECT *', parametros['QueryString'])
        for prohibido in ('json_origen', 'markdown_origen', 'isin_evidencia'):
            self.assertNotIn(prohibido, parametros['QueryString'])

    def test_espera_estados_pendientes(self):
        self.cliente.get_query_execution.side_effect = [
            {'QueryExecution': {'Status': {'State': e}}} for e in ('QUEUED', 'RUNNING', 'SUCCEEDED')]
        with patch.object(q.time, 'sleep') as dormir:
            q.cargar_datos(cliente=self.cliente)
        self.assertEqual(dormir.call_count, 2)

    def test_consulta_fallida_no_expone_error_bruto(self):
        for estado in ('FAILED', 'CANCELLED'):
            with self.subTest(estado=estado):
                self.cliente.get_query_execution.return_value = {
                    'QueryExecution': {'Status': {'State': estado, 'StateChangeReason': 's3://privado/documento.pdf'}}}
                with self.assertRaises(q.ErrorConsulta) as error:
                    q.cargar_datos(cliente=self.cliente)
                self.assertNotIn('s3://', str(error.exception))
        self.cliente.get_query_results.assert_not_called()

    def test_timeout_cancela(self):
        with patch.object(q.time, 'monotonic', side_effect=[0, 61]):
            with self.assertRaisesRegex(q.ErrorConsulta, 'tiempo de espera'):
                q.cargar_datos(cliente=self.cliente)
        self.cliente.stop_query_execution.assert_called_once_with(QueryExecutionId='consulta-sintetica')

    def test_error_sdk_cancela_consulta_sin_filtrar_detalles(self):
        self.cliente.get_query_execution.side_effect = ClientError(
            {'Error': {'Code': 'AccessDenied', 'Message': 's3://privado/secretos'}}, 'GetQueryExecution')
        with self.assertRaises(q.ErrorConsulta) as error:
            q.cargar_datos(cliente=self.cliente)
        self.assertNotIn('privado', str(error.exception))
        self.cliente.stop_query_execution.assert_called_once()

    def test_esquema_inesperado_y_paginacion_ciclica_se_rechazan(self):
        respuesta = pagina([])
        respuesta['ResultSet']['ResultSetMetadata']['ColumnInfo'].append({'Name': 'json_origen'})
        self.cliente.get_query_results.return_value = respuesta
        with self.assertRaises(q.ErrorConsulta):
            q.cargar_datos(cliente=self.cliente)
        self.cliente.get_query_results.side_effect = [pagina([], token='x'), pagina([], False, 'x')]
        with self.assertRaisesRegex(q.ErrorConsulta, 'paginación'):
            q.cargar_datos(cliente=self.cliente)

    def test_limite_filas_no_trunca_silenciosamente(self):
        self.cliente.get_query_results.return_value = pagina(
            [{'fuente': 'alfa', 'fecha_captura': '20261130'}] * 3)
        with patch.object(q, 'MAX_FILAS', 2):
            with self.assertRaisesRegex(q.ErrorConsulta, 'límite'):
                q.cargar_datos(cliente=self.cliente)

    def test_ultima_captura_por_fuente_e_historico(self):
        datos = cargar_demo()
        actual = q.seleccionar_capturas(datos)
        self.assertEqual(len(actual), 6)
        self.assertEqual(actual.groupby('fuente').fecha_captura.nunique().tolist(), [1, 1])
        historico = q.seleccionar_capturas(datos, {'fuente-alfa': '20261120'})
        self.assertEqual(len(historico), 4)
        self.assertEqual(historico.loc[historico.fuente == 'fuente-alfa', 'sri'].tolist(), [6])

    def test_indicadores_dinamicos_y_filtros(self):
        actual = q.seleccionar_capturas(cargar_demo())
        kpi = q.indicadores(actual)
        self.assertEqual((kpi['kids'], kpi['fuentes'], kpi['sri_medio']), (6, 2, 3))
        self.assertAlmostEqual(kpi['cobertura'], 100 * actual[list(q.CAMPOS)].notna().sum().sum() / 60)
        self.assertEqual(len(q.filtrar(actual, gastos_max=0)), 2)
        self.assertEqual(len(q.filtrar(actual, fuentes=['fuente-alfa'], gestoras=['Gestora sintética'],
                                        isin='XX', nombre='SINTÉTICO', sris=[3], periodo_min=4)), 1)
        self.assertEqual(len(q.filtrar(actual, nombre='.*')), 0)  # Texto literal, no expresión regular.
        self.assertTrue(pd.isna(q.indicadores(actual.iloc[:0])['cobertura']))

    def test_csv_solo_datos_autorizados_y_escapa_formulas(self):
        datos = cargar_demo().iloc[:1].copy()
        datos['json_origen'] = 's3://privado/objeto.json'
        datos['isin_evidencia'] = 'Evidencia textual no exportable'
        datos['nombre_producto'] = '=HYPERLINK("https://example.invalid")'
        contenido = q.exportar_csv(datos).decode('utf-8-sig')
        filas = list(csv.DictReader(io.StringIO(contenido)))
        self.assertEqual(tuple(filas[0]), q.CSV_COLUMNAS)
        self.assertTrue(filas[0]['nombre_producto'].startswith("'="))
        self.assertNotIn('privado', contenido)
        self.assertNotIn('Evidencia textual', contenido)
        self.assertNotIn('modelo', filas[0])

    def test_proyeccion_y_configuracion_no_admiten_sql_arbitrario(self):
        df = q.convertir_filas([{'fuente': 'alfa', 'fecha_captura': '20261130', 'json_origen': 'privado'}])
        self.assertEqual(tuple(df.columns), q.PUBLICAS)
        with self.assertRaises(q.ErrorConsulta):
            q.sql_datos(q.Configuracion(tabla='fondos; DROP TABLE datos'))

    def test_arranque_y_navegacion_demo_sin_aws(self):
        from streamlit.testing.v1 import AppTest
        with patch.dict('os.environ', {'FUND_DEMO': '1'}):
            app = AppTest.from_file(str(BASE / 'app.py'), default_timeout=30).run()
            self.assertEqual(len(app.exception), 0)
            self.assertEqual(app.title[0].value, 'Fund Intelligence')
            self.assertEqual([x.label for x in app.tabs], ['Resumen', 'Explorador', 'Comparador', 'Trazabilidad y calidad'])
            self.assertEqual(app.metric[0].value, '6')
            for tabla in app.dataframe:
                self.assertNotIn('json_origen', tabla.value.columns)
                self.assertNotIn('isin_evidencia', tabla.value.columns)
            app.sidebar.selectbox[0].select('20261120').run()
            self.assertEqual(len(app.exception), 0)
            self.assertEqual(app.metric[0].value, '4')
            app.sidebar.text_input[1].set_value('Sin resultados').run()
            self.assertEqual(len(app.exception), 0)
            self.assertEqual(app.metric[0].value, '0')

    def test_filtros_reutilizan_cache_y_errores_ui_son_genericos(self):
        import streamlit as st
        from streamlit.testing.v1 import AppTest
        st.cache_data.clear()
        with patch.dict('os.environ', {'FUND_DEMO': '0'}), patch.object(q, 'cargar_datos', return_value=cargar_demo()) as carga:
            app = AppTest.from_file(str(BASE / 'app.py'), default_timeout=30).run()
            self.assertEqual(len(app.exception), 0)
            app.sidebar.text_input[0].set_value('XX').run()
            self.assertEqual(len(app.exception), 0)
            self.assertEqual(carga.call_count, 1)
        st.cache_data.clear()
        with patch.dict('os.environ', {'FUND_DEMO': '0'}), patch.object(q, 'cargar_datos', side_effect=RuntimeError('s3://privado/archivo.json')):
            app = AppTest.from_file(str(BASE / 'app.py'), default_timeout=30).run()
            self.assertEqual(len(app.exception), 0)
            self.assertEqual(len(app.error), 1)
            self.assertNotIn('s3://', app.error[0].value)


if __name__ == '__main__':
    unittest.main()
