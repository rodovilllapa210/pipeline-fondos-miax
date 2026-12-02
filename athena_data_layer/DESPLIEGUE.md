# Despliegue y carga histórica

Región `eu-west-3`; bucket privado `miax14-pipeline-fondos`. La capa analítica está
desplegada y las dos capturas están publicadas. Los resultados comunicados para el cierre
figuran en [Validación](../docs/validacion.md). Los comandos de esta guía sirven para
operación o reproducción autorizadas; no se ejecutan durante la actualización documental.

## Bootstrap previo al workflow

El rol OIDC no puede darse permisos nuevos. Si se reproduce el despliegue en otro entorno,
un operador autorizado debe
actualizar `pipeline-fondos-despliegue` y crear/asociar la política separada
`pipeline-fondos-despliegue-athena` al rol configurado en `var.rol_despliegue`.
La separación evita ampliar indefinidamente una única política de IAM.

La política existente contempla el ECR y `iam:PassRole` del rol de publicación,
además de lectura de la política nueva. La política adicional permite exclusivamente:

- Crear y mantener `pipeline-fondos-publicacion-lambda`, incluida su política inline.
  Attach/Detach solo permite `AWSLambdaBasicExecutionRole`.
- Get/Create/Update/Delete de la base `pipeline_fondos` y tabla `fondos_kid`, más etiquetas,
  sobre sus ARN y el catálogo padre de la cuenta en `eu-west-3`.
- Crear y mantener el workgroup `pipeline-fondos`, incluidas sus etiquetas.

No se concede al rol OIDC capacidad de crear versiones de sus políticas ni de asociarse
políticas adicionales. Cambios futuros de estos permisos requieren de nuevo un operador.
No se modifica el proveedor OIDC ni su relación de confianza.

Para reproducir el bootstrap, desde la raíz y con una identidad administrativa autorizada,
revisar estos comandos PowerShell antes de ejecutarlos:

```powershell
bash terraform/etiquetas_imagen.sh | Set-Content -Encoding ascii terraform/imagenes.auto.tfvars.json
terraform -chdir=terraform init
terraform -chdir=terraform apply -target=aws_iam_policy.despliegue -target=aws_iam_role_policy_attachment.despliegue_athena
```

El operador necesita crear/asociar la política nueva y actualizar versiones de la
existente, además de acceso al backend; revisar el plan dirigido antes de aprobarlo.
Esto solo prepara permisos, no sustituye el despliegue completo. Si existen ya una
base o tabla homónimas fuera del estado Terraform, detenerse y acordar su adopción;
no intentar sobrescribirlas ni importar recursos sin autorización.

## CI/CD y recursos

El script de etiquetas descubre `*/Dockerfile` y la matriz consume sus claves: la
cuarta imagen se incorpora automáticamente sin modificar el workflow. Las etiquetas
siguen siendo SHA de cambios en la etapa o `common/`; la construcción sigue siendo
selectiva y `linux/amd64`. Tras comprobar el bootstrap, el despliegue manual es:

```powershell
gh workflow run deploy.yaml --ref main -f desplegar_infraestructura=true
```

Terraform gestiona ECR, Lambda de imagen x86_64, rol y logs mediante `local.etapas`,
además de la base Glue, tabla y workgroup. La Lambda tiene 1024 MiB y 180 s. El
workgroup fuerza resultados SSE-S3 privados en `athena-results/`, propietario esperado
de la cuenta y un límite de 100 MiB escaneados por consulta; no es un límite diario.
Scheduler no cambia. El error de extracción sigue evitando la publicación.

El rol Lambda solo lista `download/*`, `extraction/*`, `curated/fondos/*`, lee
`extraction/*` y `curated/fondos/*`, escribe `curated/fondos/*` y usa
`glue:GetTable`, `glue:GetPartition`, `glue:CreatePartition` sobre tabla/base/catálogo.
No tiene permisos para consultas Athena, Bedrock, modificar tablas ni borrar objetos.
Las particiones se registran con Glue, nunca con MSCK; Terraform no gestiona cada
partición dinámica.

## Rol de carga y consulta

La carga histórica necesita los mismos permisos S3/Glue que la Lambda, con la región
indicada. Debe ejecutarse después de que existan la base y tabla.

El principal de consulta/Streamlit se configura por separado: Athena
StartQueryExecution/GetQueryExecution/GetQueryResults/StopQueryExecution/GetWorkGroup
sobre el workgroup; GetDataCatalog sobre `AwsDataCatalog`; Glue
GetDatabase/GetTable/GetPartitions/GetPartition/BatchGetPartition sobre estos metadatos;
GetBucketLocation y listado acotado del bucket; GetObject en `curated/fondos/*` y
`athena-results/*`, y escritura/multipart solo en `athena-results/*`.
No necesita modificar Glue ni escribir Parquet. El bucket existente conserva el bloqueo
público. Si hay controles Lake Formation o KMS adicionales, la validación real deberá
comprobarlos; no se consultaron ni cambiaron en esta integración.

## Publicar los JSON históricos existentes

Estos comandos procesan todos los JSON de cada captura, contrastan los KID esperados
y registran Glue después de escribir/reutilizar el Parquet. No ejecutarlos hasta
aprobar el despliegue y comprobar permisos:

```powershell
.\.venv\Scripts\python.exe athena_data_layer/procesar_s3.py --bucket-origen miax14-pipeline-fondos --captura extraction/bestinver/20261130/ --registros-esperados 22 --region eu-west-3
.\.venv\Scripts\python.exe athena_data_layer/procesar_s3.py --bucket-origen miax14-pipeline-fondos --captura extraction/azvalor/20261201/ --registros-esperados 11 --region eu-west-3
```

No se usa `--reemplazar`: un destino distinto exige inspección y autorización explícita.
Si solo falló Glue, repetir el mismo comando recupera el registro sin reescribir S3.
No sustituirlo por una copia directa de archivos, que perdería las condiciones ETag.

Consulta de comprobación para el rol de consulta:

```powershell
aws athena start-query-execution --region eu-west-3 --work-group pipeline-fondos --query-string file://athena_data_layer/sql/03_verificacion_capturas.sql
```

El recuento real comunicado es Bestinver/20261130 = 22 y Azvalor/20261201 = 11,
total 33; véase el detalle en [Validación](../docs/validacion.md).
El comentario «pendiente de ejecutar» del archivo SQL refleja la preparación original
del guion, no el estado de cierre documentado; su consulta no se modifica.
En una reproducción, obtener el identificador de consulta y revisar estado y resultados
con `get-query-execution` y `get-query-results`. No publicar documentos ni resultados
individuales con información que no deba entregarse.

## Alcance de la validación

La carga de ambas capturas, la consulta de recuento y la reutilización mediante Step
Functions constan en el cierre. No se ha realizado una nueva ejecución completa con
las cuatro etapas y documentos nuevos tras integrar Athena. Las verificaciones
conservadas son las originales del extractor; no se sustituyen por los resultados
del validador independiente de Data Quality. El refuerzo de PR #7 está en Git,
sin reconstrucción de las imágenes desplegadas.
