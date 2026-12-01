"""Pruebas del handler de Lambda (app.py): elige el script según el prefijo del evento."""

import sys
import types

import pytest

import app
from common import almacenamiento_s3 as alm


@pytest.fixture
def llamadas(monkeypatch):
    """Sustituye los scripts de cada gestora por funciones que solo anotan con qué se les llama."""
    registro = []

    def falso(gestora):
        def descargar_documentos(**kwargs):
            registro.append((gestora, kwargs))
            return {"gestora": gestora, **kwargs, "claves": [], "fallos": []}
        return types.ModuleType(f"descargar_kids_{gestora}"), descargar_documentos

    for gestora in app.GESTORAS:
        modulo, funcion = falso(gestora)
        modulo.descargar_documentos = funcion
        monkeypatch.setitem(sys.modules, f"descargar_kids_{gestora}", modulo)
    return registro


@pytest.mark.parametrize("gestora", ["bestinver", "azvalor"])
def test_elige_el_script_segun_el_prefijo(llamadas, gestora):
    resultado = app.handler({"prefijo": gestora, "fecha": "20261129"}, None)
    assert [g for g, _ in llamadas] == [gestora]
    assert resultado["gestora"] == gestora
    assert llamadas[0][1] == {"bucket": alm.BUCKET_POR_DEFECTO, "prefijo": gestora, "fecha": "20261129", "delay": 1.0}


def test_sin_prefijo_usa_bestinver(llamadas):
    app.handler({}, None)
    assert llamadas[0][0] == "bestinver" and llamadas[0][1]["prefijo"] == "bestinver"
    assert llamadas[0][1]["fecha"] is None  # sin fecha ni time: la función usa hoy


def test_prefijo_desconocido_lista_las_gestoras_validas(llamadas):
    with pytest.raises(alm.ErrorEtapa) as error:
        app.handler({"prefijo": "pruebas"}, None)
    mensaje = str(error.value)
    assert "pruebas" in mensaje
    for gestora in ("bestinver", "azvalor"):
        assert gestora in mensaje
    assert llamadas == []


def test_prefijo_con_mayusculas_y_barra(llamadas):
    app.handler({"prefijo": "Azvalor/"}, None)
    assert llamadas[0][0] == "azvalor" and llamadas[0][1]["prefijo"] == "azvalor"


def test_no_se_puede_importar_un_modulo_arbitrario():
    with pytest.raises(alm.ErrorEtapa):
        app.modulo_de_gestora("os")
    with pytest.raises(alm.ErrorEtapa):
        app.modulo_de_gestora("../common")


def test_evento_de_eventbridge_scheduler(llamadas):
    app.handler({"time": "2026-11-26T06:00:00Z", "prefijo": "azvalor", "delay": 0.5}, None)
    gestora, kwargs = llamadas[0]
    assert gestora == "azvalor" and kwargs["fecha"] == "20261126" and kwargs["delay"] == 0.5


def test_evento_de_regla_programada_con_parametros_en_detail(llamadas):
    evento = {"source": "aws.events", "detail-type": "Scheduled Event", "time": "2026-11-26T23:30:00-02:00",
              "detail": {"prefijo": "azvalor", "bucket": "otro-bucket"}}
    app.handler(evento, None)
    gestora, kwargs = llamadas[0]
    assert gestora == "azvalor" and kwargs["bucket"] == "otro-bucket"
    assert kwargs["fecha"] == "20261127"  # 23:30 en -02:00 son las 01:30 UTC del día siguiente


def test_la_fecha_explicita_manda_sobre_time(llamadas):
    app.handler({"time": "2026-11-26T06:00:00Z", "fecha": "20261101", "prefijo": "azvalor"}, None)
    assert llamadas[0][1]["fecha"] == "20261101"


def test_sobre_de_lambda_destinations(llamadas):
    sobre = {"requestPayload": {"x": 1}, "responsePayload": {"prefijo": "azvalor", "fecha": "20261115"}}
    app.handler(sobre, None)
    assert llamadas[0][0] == "azvalor" and llamadas[0][1]["fecha"] == "20261115"


def test_hora_no_valida(llamadas):
    with pytest.raises(ValueError):
        app.handler({"time": "ayer", "prefijo": "azvalor"}, None)


def test_el_handler_funciona_con_los_scripts_reales(monkeypatch):
    """Sin falsear los módulos: el prefijo carga el script de verdad y se llama a su función."""
    import descargar_kids_azvalor
    import descargar_kids_bestinver

    for modulo in (descargar_kids_azvalor, descargar_kids_bestinver):
        monkeypatch.setattr(modulo, "descargar_documentos", lambda **kw: {"modulo": kw["prefijo"], "fallos": []})
    assert app.handler({"prefijo": "azvalor"}, None)["modulo"] == "azvalor"
    assert app.handler({}, None)["modulo"] == "bestinver"


@pytest.mark.parametrize("delay", [-1, "nan", "inf", "-inf", None, "no-numero"])
@pytest.mark.parametrize("gestora", ["bestinver", "azvalor"])
def test_delay_invalido_no_inicia_descargas(llamadas, delay, gestora):
    with pytest.raises(ValueError, match="delay"):
        app.handler({"prefijo": gestora, "delay": delay}, None)
    assert llamadas == []


@pytest.mark.parametrize("evento", [[], "azvalor", 1])
def test_evento_invalido(llamadas, evento):
    with pytest.raises(ValueError, match="evento"):
        app.handler(evento, None)
    assert llamadas == []
