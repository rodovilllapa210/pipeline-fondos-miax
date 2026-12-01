"""Cuarta etapa: publicación de una captura completa, conservando el resumen de extracción."""

import boto3

if __package__:
    from .procesar_s3 import CapturaIncompleta, interpretar_captura, procesar_captura
else:
    from procesar_s3 import CapturaIncompleta, interpretar_captura, procesar_captura


def validar_evento(event):
    if not isinstance(event, dict):
        raise ValueError("Se requiere el resumen de extracción como objeto JSON")
    for campo in ("bucket", "prefijo", "fecha"):
        if not isinstance(event.get(campo), str) or not event[campo]:
            raise ValueError(f"{campo} debe ser texto no vacío")
    if event["bucket"] != event["bucket"].strip() or "/" in event["bucket"]:
        raise ValueError("bucket debe ser un nombre de bucket")
    fuente, fecha = interpretar_captura(f"extraction/{event['prefijo']}/{event['fecha']}/")
    if event['prefijo'] != fuente or event['fecha'] != fecha:
        raise ValueError("prefijo y fecha deben estar en su forma canónica")
    for campo in ("claves", "extraidos", "omitidos", "fallos"):
        if not isinstance(event.get(campo), list):
            raise ValueError(f"{campo} debe ser una lista")
    if event["fallos"]:
        raise ValueError("No se publica una extracción con fallos")
    claves = event["claves"]
    raiz = f"extraction/{fuente}/{fecha}/"
    if not claves or any(not isinstance(c, str) or not c.startswith(raiz)
                         or '/' in c[len(raiz):] or not c.endswith('_datos_fundamentales.json') for c in claves):
        raise ValueError("claves debe contener JSON KID de la captura indicada")
    for lista in (claves, event["extraidos"], event["omitidos"]):
        if any(not isinstance(c, str) for c in lista) or len(lista) != len(set(lista)):
            raise ValueError("Claves no textuales o duplicadas en el resumen")
    if set(event["extraidos"]) & set(event["omitidos"]) or set(claves) != set(event["extraidos"] + event["omitidos"]):
        raise ValueError("claves no coincide con extraidos y omitidos")
    if event.get("reemplazar", False) is not False:
        raise ValueError("La etapa automática no autoriza reemplazos")
    return fuente, fecha


def handler(event, context):
    fuente, fecha = validar_evento(event)
    s3 = boto3.client("s3")
    glue = boto3.client("glue")
    try:
        publicacion = procesar_captura(
            s3, event["bucket"], f"extraction/{fuente}/{fecha}/", glue=glue, claves=event["claves"],
        )
    except CapturaIncompleta as error:
        # La recuperación parcial sigue siendo útil; nunca publica una partición parcial.
        publicacion = {"estado": "omitida_captura_incompleta", "publicado": False,
                       "registros": 0, "parquet": None, "claves": [], "fallos": [], "motivo": str(error)}
    # Los errores S3/Glue y los conflictos se propagan: la ejecución no informa éxito falso.
    return {**event, "publicacion": publicacion}
