"""Publicación y catálogo sin AWS, con capturas sintéticas pequeñas."""

import copy
import json
import sys
from pathlib import Path
from unittest.mock import patch

from botocore.exceptions import ClientError

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

from athena_data_layer import app
from catalogo import columnas_glue, descriptor, registrar_particion
from procesar_s3 import CapturaIncompleta, procesar_captura
from soporte import GlueSimulado, SinAWS, error_aws
from test_procesar_s3 import S3Simulado
from transformar import convertir

FUENTE, FECHA, BUCKET = 'bestinver', '20261130', 'origen'
ORIGEN = f'extraction/{FUENTE}/{FECHA}/'
PDFS = f'download/{FUENTE}/{FECHA}/'


class TestIntegracion(SinAWS):
    def setUp(self):
        super().setUp()
        self.s3 = S3Simulado()
        self.glue = GlueSimulado(BUCKET)
        self.claves = [ORIGEN + f'{nombre}_datos_fundamentales.json' for nombre in ('a', 'b')]
        for clave in self.claves:
            self.s3.objetos[(BUCKET, clave)] = json.dumps({
                'datos': {'sri': 4, 'costes_entrada_pct': 0, 'costes_salida_pct': None},
                'verificacion_evidencias': {'sri': False},
                'markdown_origen': clave.replace('extraction/', 'markdown/').replace('.json', '.md'),
                'modelo': 'modelo-sintetico',
            }).encode()
            self.s3.objetos[(BUCKET, PDFS + clave.rsplit('/', 1)[-1].replace('.json', '.pdf'))] = b'%PDF simulado'
        self.evento = {'bucket': BUCKET, 'prefijo': FUENTE, 'fecha': FECHA, 'claves': self.claves,
                       'extraidos': self.claves[:1], 'omitidos': self.claves[1:], 'fallos': [],
                       'origen': ORIGEN, 'destino': ORIGEN}

    def procesar(self, **kwargs):
        return procesar_captura(self.s3, BUCKET, ORIGEN, glue=self.glue, **kwargs)

    def handler(self, evento=None):
        with patch.object(app.boto3, 'client', side_effect=lambda servicio: {'s3': self.s3, 'glue': self.glue}[servicio]):
            return app.handler(self.evento if evento is None else evento, None)

    def test_handler_conserva_extraccion_y_salida_serializable(self):
        resultado = self.handler()
        self.assertEqual({k: resultado[k] for k in self.evento}, self.evento)
        publicacion = resultado['publicacion']
        self.assertEqual(publicacion['registros'], 2)
        self.assertEqual(publicacion['parquet'], f's3://{BUCKET}/curated/fondos/{FUENTE}/{FECHA}/fondos.parquet')
        self.assertEqual(publicacion['estado'], 'publicado')
        self.assertTrue(publicacion['publicado'])
        self.assertEqual(publicacion['fallos'], [])
        json.dumps(resultado)

    def test_lote_parcial_se_omite_aunque_s3_tenga_todos_los_json(self):
        evento = {**self.evento, 'claves': self.claves[:1], 'extraidos': self.claves[:1], 'omitidos': []}
        resultado = self.handler(evento)
        self.assertEqual(resultado['claves'], evento['claves'])
        self.assertEqual(resultado['publicacion']['estado'], 'omitida_captura_incompleta')
        self.assertFalse(resultado['publicacion']['publicado'])
        self.assertIsNone(resultado['publicacion']['parquet'])
        self.assertEqual((self.s3.escrituras, self.glue.creadas), ([], 0))

    def test_falta_json_rechaza_publicacion_y_preserva_recuperacion(self):
        del self.s3.objetos[(BUCKET, self.claves[1])]
        with self.assertRaises(CapturaIncompleta):
            self.procesar()
        resultado = self.handler()
        self.assertEqual(resultado['publicacion']['estado'], 'omitida_captura_incompleta')
        self.assertEqual(self.s3.escrituras, [])

    def test_sin_pdf_referencia_o_json_inesperado_no_publica(self):
        for modo in ('sin-pdf', 'json-extra'):
            with self.subTest(modo=modo):
                copia = dict(self.s3.objetos)
                if modo == 'sin-pdf':
                    self.s3.objetos = {k: v for k, v in copia.items() if not k[1].startswith(PDFS)}
                else:
                    self.s3.objetos[(BUCKET, ORIGEN + 'informe.json')] = b'{"datos": {}}'
                with self.assertRaises(CapturaIncompleta):
                    self.procesar()
                self.assertEqual(self.s3.escrituras, [])
                self.s3.objetos = copia

    def test_fallo_extraccion_y_eventos_invalidos_no_crean_clientes(self):
        eventos = [None, {}, {**self.evento, 'fallos': [{'error': 'simulado'}]},
                   {**self.evento, 'claves': self.claves + self.claves},
                   {**self.evento, 'claves': ['extraction/azvalor/20261130/a_datos_fundamentales.json']},
                   {**self.evento, 'omitidos': []}, {**self.evento, 'reemplazar': True}]
        for evento in eventos:
            with self.subTest(evento=evento), patch.object(app.boto3, 'client') as cliente:
                with self.assertRaises(ValueError):
                    app.handler(evento, None)
                cliente.assert_not_called()

    def test_registro_glue_idempotente(self):
        primero = registrar_particion(self.glue, BUCKET, FUENTE, FECHA)
        segundo = registrar_particion(self.glue, BUCKET, FUENTE, FECHA)
        self.assertEqual((primero['estado'], segundo['estado']), ('creada', 'existente'))
        self.assertEqual(self.glue.creadas, 1)

    def test_metadatos_incompatibles_no_se_sobrescriben(self):
        registrar_particion(self.glue, BUCKET, FUENTE, FECHA)
        original = copy.deepcopy(self.glue.particiones)
        for campo, valor in [('Location', 's3://otro-bucket/carpeta/'), ('Columns', []),
                             ('InputFormat', 'otro-formato')]:
            with self.subTest(campo=campo):
                self.glue.particiones = copy.deepcopy(original)
                self.glue.particiones[(FUENTE, FECHA)]['StorageDescriptor'][campo] = valor
                antes = copy.deepcopy(self.glue.particiones)
                with self.assertRaisesRegex(ValueError, 'incompatibles'):
                    registrar_particion(self.glue, BUCKET, FUENTE, FECHA)
                self.assertEqual(self.glue.particiones, antes)
        self.glue.tabla['PartitionKeys'].reverse()
        with self.assertRaisesRegex(ValueError, 'incompatible'):
            registrar_particion(self.glue, BUCKET, FUENTE, FECHA)

    def test_create_concurrente_verifica_particion_ya_existente(self):
        def carrera(**kwargs):
            self.glue.particiones[(FUENTE, FECHA)] = kwargs['PartitionInput']
            raise error_aws('AlreadyExistsException', 'CreatePartition')
        with patch.object(self.glue, 'create_partition', side_effect=carrera):
            resultado = registrar_particion(self.glue, BUCKET, FUENTE, FECHA)
        self.assertEqual(resultado['estado'], 'existente')

    def test_recupera_registro_glue_pendiente_sin_reescribir_parquet(self):
        self.glue.fallo = error_aws('AccessDeniedException', 'CreatePartition')
        with self.assertRaises(ClientError):
            self.procesar()
        self.assertEqual(len(self.s3.escrituras), 1)
        self.glue.fallo = None
        resultado = self.procesar()
        self.assertEqual((resultado['estado'], resultado['particion']['estado']), ('reutilizado', 'creada'))
        self.assertEqual((len(self.s3.escrituras), self.glue.creadas), (1, 1))

    def test_handler_propaga_error_glue(self):
        with patch.object(self.glue, 'get_table', side_effect=error_aws('AccessDeniedException', 'GetTable')):
            with self.assertRaises(ClientError):
                self.handler()

    def test_fallo_lectura_etag_no_publica(self):
        with patch.object(self.s3, 'get_object', side_effect=error_aws('PreconditionFailed', 'GetObject')):
            with self.assertRaises(ClientError):
                self.procesar()
        self.assertEqual((self.s3.escrituras, self.glue.creadas), ([], 0))

    def test_fallo_escritura_condicional_no_registra_glue(self):
        with patch.object(self.s3, 'put_object', side_effect=error_aws('PreconditionFailed', 'PutObject')):
            with self.assertRaises(ClientError):
                self.procesar()
        self.assertEqual(self.glue.creadas, 0)

    def test_otro_parquet_en_destino_impide_filas_adicionales(self):
        self.s3.objetos[(BUCKET, f'curated/fondos/{FUENTE}/{FECHA}/otro.parquet')] = b'Parquet ajeno simulado'
        with self.assertRaisesRegex(ValueError, 'otros Parquet'):
            self.procesar()
        self.assertEqual((self.s3.escrituras, self.glue.creadas), ([], 0))

    def test_pdf_referencia_mutado_durante_lectura_impide_publicar(self):
        original = self.s3.get_object
        def mutar(**kwargs):
            resultado = original(**kwargs)
            self.s3.objetos[(BUCKET, PDFS + 'nuevo_datos_fundamentales.pdf')] = b'%PDF simulado nuevo'
            return resultado
        with patch.object(self.s3, 'get_object', side_effect=mutar):
            with self.assertRaisesRegex(ValueError, 'referencia cambiaron'):
                self.procesar()
        self.assertEqual(self.s3.escrituras, [])

    def test_recuento_historico_y_objetos_auxiliares(self):
        self.s3.objetos[(BUCKET, PDFS + '_manifiesto.json')] = b'[]'
        self.s3.objetos[(BUCKET, PDFS + 'fondo_ficha_fondo.pdf')] = b'%PDF ficha simulada'
        with self.assertRaises(CapturaIncompleta):
            self.procesar(registros_esperados=22)
        self.assertEqual(self.procesar(registros_esperados=2)['registros'], 2)

    def test_esquema_terraform_coincide_con_parquet(self):
        self.assertEqual(json.loads((BASE / 'columnas_glue.json').read_text(encoding='utf-8')), columnas_glue())

    def test_costes_y_verificaciones_no_se_reinterpretan(self):
        documento = {'datos': {'costes_entrada_pct': 0, 'costes_salida_pct': None,
                              'costes_entrada_pct_evidencia': 'Hasta el 1% en caso de salida anticipada'},
                     'verificacion_evidencias': {'costes_entrada_pct': False},
                     'estados_evidencias': {'costes_entrada_pct': 'verificada'},
                     'evidencias_recuperadas': ['costes_entrada_pct']}
        fila = convertir(documento, 'origen-sintetico')
        self.assertEqual(fila['costes_entrada_pct'], 0)
        self.assertIsNone(fila['costes_salida_pct'])
        self.assertTrue(fila['costes_entrada_pct_condicionado'])
        self.assertFalse(fila['costes_entrada_pct_verificada'])
        self.assertIsNone(fila['costes_salida_pct_verificada'])
