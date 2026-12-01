-- Referencia del esquema; Terraform gestiona la base y tabla. No ejecutar en paralelo a Terraform.
-- Sustituir BUCKET_DATOS solo si se usa fuera de esta infraestructura.
CREATE DATABASE IF NOT EXISTS pipeline_fondos;

CREATE EXTERNAL TABLE IF NOT EXISTS pipeline_fondos.fondos_kid (
  isin string, nombre_producto string, nombre_clase string, gestora string,
  fecha_documento date, sri int, periodo_mantenimiento_anios double,
  gastos_corrientes_pct double, costes_entrada_pct double, costes_salida_pct double,
  isin_evidencia string, nombre_producto_evidencia string, nombre_clase_evidencia string,
  gestora_evidencia string, fecha_documento_evidencia string, sri_evidencia string,
  periodo_mantenimiento_anios_evidencia string, gastos_corrientes_pct_evidencia string,
  costes_entrada_pct_evidencia string, costes_salida_pct_evidencia string,
  isin_verificada boolean, nombre_producto_verificada boolean, nombre_clase_verificada boolean,
  gestora_verificada boolean, fecha_documento_verificada boolean, sri_verificada boolean,
  periodo_mantenimiento_anios_verificada boolean, gastos_corrientes_pct_verificada boolean,
  costes_entrada_pct_verificada boolean, costes_salida_pct_verificada boolean,
  gastos_corrientes_pct_condicionado boolean, costes_entrada_pct_condicionado boolean,
  costes_salida_pct_condicionado boolean,
  json_origen string, markdown_origen string, modelo string,
  campos_informados int, isin_formato_valido boolean, isin_duplicado_captura boolean
)
PARTITIONED BY (fuente string, fecha_captura string)
STORED AS PARQUET
LOCATION 's3://BUCKET_DATOS/curated/fondos/';

-- Ejemplo: registrar cada captura después de publicarla. Sustituir fuente,
-- fecha y BUCKET_DATOS para cada carpeta. Las rutas no son de estilo Hive:
-- MSCK REPAIR TABLE no descubre estas particiones.
ALTER TABLE pipeline_fondos.fondos_kid ADD IF NOT EXISTS
PARTITION (fuente = 'bestinver', fecha_captura = '20261127')
LOCATION 's3://BUCKET_DATOS/curated/fondos/bestinver/20261127/';
