"""Contratos entre etapas con HTTP, S3, conversión y modelo simulados."""

import json
from pathlib import PurePosixPath
from unittest.mock import MagicMock

import app
import descargar_kids_bestinver as bestinver
from common import almacenamiento_s3 as alm
from conftest import SesionFalsa
from test_azvalor import CARPETA, FECHA, web  # noqa: F401 (fixture compartido)


def test_bestinver_conserva_sus_documentos_y_resumen(usar_sesion, s3_falso, monkeypatch):
    ficha = bestinver.BASE_URL + 'fondo-prueba/'
    pdf_kid = bestinver.BASE_URL + 'kid.pdf'
    pdf_ficha = bestinver.BASE_URL + 'ficha.pdf'
    sesion = SesionFalsa({
        bestinver.BASE_URL: f'<footer><a href="{ficha}">Fondo</a></footer>',
        ficha: f'<main><a href="{pdf_kid}">Datos fundamentales</a>'
               f'<a href="{pdf_ficha}">Ficha del fondo</a></main>',
    })
    usar_sesion(bestinver, sesion)
    monkeypatch.setattr(bestinver.time, 'sleep', lambda delay: None)
    resumen = app.handler({'fecha': FECHA, 'bucket': 'bucket-prueba', 'delay': 0}, None)
    assert resumen == {
        'bucket': 'bucket-prueba', 'prefijo': 'bestinver', 'fecha': FECHA,
        'carpeta': f'download/bestinver/{FECHA}',
        'claves': [f'download/bestinver/{FECHA}/fondo-prueba_datos_fundamentales.pdf',
                   f'download/bestinver/{FECHA}/fondo-prueba_ficha_fondo.pdf'],
        'fallos': [],
    }
    assert set(s3_falso.objetos) == set(resumen['claves'])
    assert sesion.peticiones == [bestinver.BASE_URL, ficha, pdf_kid, pdf_ficha]


def test_azvalor_encadena_markdown_y_extraccion_sin_servicios(web, s3_falso, monkeypatch):
    # Se ejecutan las funciones reales de orquestación, sustituyendo sus operaciones externas.
    from pdf_markdown import pdf_a_markdown as etapa2
    from structured_output import extractor_kid as etapa3

    resumen = app.handler({'prefijo': 'azvalor', 'fecha': FECHA,
                           'bucket': 'bucket-prueba', 'delay': 0}, None)
    assert set(resumen) >= {'bucket', 'prefijo', 'fecha', 'carpeta', 'claves', 'fallos'}
    assert resumen['carpeta'] == CARPETA
    assert resumen['fallos'] == []
    assert all(c.endswith('_datos_fundamentales.pdf') for c in resumen['claves'])
    assert resumen['manifiesto'] not in resumen['claves']
    json.dumps(resumen)  # La salida debe ser serializable por Lambda/Step Functions.

    def listar(s3, bucket, carpeta, extension):
        return sorted(k for k in s3.objetos
                      if str(PurePosixPath(k).parent) == carpeta and k.endswith(extension))

    monkeypatch.setattr(alm, 'listar_claves', listar)
    monkeypatch.setattr(alm, 'leer', lambda s3, bucket, clave: s3.objetos[clave]['Body'])
    monkeypatch.setattr(alm, 'existe', lambda s3, bucket, clave: clave in s3.objetos)
    convertir = MagicMock(return_value='ISIN: ES0112611001. Fondo simulado. SRI 4.')
    monkeypatch.setattr(etapa2, 'pdf_a_markdown', convertir)
    parametros = {k: resumen[k] for k in ('bucket', 'prefijo', 'fecha', 'claves')}
    markdown = etapa2.convertir_pdfs(**parametros)
    assert markdown['fallos'] == []
    assert convertir.call_count == len(resumen['claves']) == 2
    assert all(c.startswith(f'markdown/azvalor/{FECHA}/') for c in markdown['claves'])

    modelo = MagicMock()
    modelo.return_value.with_structured_output.return_value.invoke.return_value = etapa3.DatosKID(
        isin='ES0112611001', nombre_producto='Fondo simulado', gestora='Gestora simulada',
        sri=4, isin_evidencia='ISIN: ES0112611001',
    )
    monkeypatch.setattr(etapa3, 'ChatBedrockConverse', modelo)
    parametros = {k: markdown[k] for k in ('bucket', 'prefijo', 'fecha', 'claves')}
    extraccion = etapa3.extraer_kids(**parametros)
    assert extraccion['fallos'] == []
    assert len(extraccion['claves']) == 2
    assert all(c.startswith(f'extraction/azvalor/{FECHA}/') and
               c.endswith('_datos_fundamentales.json') for c in extraccion['claves'])
    for clave in extraccion['claves']:
        assert json.loads(s3_falso.objetos[clave]['Body'])['verificacion_evidencias'] == {'isin': True}
