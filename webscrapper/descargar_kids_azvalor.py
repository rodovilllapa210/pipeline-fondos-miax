"""
Descarga los KID (documentos de datos fundamentales) de los fondos de Azvalor y los guarda en S3.

Flujo:
  1. Lee robots.txt y abre https://www.azvalor.com/fondos/, cuyo menú lista las fichas de todos
     los productos (fondos de inversión, de pensiones y SICAV de Luxemburgo).
  2. En cada ficha lee el nombre, el ISIN y el enlace al KID. El texto del enlace cambia según el
     producto ("Folleto simplificado (DFP)", "DDFP" o "Documento de datos fundamentales") y la URL
     cambia en cada actualización, así que siempre se lee del HTML, nunca se construye.
     Un plan de empleo (Azvalor Global Value Empleo) no publica KID y se omite.
  3. Descarga cada PDF y lo sube a
         s3://<bucket>/download/<prefijo>/<AAAAMMDD>/<slug-fondo>[_<clase>]_datos_fundamentales.pdf
     con los metadatos url-origen, isin (si se conoce), gestora, fecha-descarga y sha256.
  4. Sube al lado un `_manifiesto.json` con una fila por documento.

Con --solo-listar no se usa S3 ni credenciales: no descarga ningún PDF, solo imprime lo que
descargaría y escribe el manifiesto en local (--manifiesto-local).

Las credenciales de AWS se toman de la configuración estándar (aws configure / aws login,
variables de entorno o perfil con AWS_PROFILE).

Uso:
    python descargar_kids_azvalor.py [--bucket curso-miax-pipeline-fondos]
                                     [--prefijo azvalor] [--fecha AAAAMMDD] [--delay 1.0]
                                     [--solo-listar] [--manifiesto-local manifiesto_azvalor.json]
"""

import argparse
import hashlib
import json
import re
import sys
import time
import unicodedata
import urllib.robotparser
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from botocore.exceptions import BotoCoreError, ClientError
from lxml import html

# Raíz del repo en el path para poder importar el paquete común al ejecutar el script directamente
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import almacenamiento_s3 as alm  # noqa: E402

GESTORA = "azvalor"
BASE = "https://www.azvalor.com"
URL_FONDOS = BASE + "/fondos/"
USER_AGENT = "practica-master-miax/1.0"
MAX_PETICIONES = 60  # una ejecución normal hace unas 30; el tope evita bucles sin fin
SUFIJO_KID = "datos_fundamentales"  # las etapas 2 y 3 reconocen así el KID
NOMBRE_MANIFIESTO = "_manifiesto.json"  # .json: las etapas siguientes listan solo los .pdf

# Las fichas están en /<sección>/<fondo>/ (la sección sola es un índice)
SECCIONES = ("fondos-de-inversion", "fondos-de-pensiones", "sicavs")

# Selectores: el principal es el XPath encontrado en la web; el de respaldo es más general
XPATH_FICHAS = "//nav//a/@href"
XPATH_FICHAS_RESPALDO = "//a/@href"
XPATH_DOCUMENTOS = "//div[contains(@class, 'jet-listing-dynamic-repeater__items')]//a[@href]"
XPATH_DOCUMENTOS_RESPALDO = "//a[@href]"
# El ISIN es un texto suelto justo después de <span>ISIN</span><br>
XPATH_ISIN = "//span[normalize-space(.)='ISIN']/following-sibling::br[1]/following-sibling::text()[1]"
XPATH_TITULO = "//h1//text()"

RE_ISIN = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}\d$")
# Fecha en el nombre del PDF: 09.01.2026 (dd.mm.aaaa) o 20260506 (aaaammdd)
RE_FECHA_PUNTOS = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})")
RE_FECHA_COMPACTA = re.compile(r"_(\d{4})(\d{2})(\d{2})(?:[-_.]|$)")
# La clase solo aparece en Luxemburgo: PRIIP_Azvalor-International_I-Acct.-EUR_...
RE_CLASE = re.compile(r"_([A-Z])-Acct", re.I)


def normalizar(texto: str) -> str:
    """Minúsculas, sin acentos y con espacios colapsados."""
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto).strip().lower()


def slug(texto: str) -> str:
    """Texto en minúsculas, sin acentos ni ñ, con solo [a-z0-9-]: 'Compañías FI' -> 'companias-fi'."""
    return re.sub(r"[^a-z0-9]+", "-", normalizar(texto)).strip("-")


def nombre_fichero(fondo: str, clase: str | None) -> str:
    """<slug-fondo>[_<clase>]_datos_fundamentales.pdf"""
    partes = [slug(fondo) or "fondo"]
    if clase:
        partes.append(slug(clase))
    partes.append(SUFIJO_KID)
    return "_".join(partes) + ".pdf"


def es_enlace_kid(texto: str) -> bool:
    """El texto del enlace al KID cambia según el producto."""
    t = normalizar(texto)
    return t == "ddfp" or "folleto simplificado (dfp)" in t or "documento de datos fundamentales" in t


def fecha_del_nombre(nombre: str) -> str | None:
    """Fecha ISO (aaaa-mm-dd) que va en el nombre del PDF, o None."""
    m = RE_FECHA_PUNTOS.search(nombre)
    if m:
        dia, mes, anio = m.groups()
        return f"{anio}-{mes}-{dia}"
    m = RE_FECHA_COMPACTA.search(nombre)
    if m:
        return "-".join(m.groups())
    return None


class Cliente:
    """Sesión HTTP educada: User-Agent honesto, pausa entre peticiones, tope total y robots.txt."""

    def __init__(self, delay: float):
        self.delay = delay
        self.peticiones = 0
        self.ultima = None
        self.robots = None
        self.sesion = requests.Session()
        self.sesion.headers["User-Agent"] = USER_AGENT

    def get(self, url: str, timeout: int = 30):
        if self.peticiones >= MAX_PETICIONES:
            raise alm.ErrorEtapa(f"tope de {MAX_PETICIONES} peticiones alcanzado")
        if self.ultima is not None:
            falta = self.delay - (time.monotonic() - self.ultima)
            if falta > 0:
                time.sleep(falta)
        self.peticiones += 1
        try:
            return self.sesion.get(url, timeout=timeout)
        finally:
            self.ultima = time.monotonic()

    def pagina(self, url: str) -> tuple[str, str]:
        """Devuelve (HTML, URL final tras las redirecciones)."""
        resp = self.get(url)
        resp.raise_for_status()
        return resp.text, resp.url

    def cargar_robots(self) -> None:
        """Lee robots.txt. Sin reglas (404, 418...) todo está permitido (RFC 9309); con error 5xx, nada."""
        resp = self.get(BASE + "/robots.txt")
        if resp.status_code >= 500:
            raise alm.ErrorEtapa(f"robots.txt no disponible (HTTP {resp.status_code})")
        self.robots = urllib.robotparser.RobotFileParser()
        self.robots.parse(resp.text.splitlines() if resp.status_code == 200 else [])

    def permitido(self, url: str) -> bool:
        """Aplica robots.txt de Azvalor a sus URL; los PDF de otros dominios no dependen de él."""
        if urlparse(url).netloc != urlparse(BASE).netloc:
            return True
        return self.robots.can_fetch(USER_AGENT, url)


def parsear_menu(texto_html: str, url_base: str) -> list[str]:
    """URL de las fichas que lista el menú de /fondos/ (sin duplicados)."""
    arbol = html.fromstring(texto_html)

    def fichas(hrefs):
        urls = []
        for href in hrefs:
            url = urljoin(url_base, href)
            partes = [p for p in urlparse(url).path.split("/") if p]
            propia = urlparse(url).netloc == urlparse(BASE).netloc  # no seguir enlaces a otras webs
            if propia and len(partes) == 2 and partes[0] in SECCIONES and url not in urls:
                urls.append(url)
        return urls

    encontradas = fichas(arbol.xpath(XPATH_FICHAS))
    if not encontradas:
        print("[aviso] XPath del menú no encontrado, usando respaldo.")
        encontradas = fichas(arbol.xpath(XPATH_FICHAS_RESPALDO))
    return encontradas


def parsear_ficha(texto_html: str, url_ficha: str) -> dict:
    """Lee una ficha: fondo, clase, ISIN y URL del KID (url_pdf es None si no publica KID)."""
    arbol = html.fromstring(texto_html)
    fondo = " ".join(arbol.xpath(XPATH_TITULO)[:1]).strip()

    isin = None
    for texto in arbol.xpath(XPATH_ISIN):
        if RE_ISIN.match(texto.strip()):
            isin = texto.strip()

    enlaces = arbol.xpath(XPATH_DOCUMENTOS)
    if not enlaces:
        print("    [aviso] XPath de documentos no encontrado, usando respaldo.")
        enlaces = arbol.xpath(XPATH_DOCUMENTOS_RESPALDO)
    url_pdf = None
    for a in enlaces:
        if es_enlace_kid(a.text_content()):
            url_pdf = urljoin(url_ficha, a.get("href"))
            break

    nombre_pdf = url_pdf.rsplit("/", 1)[-1] if url_pdf else ""
    m = RE_CLASE.search(nombre_pdf)
    clase = m.group(1).upper() if m else None
    if clase and fondo.endswith(f" {clase}"):
        fondo = fondo[: -len(clase)].strip()  # "Azvalor International Luxembourg I" -> sin la clase
    return {
        "fondo": fondo,
        "clase": clase,
        "isin": isin,
        "url_ficha": url_ficha,
        "url_pdf": url_pdf,
        "fecha_documento": fecha_del_nombre(nombre_pdf) if url_pdf else None,
    }


def fila_manifiesto(doc: dict, clave: str, contenido: bytes | None = None) -> dict:
    """Una fila del manifiesto. Sin contenido (--solo-listar) no hay sha256, tamaño ni fecha de descarga."""
    descargado = contenido is not None
    return {
        "fondo": doc["fondo"],
        "clase": doc["clase"],
        "isin": doc["isin"],
        "url_origen": doc["url_pdf"],
        "clave_s3": clave,
        "sha256": hashlib.sha256(contenido).hexdigest() if descargado else None,
        "bytes": len(contenido) if descargado else None,
        "fecha_descarga": datetime.now(timezone.utc).isoformat(timespec="seconds") if descargado else None,
        "fecha_documento": doc["fecha_documento"],
        "url_ficha": doc["url_ficha"],
    }


def metadatos_s3(fila: dict) -> dict:
    """Metadatos del objeto en S3 (x-amz-meta-*); el isin solo si se conoce."""
    meta = {
        "url-origen": fila["url_origen"],
        "gestora": GESTORA,
        "fecha-descarga": fila["fecha_descarga"],
        "sha256": fila["sha256"],
    }
    if fila["isin"]:
        meta["isin"] = fila["isin"]
    return meta


def descargar_documentos(
    bucket: str = alm.BUCKET_POR_DEFECTO,
    prefijo: str = GESTORA,
    fecha: str | None = None,
    delay: float = 1.0,
    solo_listar: bool = False,
    manifiesto_local: str | None = None,
) -> dict:
    """Descarga los KID de Azvalor y los sube a S3 junto con `_manifiesto.json`.

    `fecha` (AAAAMMDD) es la subcarpeta de destino; por defecto, hoy. Con `solo_listar` no se usa
    S3 ni se descarga ningún PDF: `claves` son las que se subirían y el manifiesto se escribe en
    `manifiesto_local` (por defecto manifiesto_azvalor.json).
    Devuelve el resumen con `bucket`, `prefijo`, `fecha`, `claves` (los PDF, no el manifiesto)
    y `fallos`; es el evento de entrada de la etapa 2.
    """
    fecha = alm.comprobar_fecha(fecha) if fecha else date.today().strftime("%Y%m%d")
    carpeta_s3 = alm.carpeta(alm.CARPETA_DESCARGA, prefijo, fecha)
    s3 = None if solo_listar else alm.conectar(bucket)
    destino = "(solo listar, sin S3)" if solo_listar else f"s3://{bucket}/{carpeta_s3}/"
    print(f"Destino: {destino}\n")

    cliente = Cliente(delay)
    try:
        cliente.cargar_robots()
        if not cliente.permitido(URL_FONDOS):
            raise alm.ErrorEtapa("robots.txt no permite leer /fondos/: se aborta")
        texto, url_final = cliente.pagina(URL_FONDOS)
    except requests.RequestException as e:
        raise alm.ErrorEtapa(f"no se pudo abrir la web de Azvalor: {e}") from e
    fichas = parsear_menu(texto, url_final)
    print(f"Encontradas {len(fichas)} fichas.\n")

    filas, fallos = [], []
    for url_ficha in fichas:
        print(f"- {url_ficha}")
        if not cliente.permitido(url_ficha):
            print("    [omitida] robots.txt no la permite")
            fallos.append({"fondo": url_ficha, "detalle": "robots.txt"})
            continue
        try:
            doc = parsear_ficha(cliente.pagina(url_ficha)[0], url_ficha)
        except requests.RequestException as e:
            print(f"    [error] no se pudo abrir la página: {e}")
            fallos.append({"fondo": url_ficha, "detalle": "página"})
            continue
        nombre = doc["fondo"] or url_ficha
        if not doc["url_pdf"]:
            print(f"    [sin documento] {nombre} no publica KID")
            continue
        if not cliente.permitido(doc["url_pdf"]):
            print("    [omitido] robots.txt no permite el PDF")
            fallos.append({"fondo": nombre, "detalle": "robots.txt"})
            continue

        clave = f"{carpeta_s3}/{nombre_fichero(doc['fondo'], doc['clase'])}"
        if any(f["clave_s3"] == clave for f in filas):
            print(f"    [error] nombre repetido: {clave}")
            fallos.append({"fondo": nombre, "detalle": "nombre repetido"})
            continue

        if solo_listar:
            filas.append(fila_manifiesto(doc, clave))
            print(f"    [listar] {clave} <- {doc['url_pdf']}")
            continue
        try:
            resp = cliente.get(doc["url_pdf"], timeout=60)
            resp.raise_for_status()
        except requests.RequestException as e:
            print(f"    [error] descarga: {e}")
            fallos.append({"fondo": nombre, "detalle": "descarga"})
            continue
        if not resp.content.startswith(b"%PDF"):
            print("    [error] lo descargado no es un PDF")
            fallos.append({"fondo": nombre, "detalle": "no es un PDF"})
            continue
        fila = fila_manifiesto(doc, clave, resp.content)
        try:
            alm.escribir(s3, bucket, clave, resp.content, "application/pdf", metadatos_s3(fila))
        except (BotoCoreError, ClientError) as e:
            print(f"    [error] subida: {e}")
            fallos.append({"fondo": nombre, "detalle": "subida S3"})
            continue
        filas.append(fila)
        print(f"    [ok] s3://{bucket}/{clave}")

    manifiesto = json.dumps(filas, ensure_ascii=False, indent=2)
    if solo_listar and not manifiesto_local:
        manifiesto_local = f"manifiesto_{GESTORA}.json"
    if manifiesto_local:
        ruta = Path(manifiesto_local)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(manifiesto, encoding="utf-8")
        print(f"\nManifiesto local: {ruta}")
    clave_manifiesto = None
    if not solo_listar:
        clave_manifiesto = f"{carpeta_s3}/{NOMBRE_MANIFIESTO}"
        try:
            alm.escribir(s3, bucket, clave_manifiesto, manifiesto.encode("utf-8"), "application/json",
                         {"gestora": GESTORA})
        except (BotoCoreError, ClientError) as e:
            print(f"[error] subida del manifiesto: {e}")
            fallos.append({"fondo": "manifiesto", "detalle": "subida S3"})
            clave_manifiesto = None

    verbo = "Listados" if solo_listar else "Subidos"
    print(f"\n{verbo} {len(filas)} documentos ({cliente.peticiones} peticiones).")
    if fallos:
        print(f"Fallos ({len(fallos)}):")
        for fallo in fallos:
            print(f"  - {fallo['fondo']}: {fallo['detalle']}")
    return {
        "bucket": bucket, "prefijo": prefijo, "fecha": fecha, "carpeta": carpeta_s3,
        "claves": [f["clave_s3"] for f in filas], "manifiesto": clave_manifiesto, "fallos": fallos,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bucket", default=alm.BUCKET_POR_DEFECTO, help="Bucket de S3 de destino")
    parser.add_argument("--prefijo", default=GESTORA, help="Gestora (carpeta dentro de download/)")
    parser.add_argument(
        "--fecha", type=alm.fecha_valida, default=date.today().strftime("%Y%m%d"),
        help="Subcarpeta de fecha AAAAMMDD (por defecto, hoy)",
    )
    parser.add_argument("--delay", type=float, default=1.0, help="Segundos de espera entre peticiones")
    parser.add_argument("--solo-listar", action="store_true",
                        help="No usa S3 ni descarga PDF: imprime lo que descargaría y escribe el manifiesto local")
    parser.add_argument("--manifiesto-local", help="Ruta donde guardar una copia local del manifiesto")
    args = parser.parse_args(argv)

    try:
        resumen = descargar_documentos(
            args.bucket, args.prefijo, args.fecha, args.delay, args.solo_listar, args.manifiesto_local)
    except alm.ErrorEtapa as e:
        print(f"[error] {e}")
        return 1
    return 1 if resumen["fallos"] else 0


if __name__ == "__main__":
    sys.exit(main())
