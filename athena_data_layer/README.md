# Capa de datos para Athena

Transformación local de JSON de KID a Parquet y definiciones SQL para Glue y Athena. Se ha validado una captura sintética aislada en AWS; la integración automática con el pipeline está pendiente.

## Entorno e integración

La región prevista para la integración del equipo es `eu-west-3` (París). El bucket de datos se configura durante la integración y debe confirmarse contra la infraestructura efectiva del equipo; el SQL mantiene el marcador `BUCKET_DATOS`. Esta carpeta no despliega recursos ni modifica el pipeline existente.

El 1 de diciembre de 2026 se validaron dos registros sintéticos en un entorno aislado en `eu-north-1`: Athena devolvió dos filas, una con ISIN y gastos informados, una entrada de coste cero y dos salidas nulas. La prueba se realizó con la estructura anterior de carpetas tipo Hive (`fuente=.../fecha_captura=...`). La estructura actual `<fuente>/<fecha>/` y su registro explícito de particiones requieren una nueva validación de integración en AWS. No se han probado capturas reales ni automatizado la integración.

El enunciado de la práctica pide PostgreSQL. El documento 02_athena_data_layer.md afirma que el profesor admite Athena como alternativa; el enunciado no recoge esa excepción. El equipo debe confirmar la aceptación de Athena.

El transformador admite una captura local o una captura en S3, con el formato emitido por `structured_output/extractor_kid.py`. La captura debe estar completa antes de ejecutarlo. La carga a S3 se realiza con el adaptador independiente descrito abajo; todavía no está conectada a Step Functions ni registra automáticamente las particiones en Glue.

## Ejecución con S3

El extractor guarda los JSON como `extraction/<fuente>/<AAAAMMDD>/<archivo>.json`. El adaptador obtiene la fuente y la fecha de esa ruta, lee todos los JSON directamente contenidos en ella y genera `curated/fondos/<fuente>/<AAAAMMDD>/fondos.parquet`. La fecha es la captura, no la fecha del documento. Ni la fuente ni la fecha se obtienen del campo `gestora` del JSON. El evento de la etapa anterior ya contiene `bucket`, `prefijo`, `fecha` y `claves`, pero su conexión automática con este adaptador es trabajo pendiente.

```powershell
python athena_data_layer/procesar_s3.py --bucket-origen BUCKET_ORIGEN --captura extraction/azvalor/20261201/ --region eu-west-3
```

El ejemplo escribe en el mismo bucket de origen. Para separar buckets, añadir `--bucket-destino BUCKET_DESTINO`; debe confirmarse la configuración real con el equipo. La captura se selecciona mediante su ruta: el proceso no descubre ni programa por sí solo todas las fuentes o fechas. Sus credenciales son las habituales de AWS y se necesitan permisos de listado y lectura del origen y listado, lectura y escritura del destino. El listado del destino permite distinguir un objeto ausente de un acceso denegado. Los buckets deben poder accederse con el perfil configurado; no se crean recursos ni permisos.

El adaptador procesa la captura completa, comprueba los ETag durante la lectura y vuelve a listar antes de publicar para detectar cambios; no ofrece una instantánea transaccional si el origen cambia después de la comprobación. Solo debe ejecutarse cuando la etapa anterior haya terminado. Reutiliza un Parquet idéntico; si existe otro contenido, exige `--reemplazar` y utiliza una escritura condicional por ETag para evitar sobrescribir cambios concurrentes. Si el destino no existe, también utiliza una creación condicional. La salida informa del bucket, fuente, fecha y clave; no registra la partición de Glue. El código usa directamente el cliente S3 para operaciones condicionales y comprobación de ETag, que el helper común actual no expone; coordinar esta excepción con integración.

## Ejecución local

Una repetición local con el mismo contenido reutiliza el Parquet. Si cambia el contenido, el programa exige `--reemplazar` y sustituye la partición completa; antes de usarlo hay que comprobar que la entrada no es parcial. Un bloqueo impide dos escrituras locales simultáneas de la misma partición. Si se interrumpe el proceso y queda `.procesando.lock`, comprobar que no haya ningún proceso activo antes de retirarlo. La sustitución local usa un archivo temporal y os.replace.

```powershell
python -m pip install -r athena_data_layer/requirements.txt
python athena_data_layer/transformar.py --entrada athena_data_layer/fixtures/entrada --salida SALIDA_LOCAL --fuente bestinver --fecha 20261127
python -m unittest discover -s athena_data_layer/tests -v
```

La carpeta de salida contiene `curated/fondos/bestinver/20261127/fondos.parquet`. No publicar los datos reales ni el resultado de pruebas en el repositorio. Los JSON de ejemplo son sintéticos.

Conserva los diez campos del anexo, evidencias, verificaciones, nombre del modelo y rutas de origen. Los campos ausentes permanecen null; una verificación ausente no equivale a false. Los porcentajes 1.8 representan 1,8 %. Los valores numéricos usan double (coma flotante; no precisión decimal exacta). La fecha del documento es date y la fecha de captura es una partición AAAAMMDD. Una fila representa un JSON de origen en una captura. Los ISIN repetidos en la captura se marcan, no se fusionan; isin_formato_valido comprueba solo el formato, no el dígito de control.

El origen JSON se reconstruye usando fuente, fecha y nombre local bajo extraction/: esos argumentos deben corresponder a la ruta real en S3. Campos adicionales desconocidos no se incluyen en el Parquet; el JSON original debe conservarse como fuente de verdad.

La tabla tiene columnas de partición `fuente` y `fecha_captura`, pero sus carpetas no son de estilo Hive: cada partición debe registrarse explícitamente con su ubicación tras publicar una captura. La consulta de último ISIN omite las capturas ambiguas más recientes, sin recurrir silenciosamente a una fecha anterior. No se han integrado IAM, orquestación, API ni Streamlit.

## Integración propuesta para el responsable de AWS

1. Verificar que la entrada contiene la captura completa descargada desde `extraction/<fuente>/<fecha>/` y ejecutar el transformador en un directorio de trabajo privado. No añadir los JSON reales al repositorio.
2. Revisar filas, incidencias y permisos. Publicar `fondos.parquet` en la ruta equivalente bajo `s3://<bucket>/curated/fondos/`. No publicar ficheros temporales o bloqueos. Una subida directa reemplaza el objeto existente: coordinarla para evitar escritores simultáneos y comprobar el contenido antes de reemplazarlo.
3. Sustituir `BUCKET_DATOS` en una copia local de `sql/01_tabla.sql` y ejecutar sus sentencias individualmente en Athena, con una ubicación privada para resultados. Registrar cada partición mediante `ALTER TABLE ADD IF NOT EXISTS PARTITION` con la ubicación exacta `curated/fondos/<fuente>/<fecha>/`; repetirlo para cada captura nueva. `MSCK REPAIR TABLE` no descubre esta estructura. La creación con `IF NOT EXISTS` no actualiza una tabla o partición que ya tuviera otro esquema o ubicación.
4. Ejecutar `sql/02_consultas.sql` individualmente, verificar filas, fechas, nulos, duplicados y consultas sobre dos capturas; adaptar los valores de ejemplo. Comparar los resultados con los JSON y conservar evidencias de la prueba. Configurar la integración en el pipeline existente solo después de acordarla con el responsable.

El rol de publicación necesitará, como mínimo, lectura de los objetos de extracción y escritura en el prefijo `curated/fondos/`. El rol de consulta necesitará permisos para Athena, lectura de los objetos Parquet y metadatos de Glue, y acceso a la ubicación de resultados de Athena. La creación de tabla y particiones requiere además permisos de modificación de metadatos Glue; si hay cifrado con KMS o controles de Lake Formation, se necesitan sus permisos correspondientes. Los permisos exactos dependen del catálogo, el workgroup, el bucket y la configuración de la cuenta y deben revisarse antes del despliegue. Mantener el bucket privado.

## Límites conocidos

La validación de ISIN comprueba la estructura, no su dígito de control. Los duplicados se señalan pero no se eliminan: un archivo por origen es la unidad conservada. Las validaciones no verifican que los costes sean vigentes ni confirman la corrección semántica de la evidencia. La ausencia de una evidencia se representa como null; una búsqueda textual positiva no equivale a una validación humana. Los campos adicionales al contrato permanecen en el JSON original, no en la tabla. Para una publicación automática y segura en S3 y la integración con Step Functions se necesita trabajo adicional coordinado con el equipo.
