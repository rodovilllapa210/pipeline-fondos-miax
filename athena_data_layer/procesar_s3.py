"""Transforma una captura completa de extraction/<fuente>/<fecha>/ en S3."""

import argparse
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from transformar import PATRON_FUENTE, procesar


def interpretar_captura(prefijo):
    partes = prefijo.strip("/").split("/")
    if len(partes) != 3 or partes[0] != "extraction" or not PATRON_FUENTE.fullmatch(partes[1]):
        raise ValueError("La captura debe tener la forma extraction/<fuente>/<AAAAMMDD>/")
    fecha = partes[2]
    if len(fecha) != 8 or not fecha.isascii() or not fecha.isdigit():
        raise ValueError("La fecha debe tener formato AAAAMMDD")
    datetime.strptime(fecha, "%Y%m%d")
    return partes[1], fecha


def listar_captura(s3, bucket, prefijo):
    """Lista solo los JSON directamente contenidos en la captura y sus ETag."""
    raiz = prefijo.strip("/") + "/"
    objetos = {}
    paginas = s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=raiz)
    for pagina in paginas:
        for objeto in pagina.get("Contents", []):
            clave = objeto["Key"]
            nombre = clave[len(raiz):]
            if nombre.lower().endswith(".json") and "/" not in nombre and nombre not in (".", "..") and "\\" not in nombre:
                objetos[clave] = objeto["ETag"]
    if not objetos:
        raise ValueError(f"No hay JSON en s3://{bucket}/{raiz}")
    return dict(sorted(objetos.items()))


def leer_objeto(s3, **parametros):
    respuesta = s3.get_object(**parametros)
    with respuesta["Body"] as cuerpo:
        return cuerpo.read(), respuesta["ETag"]


def procesar_captura(s3, bucket_origen, prefijo_origen, bucket_destino=None, reemplazar=False):
    """Lee una captura completa y publica una partición con escritura condicional."""
    fuente, fecha = interpretar_captura(prefijo_origen)
    bucket_destino = bucket_destino or bucket_origen
    origen = f"extraction/{fuente}/{fecha}/"
    objetos = listar_captura(s3, bucket_origen, origen)
    nombres = [clave.rsplit("/", 1)[-1].casefold() for clave in objetos]
    if len(nombres) != len(set(nombres)):
        raise ValueError("La captura contiene nombres de archivo ambiguos al descargarlos localmente")
    destino = f"curated/fondos/{fuente}/{fecha}/fondos.parquet"
    with tempfile.TemporaryDirectory() as temporal:
        base = Path(temporal)
        entrada = base / "entrada"
        entrada.mkdir()
        for clave, etag in objetos.items():
            contenido, _ = leer_objeto(s3, Bucket=bucket_origen, Key=clave, IfMatch=etag)
            (entrada / clave.rsplit("/", 1)[-1]).write_bytes(contenido)
        parquet, cantidad = procesar(entrada, base / "salida", fuente, fecha)
        datos = parquet.read_bytes()
        if listar_captura(s3, bucket_origen, origen) != objetos:
            raise ValueError("La captura cambió durante la lectura; no se ha publicado el Parquet")
        condicion = {"IfNoneMatch": "*"}
        try:
            previo, etag_destino = leer_objeto(s3, Bucket=bucket_destino, Key=destino)
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") not in ("NoSuchKey", "404", "NotFound"):
                raise
        else:
            if previo == datos:
                return {"bucket": bucket_destino, "prefijo": fuente, "fecha": fecha, "claves": [destino], "registros": cantidad, "reutilizado": True, "fallos": []}
            if not reemplazar:
                raise ValueError("El Parquet de destino ya existe con otro contenido; compruebe la captura antes de usar --reemplazar")
            condicion = {"IfMatch": etag_destino}
        s3.put_object(Bucket=bucket_destino, Key=destino, Body=datos,
                      ContentType="application/vnd.apache.parquet", **condicion)
    return {"bucket": bucket_destino, "prefijo": fuente, "fecha": fecha, "claves": [destino], "registros": cantidad, "reutilizado": False, "fallos": []}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bucket-origen", required=True, help="Bucket con los JSON extraídos")
    parser.add_argument("--captura", required=True, help="Ruta extraction/<fuente>/<AAAAMMDD>/")
    parser.add_argument("--bucket-destino", help="Bucket de salida; por defecto el de origen")
    parser.add_argument("--region", default="eu-west-3", help="Región AWS de la integración")
    parser.add_argument("--reemplazar", action="store_true", help="Permite sustituir un Parquet distinto")
    args = parser.parse_args()
    try:
        s3 = boto3.client("s3", region_name=args.region)
        resultado = procesar_captura(s3, args.bucket_origen, args.captura, args.bucket_destino, args.reemplazar)
        print(json.dumps(resultado, ensure_ascii=False))
        return 0
    except (ValueError, OSError, BotoCoreError, ClientError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
