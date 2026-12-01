# Catálogo para las carpetas sin formato Hive. La Lambda registra cada partición.
locals {
  base_fondos       = "pipeline_fondos"
  tabla_fondos      = "fondos_kid"
  workgroup_fondos  = "pipeline-fondos"
  catalogo_glue_arn = "arn:aws:glue:${var.region}:${local.cuenta}:catalog"
  base_glue_arn     = "arn:aws:glue:${var.region}:${local.cuenta}:database/${local.base_fondos}"
  tabla_glue_arn    = "arn:aws:glue:${var.region}:${local.cuenta}:table/${local.base_fondos}/${local.tabla_fondos}"
  columnas_fondos   = jsondecode(file("${path.module}/../athena_data_layer/columnas_glue.json"))
}

resource "aws_glue_catalog_database" "fondos" {
  name        = local.base_fondos
  description = "Capturas documentales KID del pipeline de fondos"
}

resource "aws_glue_catalog_table" "fondos" {
  name          = local.tabla_fondos
  database_name = aws_glue_catalog_database.fondos.name
  table_type    = "EXTERNAL_TABLE"
  parameters = {
    EXTERNAL              = "TRUE"
    classification        = "parquet"
    "parquet.compression" = "SNAPPY"
  }
  partition_keys {
    name = "fuente"
    type = "string"
  }
  partition_keys {
    name = "fecha_captura"
    type = "string"
  }
  storage_descriptor {
    location      = "s3://${aws_s3_bucket.datos.bucket}/curated/fondos/"
    input_format  = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetInputFormat"
    output_format = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetOutputFormat"
    dynamic "columns" {
      for_each = local.columnas_fondos
      content {
        name = columns.value.Name
        type = columns.value.Type
      }
    }
    ser_de_info {
      serialization_library = "org.apache.hadoop.hive.ql.io.parquet.serde.ParquetHiveSerDe"
      parameters            = { "serialization.format" = "1" }
    }
  }
}

resource "aws_athena_workgroup" "fondos" {
  name          = local.workgroup_fondos
  description   = "Consultas de capturas KID con resultados privados y consumo limitado"
  state         = "ENABLED"
  force_destroy = false
  configuration {
    enforce_workgroup_configuration    = true
    publish_cloudwatch_metrics_enabled = true
    bytes_scanned_cutoff_per_query     = 104857600 # 100 MiB por consulta
    engine_version {
      selected_engine_version = "Athena engine version 3"
    }
    result_configuration {
      output_location       = "s3://${aws_s3_bucket.datos.bucket}/athena-results/"
      expected_bucket_owner = local.cuenta
      encryption_configuration {
        encryption_option = "SSE_S3"
      }
    }
  }
}
