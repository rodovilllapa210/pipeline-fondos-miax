"""Registro de particiones Glue sin modificar metadatos existentes."""

from botocore.exceptions import ClientError

try:
    from .transformar import esquema
except ImportError:  # Ejecución directa desde esta carpeta o en la imagen Lambda.
    from transformar import esquema

BASE_DATOS = "pipeline_fondos"
TABLA = "fondos_kid"
INPUT_FORMAT = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetInputFormat"
OUTPUT_FORMAT = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetOutputFormat"
SERDE = "org.apache.hadoop.hive.ql.io.parquet.serde.ParquetHiveSerDe"
PARTICIONES = [{"Name": "fuente", "Type": "string"}, {"Name": "fecha_captura", "Type": "string"}]


def columnas_glue():
    tipos = {"string": "string", "date32[day]": "date", "int32": "int", "double": "double", "bool": "boolean"}
    return [{"Name": campo.name, "Type": tipos[str(campo.type)]} for campo in esquema()]


def descriptor(ubicacion):
    return {
        "Columns": columnas_glue(), "Location": ubicacion,
        "InputFormat": INPUT_FORMAT, "OutputFormat": OUTPUT_FORMAT,
        "SerdeInfo": {"SerializationLibrary": SERDE, "Parameters": {"serialization.format": "1"}},
    }


def validar_descriptor(actual, ubicacion):
    columnas = [{"Name": c.get("Name"), "Type": c.get("Type")} for c in actual.get("Columns", [])]
    parametros_serde = actual.get("SerdeInfo", {}).get("Parameters", {})
    if (actual.get("Location") != ubicacion or columnas != columnas_glue()
            or actual.get("InputFormat") != INPUT_FORMAT or actual.get("OutputFormat") != OUTPUT_FORMAT
            or actual.get("SerdeInfo", {}).get("SerializationLibrary") != SERDE
            or any(k != "serialization.format" or v != "1" for k, v in parametros_serde.items())
            or actual.get("AdditionalLocations") or actual.get("BucketColumns")
            or actual.get("StoredAsSubDirectories", False)):
        raise ValueError("Metadatos Glue incompatibles: ubicación, esquema o formato; no se modifican")


def registrar_particion(glue, bucket, fuente, fecha):
    """Crear o verificar la partición; AlreadyExists concurrente también debe verificarse."""
    parametros = {"DatabaseName": BASE_DATOS, "TableName": TABLA}
    tabla = glue.get_table(DatabaseName=BASE_DATOS, Name=TABLA)["Table"]
    claves_particion = [{"Name": c.get("Name"), "Type": c.get("Type")} for c in tabla.get("PartitionKeys", [])]
    if tabla.get("TableType") != "EXTERNAL_TABLE" or claves_particion != PARTICIONES:
        raise ValueError("Tabla Glue incompatible: tipo o claves de partición")
    raiz = f"s3://{bucket}/curated/fondos/"
    validar_descriptor(tabla.get("StorageDescriptor", {}), raiz)
    ubicacion = f"{raiz}{fuente}/{fecha}/"
    valores = [fuente, fecha]
    try:
        particion = glue.get_partition(**parametros, PartitionValues=valores)["Partition"]
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") != "EntityNotFoundException":
            raise
        try:
            glue.create_partition(**parametros, PartitionInput={
                "Values": valores, "StorageDescriptor": descriptor(ubicacion),
                "Parameters": {"classification": "parquet"},
            })
            return {"base_datos": BASE_DATOS, "tabla": TABLA, "valores": valores,
                    "ubicacion": ubicacion, "estado": "creada"}
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") != "AlreadyExistsException":
                raise
            particion = glue.get_partition(**parametros, PartitionValues=valores)["Partition"]
    if particion.get("Values") != valores:
        raise ValueError("La partición Glue devuelve valores inesperados")
    validar_descriptor(particion.get("StorageDescriptor", {}), ubicacion)
    return {"base_datos": BASE_DATOS, "tabla": TABLA, "valores": valores,
            "ubicacion": ubicacion, "estado": "existente"}
