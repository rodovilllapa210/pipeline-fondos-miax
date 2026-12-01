"""Transforma una captura completa de extraction/<fuente>/<fecha>/ en S3."""

import argparse
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import boto3
from botocore.exceptions import BotoCoreError, ClientError

if __package__:
    from .transformar import PATRON_FUENTE, procesar
    from .catalogo import registrar_particion
else:
    from transformar import PATRON_FUENTE, procesar
    from catalogo import registrar_particion


class CapturaIncompleta(ValueError):
    """La captura observada no permite publicar una partición completa."""


def interpretar_captura(prefijo):
    if not isinstance(prefijo, str):
        raise ValueError("La captura debe ser una ruta de texto")
    partes = prefijo.strip("/").split("/")
    if len(partes) != 3 or partes[0] != "extraction" or not PATRON_FUENTE.fullmatch(partes[1]):
        raise ValueError("La captura debe tener la forma extraction/<fuente>/<AAAAMMDD>/")
    fecha = partes[2]
    if len(fecha) != 8 or not fecha.isascii() or not fecha.isdigit():
        raise ValueError("La fecha debe tener formato AAAAMMDD")
    datetime.strptime(fecha, "%Y%m%d")
    return partes[1], fecha


def listar_objetos(s3, bucket, prefijo, sufijo):
    """Lista objetos directamente contenidos en la carpeta y sus ETag."""
    raiz = prefijo.strip("/") + "/"
    objetos = {}
    paginas = s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=raiz)
    for pagina in paginas:
        for objeto in pagina.get("Contents", []):
            clave = objeto["Key"]
            nombre = clave[len(raiz):]
            if nombre.lower().endswith(sufijo) and "/" not in nombre:
                if any(c in nombre for c in '\\:<>"|?*') or nombre.endswith((' ', '.')):
                    raise ValueError("Nombre de objeto inseguro para la descarga temporal")
                objetos[clave] = objeto["ETag"]
    return dict(sorted(objetos.items()))


def listar_captura(s3, bucket, prefijo):
    objetos = listar_objetos(s3, bucket, prefijo, ".json")
    if not objetos:
        raise CapturaIncompleta("No hay JSON en la captura")
    return objetos


def comprobar_completa(s3, bucket, fuente, fecha, objetos, claves, registros_esperados):
    pdfs = listar_objetos(s3, bucket, f"download/{fuente}/{fecha}/", "_datos_fundamentales.pdf")
    esperadas = {f"extraction/{fuente}/{fecha}/{clave.rsplit('/', 1)[-1][:-4]}.json" for clave in pdfs}
    if not esperadas:
        raise CapturaIncompleta("No hay KID PDF de referencia; no se puede certificar la captura")
    if registros_esperados is not None and len(esperadas) != registros_esperados:
        raise CapturaIncompleta(f"Se esperaban {registros_esperados} KID y hay {len(esperadas)}")
    if set(objetos) != esperadas:
        raise CapturaIncompleta(
            f"Captura incompleta o con JSON ajenos: {len(esperadas - set(objetos))} ausentes, "
            f"{len(set(objetos) - esperadas)} inesperados")
    if claves is not None and (len(claves) != len(set(claves)) or set(claves) != esperadas):
        raise CapturaIncompleta("El resumen de extracción corresponde a un lote parcial o duplicado")
    return pdfs


def leer_objeto(s3, **parametros):
    respuesta = s3.get_object(**parametros)
    with respuesta["Body"] as cuerpo:
        return cuerpo.read(), respuesta["ETag"]


def procesar_captura(s3, bucket_origen, prefijo_origen, bucket_destino=None, reemplazar=False,
                     *, glue, claves=None, registros_esperados=None):
    """Lee una captura completa y publica una partición con escritura condicional."""
    if glue is None or type(reemplazar) is not bool:
        raise ValueError("Se requiere cliente Glue y autorización de reemplazo booleana")
    fuente, fecha = interpretar_captura(prefijo_origen)
    bucket_destino = bucket_destino or bucket_origen
    origen = f"extraction/{fuente}/{fecha}/"
    objetos = listar_captura(s3, bucket_origen, origen)
    pdfs = comprobar_completa(s3, bucket_origen, fuente, fecha, objetos, claves, registros_esperados)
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
        if listar_objetos(s3, bucket_origen, f"download/{fuente}/{fecha}/", "_datos_fundamentales.pdf") != pdfs:
            raise ValueError("Los KID PDF de referencia cambiaron; no se ha publicado el Parquet")
        condicion = {"IfNoneMatch": "*"}
        reutilizado = False
        # Listar evita depender de un 404 de GetObject con ListBucket limitado por prefijo.
        destinos = listar_objetos(s3, bucket_destino, f"curated/fondos/{fuente}/{fecha}/", ".parquet")
        if set(destinos) - {destino}:
            raise ValueError("Hay otros Parquet en la partición; podrían añadir filas no autorizadas")
        if destino in destinos:
            previo, etag_destino = leer_objeto(s3, Bucket=bucket_destino, Key=destino, IfMatch=destinos[destino])
            if previo == datos:
                reutilizado = True
            elif not reemplazar:
                raise ValueError("El Parquet de destino ya existe con otro contenido; compruebe la captura antes de usar --reemplazar")
            condicion = {"IfMatch": etag_destino}
        if not reutilizado:
            s3.put_object(Bucket=bucket_destino, Key=destino, Body=datos,
                          ContentType="application/vnd.apache.parquet", **condicion)
    # También se ejecuta al reutilizar: recupera un registro Glue pendiente sin reescribir S3.
    particion = registrar_particion(glue, bucket_destino, fuente, fecha)
    return {"bucket": bucket_destino, "prefijo": fuente, "fecha": fecha, "claves": [destino],
            "parquet": f"s3://{bucket_destino}/{destino}", "registros": cantidad,
            "estado": "reutilizado" if reutilizado else "publicado", "publicado": True,
            "reutilizado": reutilizado, "particion": particion, "fallos": []}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bucket-origen", required=True, help="Bucket con los JSON extraídos")
    parser.add_argument("--captura", required=True, help="Ruta extraction/<fuente>/<AAAAMMDD>/")
    parser.add_argument("--bucket-destino", help="Bucket de salida; por defecto el de origen")
    parser.add_argument("--region", default="eu-west-3", help="Región AWS de la integración")
    parser.add_argument("--reemplazar", action="store_true", help="Permite sustituir un Parquet distinto")
    parser.add_argument("--registros-esperados", type=int, help="Recuento de KID conocido para la carga histórica")
    args = parser.parse_args()
    try:
        interpretar_captura(args.captura)
        if args.registros_esperados is not None and args.registros_esperados <= 0:
            raise ValueError("registros-esperados debe ser positivo")
        s3 = boto3.client("s3", region_name=args.region)
        glue = boto3.client("glue", region_name=args.region)
        resultado = procesar_captura(s3, args.bucket_origen, args.captura, args.bucket_destino, args.reemplazar,
                                    glue=glue, registros_esperados=args.registros_esperados)
        print(json.dumps(resultado, ensure_ascii=False))
        return 0
    except (ValueError, OSError, BotoCoreError, ClientError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
