import hashlib
import io
import json
import sys
import unittest
from pathlib import Path

import pyarrow.parquet as pq
from botocore.exceptions import ClientError

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from procesar_s3 import interpretar_captura, procesar_captura
from soporte import GlueSimulado, SinAWS


class S3Simulado:
    def __init__(self):
        self.objetos = {}
        self.escrituras = []

    @staticmethod
    def etag(datos):
        return '"' + hashlib.md5(datos).hexdigest() + '"'

    def get_paginator(self, nombre):
        assert nombre == "list_objects_v2"
        return self

    def paginate(self, Bucket, Prefix):
        objetos = [{"Key": clave, "ETag": self.etag(datos)}
                   for (bucket, clave), datos in sorted(self.objetos.items())
                   if bucket == Bucket and clave.startswith(Prefix)]
        # Dos páginas para comprobar que se procesa el paginador completo.
        yield {"Contents": objetos[:1]}
        yield {"Contents": objetos[1:]}

    def get_object(self, Bucket, Key, IfMatch=None):
        if (Bucket, Key) not in self.objetos:
            raise ClientError({"Error": {"Code": "NoSuchKey", "Message": "No existe"}}, "GetObject")
        datos = self.objetos[(Bucket, Key)]
        etag = self.etag(datos)
        if IfMatch is not None and IfMatch != etag:
            raise ClientError({"Error": {"Code": "PreconditionFailed", "Message": "Cambió"}}, "GetObject")
        return {"Body": io.BytesIO(datos), "ETag": etag}

    def put_object(self, Bucket, Key, Body, **kwargs):
        anterior = self.objetos.get((Bucket, Key))
        if kwargs.get("IfNoneMatch") == "*" and anterior is not None:
            raise AssertionError("Se intentó sobrescribir un objeto existente")
        if "IfMatch" in kwargs and (anterior is None or self.etag(anterior) != kwargs["IfMatch"]):
            raise AssertionError("La condición de actualización no coincide")
        self.objetos[(Bucket, Key)] = Body
        self.escrituras.append((Bucket, Key, kwargs))


class TestCapturasS3(SinAWS):
    def setUp(self):
        super().setUp()
        self.glue = GlueSimulado()
        self.s3 = S3Simulado()
        self.s3.objetos[("origen", "extraction/bestinver/20261127/a_datos_fundamentales.json")] = json.dumps({"datos": {"sri": 4}}).encode()
        self.s3.objetos[("origen", "extraction/azvalor/20261201/b_datos_fundamentales.json")] = json.dumps({"datos": {"sri": 5}}).encode()
        self.s3.objetos[("origen", "download/bestinver/20261127/a_datos_fundamentales.pdf")] = b'%PDF simulado'
        self.s3.objetos[("origen", "download/azvalor/20261201/b_datos_fundamentales.pdf")] = b'%PDF simulado'

    def test_fuentes_fechas_y_buckets_dinamicos(self):
        self.glue = GlueSimulado('destino')
        primero = procesar_captura(self.s3, "origen", "extraction/bestinver/20261127/", "destino", glue=self.glue)
        segundo = procesar_captura(self.s3, "origen", "extraction/azvalor/20261201/", "destino", glue=self.glue)
        self.assertEqual(primero["claves"], ["curated/fondos/bestinver/20261127/fondos.parquet"])
        self.assertEqual(segundo["claves"], ["curated/fondos/azvalor/20261201/fondos.parquet"])
        self.assertEqual((segundo["prefijo"], segundo["fecha"]), ("azvalor", "20261201"))
        tabla = pq.ParquetFile(io.BytesIO(self.s3.objetos[("destino", segundo["claves"][0])])).read()
        fila = tabla.to_pylist()[0]
        self.assertEqual(fila["sri"], 5)
        self.assertEqual(fila["json_origen"], "extraction/azvalor/20261201/b_datos_fundamentales.json")
        self.assertEqual(self.s3.escrituras[0][2]["IfNoneMatch"], "*")

    def test_destino_por_defecto_reutilizacion_y_reemplazo_condicional(self):
        ruta = "extraction/bestinver/20261127/"
        primero = procesar_captura(self.s3, "origen", ruta, glue=self.glue)
        segundo = procesar_captura(self.s3, "origen", ruta, glue=self.glue)
        self.assertEqual(primero["bucket"], "origen")
        self.assertTrue(segundo["reutilizado"])
        self.s3.objetos[("origen", ruta + "a_datos_fundamentales.json")] = json.dumps({"datos": {"sri": 6}}).encode()
        with self.assertRaisesRegex(ValueError, "--reemplazar"):
            procesar_captura(self.s3, "origen", ruta, glue=self.glue)
        procesar_captura(self.s3, "origen", ruta, reemplazar=True, glue=self.glue)
        self.assertIn("IfMatch", self.s3.escrituras[-1][2])

    def test_no_publica_json_invalido(self):
        self.s3.objetos[("origen", "extraction/bestinver/20261127/a_datos_fundamentales.json")] = b"{"
        with self.assertRaises(ValueError):
            procesar_captura(self.s3, "origen", "extraction/bestinver/20261127/", glue=self.glue)
        self.assertEqual(self.s3.escrituras, [])

    def test_no_publica_si_la_captura_cambia_durante_lectura(self):
        paginar = self.s3.paginate
        llamadas = 0

        def cambiar(Bucket, Prefix):
            nonlocal llamadas
            if Prefix == "extraction/bestinver/20261127/":
                llamadas += 1
            if llamadas == 2 and Prefix == "extraction/bestinver/20261127/":
                self.s3.objetos[(Bucket, Prefix + "nuevo.json")] = b'{"datos": {}}'
            return paginar(Bucket=Bucket, Prefix=Prefix)

        self.s3.paginate = cambiar
        with self.assertRaisesRegex(ValueError, "cambió"):
            procesar_captura(self.s3, "origen", "extraction/bestinver/20261127/", glue=self.glue)
        self.assertEqual(self.s3.escrituras, [])

    def test_rechaza_rutas_invalidas(self):
        for ruta in ("extraction/bestinver", "extraction/../20261127", "extraction/azvalor/20261399", "otro/azvalor/20261127"):
            with self.subTest(ruta=ruta), self.assertRaises(ValueError):
                interpretar_captura(ruta)


if __name__ == "__main__":
    unittest.main()
