"""Pruebas del scraper de Azvalor: sin red ni AWS (páginas reales guardadas y un S3 falso)."""

import hashlib
import json

import pytest

import descargar_kids_azvalor as az
from common import almacenamiento_s3 as alm
from conftest import SesionFalsa

FECHA = "20261129"
CARPETA = f"download/azvalor/{FECHA}"
FONDOS = "https://www.azvalor.com/fondos/"
FICHA_FI = "https://www.azvalor.com/fondos-de-inversion/azvalor-internacional/"
FICHA_PENSIONES = "https://www.azvalor.com/fondos-de-pensiones/global-value-fp/"
FICHA_EMPLEO = "https://www.azvalor.com/fondos-de-pensiones/azvalor-global-value-empleo/"
FICHA_LUX = "https://www.azvalor.com/sicavs/international-luxembourg-clase-i/"
PDF_LUX = ("https://www.azvalor.com/wp-content/uploads/2026/05/"
           "PRIIP_Azvalor-International_I-Acct.-EUR_LU1333146287_ES_20260506-v1.pdf")

# Menú reducido a las 4 fichas que tenemos guardadas (mezcla enlaces relativos y absolutos)
MENU = f"""<html><body><nav>
<a href="/fondos-de-inversion/">Fondos de inversión</a>
<a href="/fondos-de-inversion/azvalor-internacional/">Internacional</a>
<a href="{FICHA_PENSIONES}">Global Value FP</a>
<a href="{FICHA_EMPLEO}">Empleo</a>
<a href="/sicavs/international-luxembourg-clase-i/">Lux I</a>
<a href="/fondos-de-inversion/azvalor-internacional/">Internacional (repetido)</a>
<a href="https://www.otra-web.com/sicavs/x/">otra web</a>
</nav></body></html>"""


@pytest.fixture
def web(html_real, usar_sesion):
    """Sesión falsa con la web de Azvalor reducida a 4 fichas reales."""
    paginas = {
        az.BASE + "/robots.txt": (418, b""),  # igual que la web real: sin reglas
        az.BASE + "/fondos-de-inversion/": MENU,
        FICHA_FI: html_real("azvalor_fi.html"),
        FICHA_PENSIONES: html_real("azvalor_pensiones.html"),
        FICHA_EMPLEO: html_real("azvalor_empleo.html"),
        FICHA_LUX: html_real("azvalor_lux.html"),
    }
    sesion = SesionFalsa(paginas, redirecciones={FONDOS: az.BASE + "/fondos-de-inversion/"})
    return usar_sesion(az, sesion)


# --- piezas sueltas -------------------------------------------------------------------------

def test_slug_sin_acentos_ni_enies():
    assert az.slug("Azvalor Global Compañías FI") == "azvalor-global-companias-fi"
    assert az.slug("  Azvalor  Blue Chips (FI)! ") == "azvalor-blue-chips-fi"
    assert az.slug("Ñandú_Año") == "nandu-ano"


def test_nombre_fichero():
    assert az.nombre_fichero("Azvalor Internacional FI", None) == "azvalor-internacional-fi_datos_fundamentales.pdf"
    assert az.nombre_fichero("Azvalor International Luxembourg", "I") == \
        "azvalor-international-luxembourg_i_datos_fundamentales.pdf"


def test_nombre_fichero_solo_caracteres_validos():
    nombre = az.nombre_fichero("Fondo ñoño/ÁÉ & Co.", "Única")
    assert nombre.endswith("_datos_fundamentales.pdf")
    assert all(c in "abcdefghijklmnopqrstuvwxyz0123456789-_." for c in nombre)


def test_fecha_del_nombre_en_los_dos_formatos():
    assert az.fecha_del_nombre("DFP-Internacional-09.01.2026.pdf") == "2026-01-09"
    assert az.fecha_del_nombre("PRIIP_Azvalor_I-Acct.-EUR_LU1333146287_ES_20260506-v1.pdf") == "2026-05-06"
    assert az.fecha_del_nombre("sin-fecha.pdf") is None


@pytest.mark.parametrize("texto", ["Folleto simplificado (DFP)", "DDFP", "  Documento de  datos fundamentales "])
def test_enlaces_que_son_kid(texto):
    assert az.es_enlace_kid(texto)


@pytest.mark.parametrize("texto", ["Folleto completo", "Ficha del producto", "Informe Semestral"])
def test_enlaces_que_no_son_kid(texto):
    assert not az.es_enlace_kid(texto)


# --- parseo de páginas reales -----------------------------------------------------------------

def test_menu_real_tiene_14_fichas(html_real):
    fichas = az.parsear_menu(html_real("azvalor_fondos.html"), "https://www.azvalor.com/fondos-de-inversion/")
    assert len(fichas) == 14
    assert len(set(fichas)) == 14
    assert FICHA_FI in fichas and FICHA_LUX in fichas
    assert all(f.startswith("https://www.azvalor.com/") for f in fichas)


def test_menu_sin_nav_usa_el_respaldo(capsys):
    pagina = '<html><body><a href="/sicavs/blue-chips-lux-i/">Blue Chips</a></body></html>'
    assert az.parsear_menu(pagina, az.BASE) == ["https://www.azvalor.com/sicavs/blue-chips-lux-i/"]
    assert "respaldo" in capsys.readouterr().out


def test_ficha_de_fondo_de_inversion(html_real):
    doc = az.parsear_ficha(html_real("azvalor_fi.html"), FICHA_FI)
    assert doc["fondo"] == "Azvalor Internacional FI"
    assert doc["clase"] is None
    assert doc["isin"] == "ES0112611001"
    assert doc["url_pdf"] == "https://www.azvalor.com/wp-content/uploads/2026/01/DFP-Internacional-09.01.2026.pdf"
    assert doc["fecha_documento"] == "2026-01-09"


def test_ficha_de_pensiones_enlace_ddfp_sin_isin(html_real):
    doc = az.parsear_ficha(html_real("azvalor_pensiones.html"), FICHA_PENSIONES)
    assert doc["fondo"] == "Azvalor Global Value FP"
    assert doc["isin"] is None
    assert "DDFP-Global-Value" in doc["url_pdf"]
    assert doc["fecha_documento"] == "2026-09-30"


def test_ficha_de_luxemburgo_url_relativa_y_clase(html_real):
    doc = az.parsear_ficha(html_real("azvalor_lux.html"), FICHA_LUX)
    assert doc["url_pdf"] == PDF_LUX  # el href era relativo (/wp-content/...)
    assert doc["clase"] == "I"
    assert doc["fondo"] == "Azvalor International Luxembourg"  # sin la clase al final
    assert doc["isin"] == "LU1333146287"
    assert doc["fecha_documento"] == "2026-05-06"


def test_plan_de_empleo_no_publica_kid(html_real):
    doc = az.parsear_ficha(html_real("azvalor_empleo.html"), FICHA_EMPLEO)
    assert doc["fondo"] == "Azvalor Global Value Empleo"
    assert doc["url_pdf"] is None and doc["fecha_documento"] is None


def test_ficha_sin_el_contenedor_usa_el_respaldo(capsys):
    pagina = '<html><body><h1>Fondo X</h1><a href="/uploads/DFP-X-01.02.2026.pdf">DDFP</a></body></html>'
    doc = az.parsear_ficha(pagina, "https://www.azvalor.com/fondos-de-pensiones/x/")
    assert doc["url_pdf"] == "https://www.azvalor.com/uploads/DFP-X-01.02.2026.pdf"
    assert "respaldo" in capsys.readouterr().out


# --- manifiesto -------------------------------------------------------------------------------

def test_fila_y_metadatos_del_manifiesto():
    doc = {"fondo": "Fondo", "clase": "I", "isin": "LU0000000001", "url_pdf": "https://x/y.pdf",
           "url_ficha": "https://x/", "fecha_documento": None}
    fila = az.fila_manifiesto(doc, "download/azvalor/20261129/f_i_datos_fundamentales.pdf", b"%PDF-contenido")
    assert fila["sha256"] == hashlib.sha256(b"%PDF-contenido").hexdigest()
    assert fila["bytes"] == len(b"%PDF-contenido")
    assert fila["fecha_descarga"].endswith("+00:00")  # ISO en UTC
    meta = az.metadatos_s3(fila)
    assert meta["isin"] == "LU0000000001" and meta["gestora"] == "azvalor"
    assert set(meta) == {"url-origen", "isin", "gestora", "fecha-descarga", "sha256"}
    assert "isin" not in az.metadatos_s3({**fila, "isin": None})


# --- descarga completa con S3 falso -------------------------------------------------------------

def test_descarga_completa(web, s3_falso):
    resumen = az.descargar_documentos("bucket-prueba", "azvalor", FECHA, 0)

    esperadas = [
        f"{CARPETA}/azvalor-internacional-fi_datos_fundamentales.pdf",
        f"{CARPETA}/azvalor-global-value-fp_datos_fundamentales.pdf",
        f"{CARPETA}/azvalor-international-luxembourg_i_datos_fundamentales.pdf",
    ]
    assert resumen["claves"] == esperadas  # el plan de empleo no publica KID
    assert resumen["fallos"] == []
    assert {k: resumen[k] for k in ("bucket", "prefijo", "fecha")} == \
        {"bucket": "bucket-prueba", "prefijo": "azvalor", "fecha": FECHA}
    # los PDF son los únicos objetos .pdf; el manifiesto es un .json aparte (no lo listan las etapas 2 y 3)
    assert sorted(k for k in s3_falso.objetos if k.endswith(".pdf")) == sorted(esperadas)
    assert resumen["manifiesto"] == f"{CARPETA}/_manifiesto.json"
    assert resumen["manifiesto"] in s3_falso.objetos and resumen["manifiesto"] not in resumen["claves"]


def test_metadatos_de_los_objetos(web, s3_falso):
    az.descargar_documentos("bucket-prueba", "azvalor", FECHA, 0)
    lux = s3_falso.objetos[f"{CARPETA}/azvalor-international-luxembourg_i_datos_fundamentales.pdf"]
    assert lux["ContentType"] == "application/pdf"
    assert lux["Metadata"]["url-origen"] == PDF_LUX
    assert lux["Metadata"]["isin"] == "LU1333146287"
    assert lux["Metadata"]["gestora"] == "azvalor"
    assert lux["Metadata"]["sha256"] == hashlib.sha256(lux["Body"]).hexdigest()
    assert lux["Metadata"]["fecha-descarga"].endswith("+00:00")
    pensiones = s3_falso.objetos[f"{CARPETA}/azvalor-global-value-fp_datos_fundamentales.pdf"]
    assert "isin" not in pensiones["Metadata"]  # solo cuando se conoce


def test_manifiesto_en_s3(web, s3_falso):
    az.descargar_documentos("bucket-prueba", "azvalor", FECHA, 0)
    objeto = s3_falso.objetos[f"{CARPETA}/_manifiesto.json"]
    assert objeto["ContentType"] == "application/json"
    filas = json.loads(objeto["Body"].decode("utf-8"))
    assert [f["isin"] for f in filas] == ["ES0112611001", None, "LU1333146287"]
    lux = filas[2]
    assert set(lux) >= {"fondo", "clase", "isin", "url_origen", "clave_s3", "sha256", "bytes", "fecha_descarga"}
    assert lux["clase"] == "I" and lux["url_origen"] == PDF_LUX
    pdf = s3_falso.objetos[lux["clave_s3"]]
    assert lux["sha256"] == hashlib.sha256(pdf["Body"]).hexdigest()
    assert lux["bytes"] == len(pdf["Body"])


def test_user_agent_honesto_y_robots_primero(web, s3_falso):
    az.descargar_documentos("bucket-prueba", "azvalor", FECHA, 0)
    assert web.headers["User-Agent"] == "practica-master-miax/1.0"
    assert web.peticiones[0] == az.BASE + "/robots.txt"


def test_pdf_que_no_es_pdf_o_con_error_va_a_fallos(web, s3_falso):
    web.paginas[PDF_LUX] = (200, b"<html>Acepte las condiciones</html>")
    web.paginas["https://www.azvalor.com/wp-content/uploads/2026/01/DFP-Internacional-09.01.2026.pdf"] = (404, b"")
    resumen = az.descargar_documentos("bucket-prueba", "azvalor", FECHA, 0)
    assert {f["detalle"] for f in resumen["fallos"]} == {"descarga", "no es un PDF"}
    assert len(resumen["claves"]) == 1  # solo el de pensiones
    assert resumen["manifiesto"] in s3_falso.objetos  # el manifiesto se sube igualmente


def test_fallo_de_subida_a_s3(web, s3_falso):
    s3_falso.fallar_en = {f"{CARPETA}/azvalor-international-luxembourg_i_datos_fundamentales.pdf"}
    resumen = az.descargar_documentos("bucket-prueba", "azvalor", FECHA, 0)
    assert resumen["fallos"] == [{"fondo": "Azvalor International Luxembourg", "detalle": "subida S3"}]
    assert len(resumen["claves"]) == 2


def test_ficha_que_no_abre_va_a_fallos(web, s3_falso):
    web.paginas[FICHA_LUX] = (500, b"")
    resumen = az.descargar_documentos("bucket-prueba", "azvalor", FECHA, 0)
    assert resumen["fallos"] == [{"fondo": FICHA_LUX, "detalle": "página"}]
    assert len(resumen["claves"]) == 2


def test_robots_prohibe_el_listado(web, s3_falso):
    web.paginas[az.BASE + "/robots.txt"] = "User-agent: *\nDisallow: /fondos/\n"
    with pytest.raises(alm.ErrorEtapa, match="robots.txt"):
        az.descargar_documentos("bucket-prueba", "azvalor", FECHA, 0)
    assert s3_falso.objetos == {}


def test_robots_prohibe_una_ficha(web, s3_falso):
    web.paginas[az.BASE + "/robots.txt"] = "User-agent: *\nDisallow: /sicavs/\n"
    resumen = az.descargar_documentos("bucket-prueba", "azvalor", FECHA, 0)
    assert resumen["fallos"] == [{"fondo": FICHA_LUX, "detalle": "robots.txt"}]
    assert FICHA_LUX not in web.peticiones and len(resumen["claves"]) == 2


def test_tope_de_peticiones(web, s3_falso, monkeypatch):
    monkeypatch.setattr(az, "MAX_PETICIONES", 4)
    with pytest.raises(alm.ErrorEtapa, match="tope"):
        az.descargar_documentos("bucket-prueba", "azvalor", FECHA, 0)
    assert len(web.peticiones) == 4


def test_web_caida_es_error_de_etapa(usar_sesion, s3_falso):
    usar_sesion(az, SesionFalsa({az.BASE + "/robots.txt": (200, b"")}))  # /fondos/ da 404
    with pytest.raises(alm.ErrorEtapa, match="no se pudo abrir"):
        az.descargar_documentos("bucket-prueba", "azvalor", FECHA, 0)


def test_fecha_no_valida(web, s3_falso):
    with pytest.raises(ValueError):
        az.descargar_documentos("bucket-prueba", "azvalor", "2026-11-29", 0)


def test_main_devuelve_0_o_1(web, s3_falso):
    assert az.main(["--fecha", FECHA, "--delay", "0"]) == 0
    web.paginas[FICHA_LUX] = (500, b"")
    assert az.main(["--fecha", FECHA, "--delay", "0"]) == 1


# --- modo --solo-listar -------------------------------------------------------------------------

def test_solo_listar_no_usa_s3_ni_descarga_pdf(web, sin_s3, tmp_path, capsys):
    ruta = tmp_path / "carpeta" / "manifiesto.json"
    codigo = az.main(["--solo-listar", "--manifiesto-local", str(ruta), "--fecha", FECHA, "--delay", "0"])
    assert codigo == 0
    assert not any(p.endswith(".pdf") for p in web.peticiones)  # ningún PDF descargado
    filas = json.loads(ruta.read_text(encoding="utf-8"))
    assert [f["url_origen"] for f in filas][-1] == PDF_LUX
    assert len(filas) == 3
    assert all(f["sha256"] is None and f["bytes"] is None and f["fecha_descarga"] is None for f in filas)
    assert f"{CARPETA}/azvalor-international-luxembourg_i_datos_fundamentales.pdf" in capsys.readouterr().out


def test_solo_listar_devuelve_las_claves_previstas(web, sin_s3, tmp_path):
    resumen = az.descargar_documentos("bucket-prueba", "azvalor", FECHA, 0, True, str(tmp_path / "m.json"))
    assert len(resumen["claves"]) == 3 and resumen["manifiesto"] is None and resumen["fallos"] == []


def test_manifiesto_local_tambien_en_modo_normal(web, s3_falso, tmp_path):
    ruta = tmp_path / "m.json"
    az.descargar_documentos("bucket-prueba", "azvalor", FECHA, 0, False, str(ruta))
    assert json.loads(ruta.read_text(encoding="utf-8"))[0]["sha256"] is not None
