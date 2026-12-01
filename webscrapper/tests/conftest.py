"""Preparación común de las pruebas: rutas, un S3 falso y una sesión HTTP falsa (sin red ni AWS).

Las páginas de `fixtures/` son páginas reales de Azvalor, recortadas (sin scripts, estilos
ni imágenes) para que ocupen poco.
"""

import sys
import socket
import types
from pathlib import Path

import pytest
import requests

RAIZ = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "webscrapper"))

try:
    import boto3  # noqa: F401
except ImportError:  # entorno sin boto3: las pruebas no lo necesitan, basta un sustituto
    boto3 = types.ModuleType("boto3")
    botocore = types.ModuleType("botocore")
    excepciones = types.ModuleType("botocore.exceptions")

    class BotoCoreError(Exception):
        pass

    class ClientError(Exception):
        def __init__(self, error_response, operation_name):
            super().__init__(f"{operation_name}: {error_response}")
            self.response = error_response

    excepciones.BotoCoreError, excepciones.ClientError = BotoCoreError, ClientError
    botocore.exceptions = excepciones
    sys.modules.update({"boto3": boto3, "botocore": botocore, "botocore.exceptions": excepciones})

from botocore.exceptions import ClientError  # noqa: E402

from common import almacenamiento_s3 as alm  # noqa: E402


def leer_html(nombre: str) -> str:
    return (FIXTURES / nombre).read_text(encoding="utf-8")


class Respuesta:
    """Lo mínimo de requests.Response que usan los scripts."""

    def __init__(self, url, cuerpo=b"", estado=200, headers=None):
        self.url = url
        self.status_code = estado
        self.content = cuerpo.encode("utf-8") if isinstance(cuerpo, str) else cuerpo
        self.headers = headers or {}

    def close(self):
        pass

    @property
    def text(self):
        return self.content.decode("utf-8")

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}", response=self)


class SesionFalsa:
    """Sustituye a requests.Session. `paginas` asocia URL con HTML (str/bytes) o con (estado, cuerpo).

    Cualquier URL que acabe en .pdf y no esté en `paginas` devuelve un PDF falso distinto por URL;
    el resto de URL desconocidas dan 404. `redirecciones` cambia la URL final de una petición.
    """

    def __init__(self, paginas=None, redirecciones=None):
        self.headers = {}
        self.paginas = paginas or {}
        self.redirecciones = redirecciones or {}
        self.peticiones = []

    def get(self, url, timeout=None, **kwargs):
        self.peticiones.append(url)
        if url in self.redirecciones and not kwargs.get("allow_redirects", True):
            return Respuesta(url, estado=302, headers={"Location": self.redirecciones[url]})
        final = self.redirecciones.get(url, url)
        valor = self.paginas.get(final)
        if isinstance(valor, tuple):
            return Respuesta(final, valor[1], valor[0])
        if valor is not None:
            return Respuesta(final, valor)
        if final.endswith(".pdf"):
            return Respuesta(final, b"%PDF-1.4 falso " + final.encode())
        return Respuesta(final, b"no existe", 404)


class S3Falso:
    """Sustituye al cliente de boto3: guarda en un diccionario lo que se sube."""

    def __init__(self, fallar_en=()):
        self.objetos = {}
        self.fallar_en = set(fallar_en)

    def put_object(self, Bucket, Key, Body, ContentType, Metadata):
        if Key in self.fallar_en:
            raise ClientError({"Error": {"Code": "500"}}, "PutObject")
        self.objetos[Key] = {"Bucket": Bucket, "Body": Body, "ContentType": ContentType, "Metadata": Metadata}


@pytest.fixture
def html_real():
    """Función que lee una página de fixtures/."""
    return leer_html


@pytest.fixture(autouse=True)
def bloquear_servicios_externos(monkeypatch):
    """Una simulación ausente falla antes de abrir sockets, resolver DNS o invocar AWS."""
    def prohibido(*args, **kwargs):
        raise AssertionError("prueba sin simulación: acceso externo prohibido")
    monkeypatch.setattr(socket.socket, "connect", prohibido)
    monkeypatch.setattr(socket.socket, "connect_ex", prohibido)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))])
    monkeypatch.setattr(requests.sessions.Session, "request", prohibido)
    monkeypatch.setattr(boto3, "client", prohibido)
    monkeypatch.setattr(boto3.session.Session, "client", prohibido)
    from botocore.client import BaseClient
    monkeypatch.setattr(BaseClient, "_make_api_call", prohibido)


@pytest.fixture
def usar_sesion(monkeypatch):
    """usar_sesion(modulo, sesion): el script usará esa sesión en vez de requests.Session()."""
    def _usar(modulo, sesion):
        monkeypatch.setattr(modulo.requests, "Session", lambda: sesion)
        return sesion
    return _usar


@pytest.fixture
def s3_falso(monkeypatch):
    """Un S3 falso que sustituye a la conexión real (alm.conectar)."""
    s3 = S3Falso()
    monkeypatch.setattr(alm, "conectar", lambda bucket: s3)
    return s3


@pytest.fixture
def sin_s3(monkeypatch):
    """Falla si algo intenta conectar con S3 (para comprobar --solo-listar)."""
    def _no(bucket):
        raise AssertionError("--solo-listar no debe usar S3")
    monkeypatch.setattr(alm, "conectar", _no)
