# Capa Parquet, Glue y Athena

La cuarta Lambda recibe el resumen de extracción y reutiliza `procesar_captura` para
publicar `curated/fondos/<fuente>/<AAAAMMDD>/fondos.parquet`. Después registra la
partición `fuente, fecha_captura` en `pipeline_fondos.fondos_kid`. Terraform gestiona
la base, tabla y workgroup `pipeline-fondos` en `eu-west-3`, sin crear otro bucket.
La capa está desplegada y las capturas reales están publicadas. El alcance de la consulta
Athena y de la validación final de Step Functions está en
[Validación y resultados](../docs/validacion.md); no se repiten en este cierre documental.

## Contrato de datos y de Streamlit

Una fila por JSON, sin eliminar duplicados. Se conservan los diez campos de `datos`,
sus evidencias, `markdown_origen`, `json_origen`, `modelo` y las verificaciones originales
como `<campo>_verificada`: null no equivale a false. Las recuperaciones del validador
Data Quality no se importan ni sustituyen estos indicadores. Los JSON siguen siendo
la fuente de verdad; campos adicionales desconocidos no se proyectan al Parquet.

`fuente` identifica la procedencia documental, no la sociedad `gestora` del producto.
`fecha_captura` es la partición de ocho dígitos; `fecha_documento` es una fecha nullable.
Cero permanece cero y null permanece null. Los porcentajes usan double: no son
aritmética decimal exacta. `isin_formato_valido` comprueba formato, no checksum;
`isin_duplicado_captura` señala todas las filas repetidas, sin fusionarlas.

Los costes se conservan literalmente. `<coste>_condicionado` detecta expresiones como
«hasta», «durante» o «en caso de» en la evidencia, con la misma heurística del validador;
no certifica vigencia ni incondicionalidad. Sin evidencia, la marca es null.
Las consultas no deben presentar estos valores como comisiones vigentes confirmadas.
`columnas_glue.json` contiene el esquema que consume Terraform; una prueba lo contrasta
con el esquema Arrow. `sql/01_tabla.sql` es una referencia, no un segundo despliegue.

Streamlit consulta `pipeline_fondos.fondos_kid` en el workgroup `pipeline-fondos`,
filtrando explícitamente `fuente` y `fecha_captura`. Resultados privados en
`s3://miax14-pipeline-fondos/athena-results/`. La salida Terraform `athena` publica este
contrato. Streamlit y su rol de consulta se gestionan por separado en `terraform_streamlit/`.

## Completitud y recuperación

Se contrastan los JSON disponibles con los KID `_datos_fundamentales.pdf` de la misma
captura y, en Lambda, con todas las `claves` recibidas. Deben coincidir exactamente.
Se excluyen fichas y manifiestos del conjunto de PDF esperado. No se deduce completitud
solo del número de JSON. La referencia son los PDF ya almacenados: esto no certifica
por sí mismo que el scraping original obtuviera todos los productos de la web.

Un lote parcial de recuperación no publica, aunque haya otros JSON disponibles en S3:
se devuelve `publicacion.estado=omitida_captura_incompleta`, `publicado=false`, un motivo
y ninguna ruta Parquet. Step Functions conserva ese resultado explícito y permite que
la recuperación termine. Una vez completa la captura, la CLI puede publicar todos sus
JSON sin repetir scraping, OCR ni inferencias. JSON adicionales o falta de PDF de
referencia también impiden publicar. El transformador local aislado no comprueba S3.

El handler conserva en raíz `bucket`, `prefijo`, `fecha`, `claves`, `extraidos`, `omitidos`
y `fallos` de extracción y añade `publicacion` con registros, ruta, estado y partición.
Una extracción con fallos no llega a publicación en Step Functions y se rechaza también
en el handler. Los errores S3/Glue y conflictos se propagan, sin resultado satisfactorio.

Se leen los JSON con `IfMatch` y se vuelven a listar JSON y PDF antes de publicar.
La creación usa `IfNoneMatch=*`; el reemplazo requiere `--reemplazar` y ETag coincidente.
Otros Parquet en la misma partición se rechazan para evitar filas adicionales en Athena.
La Lambda automática no permite reemplazos. Un Parquet idéntico se reutiliza; se vuelve
a registrar Glue incluso en ese caso. Una partición existente debe coincidir en valores,
ubicación, columnas y formato; nunca se actualiza para resolver un conflicto.
S3 y Glue no son una transacción: si Glue falla, el Parquet puede quedar pendiente de
registro. Repetir la misma captura permite recuperarlo sin reescribir el objeto.
Evitar escritores simultáneos: un origen que cambie después de la última comprobación
no queda protegido por una instantánea transaccional. Un cambio de bytes del PDF con
JSON antiguos tampoco se detecta semánticamente. Revisar la captura antes de publicarla.

## Validación local

```powershell
.\.venv\Scripts\python.exe -m pip install -r athena_data_layer/requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s athena_data_layer/tests -v
.\.venv\Scripts\python.exe -m pip check
terraform -chdir=terraform fmt -check
terraform -chdir=terraform validate
git diff --check
```

Las pruebas locales usan datos sintéticos, bloqueos de red y clientes AWS simulados.
PyArrow 22 está fijado para evitar cambios de serialización
entre ejecuciones. Docker usa Lambda Python 3.13 y paquetes binarios para x86_64;
la arquitectura se fija en Terraform y en el workflow. La validación real de reutilización
de la cuarta etapa no equivale a una nueva ejecución completa con documentos nuevos.
El bloqueo y reemplazo atómico del transformador local original se conservan.

Véase [DESPLIEGUE.md](DESPLIEGUE.md) para bootstrap, permisos y procedimientos de
carga histórica y consulta. Son instrucciones operativas, no acciones de este cierre.
