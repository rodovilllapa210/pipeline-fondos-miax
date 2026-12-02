# Despliegue y operación

## Estado y separación de recursos

Región del proyecto: eu-west-3. Pipeline, capa analítica y dashboard están desplegados;
las comprobaciones comunicadas para el cierre están en [Validación](validacion.md).
Esta actualización documental no ejecuta comandos AWS ni modifica infraestructura.

| Raíz | Gestión | Clave de estado S3 |
|---|---|---|
| terraform/ | Cuatro Lambda, Step Functions, S3, Glue, Athena y Scheduler | pipeline-fondos/terraform.tfstate |
| terraform_streamlit/ | EC2, security group y rol de Fund Intelligence | fund-intelligence/terraform.tfstate |

El backend del pipeline está definido en su configuración. La raíz web recibe el bucket
de estado existente al inicializarse y mantiene otra clave. Mantener el bloqueo y versionado
del estado. Versionar los archivos `.terraform.lock.hcl` y excluir las variables reales de Git.

Usar siempre -chdir con la raíz correcta y revisar cuenta, región, backend y plan.
**No ejecutar terraform destroy en terraform/ para parar o retirar el dashboard.**
La pausa normal de la demostración consiste en detener EC2, conservando el pipeline.

## CI/CD del pipeline

El workflow .github/workflows/deploy.yaml se inicia manualmente sobre main y usa
OIDC con el rol indicado por la variable de repositorio AWS_DEPLOY_ROLE_ARN.
Prepara repositorios ECR, calcula etiquetas por SHA de cambios en cada etapa o common/,
construye solo imágenes inexistentes y aplica infraestructura si se marca
desplegar_infraestructura.

Con esa opción desmarcada puede preparar ECR y construir imágenes, pero no actualiza
Lambda ni Step Functions. El refuerzo de exclusiones de PR #7 está en Git; no se han
reconstruido las imágenes desplegadas para incorporarlo.

Los permisos de despliegue y su bootstrap están descritos en
[athena_data_layer/DESPLIEGUE.md](../athena_data_layer/DESPLIEGUE.md).
La raíz web se administra por separado; no pertenece a este workflow.
Su [guía EC2](../streamlit_app/DESPLIEGUE.md) contiene variables, instalación y retirada.

## Ejecución de Step Functions

La máquina pipeline-fondos admite estos modos:

| Modo | Inicio y recorrido |
|---|---|
| completo | Descarga, Markdown/OCR, extracción y publicación |
| desde_pdf | PDF almacenados, Markdown/OCR, extracción y publicación |
| desde_markdown | Markdown almacenados, extracción y publicación |

Entrada de ejemplo para una captura nueva:

```json
{
  "modo": "completo",
  "bucket": "BUCKET_DATOS",
  "prefijo": "bestinver",
  "fecha": "AAAAMMDD",
  "delay": 2.0
}
```

Para Azvalor, usar prefijo=azvalor. Los modos de recuperación requieren claves
explícitas de PDF o Markdown. Ejemplo desde Markdown:

```json
{
  "modo": "desde_markdown",
  "bucket": "BUCKET_DATOS",
  "prefijo": "bestinver",
  "fecha": "AAAAMMDD",
  "claves": ["markdown/bestinver/AAAAMMDD/fondo_datos_fundamentales.md"]
}
```

Sustituir los marcadores por datos del entorno. Si se pretende publicar la captura,
incluir todas sus claves: un lote parcial puede finalizar con omisión explícita de
publicación. No confundir SUCCEEDED con documentos o inferencias nuevos; comprobar
extraidos, omitidos, fallos y publicacion.

## Arranque y parada de Fund Intelligence

Los siguientes comandos PowerShell son instrucciones para el operador autorizado,
desde la raíz del repositorio. Requieren AWS CLI configurada; no contienen credenciales
ni identificadores reales.

Obtener la instancia desde el estado independiente:

```powershell
$idDashboard = terraform -chdir=terraform_streamlit output -raw instance_id
```

Arrancar la instancia y esperar:

```powershell
aws ec2 start-instances --region eu-west-3 --instance-ids $idDashboard
aws ec2 wait instance-running --region eu-west-3 --instance-ids $idDashboard
```

Obtener la IP pública actual después del arranque:

```powershell
$ipDashboard = aws ec2 describe-instances --region eu-west-3 --instance-ids $idDashboard --query 'Reservations[0].Instances[0].PublicIpAddress' --output text
"http://{0}:8501" -f $ipDashboard
```

La IP puede cambiar al detener/arrancar. No confiar en una IP guardada ni en un output
Terraform sin refrescar. La URL de entrega se comunicará separadamente al profesor.

systemd habilita fund-intelligence.service al instalar la aplicación y lo inicia
automáticamente al arrancar EC2; el servicio también reinicia Streamlit ante fallos.
El estado de instancia running puede preceder a la disponibilidad de la aplicación.
Comprobar por SSH en la instancia:

```bash
sudo systemctl status fund-intelligence --no-pager
curl --fail http://127.0.0.1:8501/_stcore/health
sudo journalctl -u fund-intelligence -n 100 --no-pager
```

Para pausar la demostración:

```powershell
aws ec2 stop-instances --region eu-west-3 --instance-ids $idDashboard
aws ec2 wait instance-stopped --region eu-west-3 --instance-ids $idDashboard
```

No deshabilitar el servicio systemd al pausar EC2 si debe arrancar automáticamente
en la siguiente sesión. La retirada definitiva de la raíz web requiere revisar su
plan y sus recursos; no afecta al estado del pipeline.

## Recuperación y monitorización

| Error | Revisión |
|---|---|
| EntradaInvalida | Modo, bucket, fuente, fecha y claves |
| DescargaIncompleta | Disponibilidad de la web y fallos de descarga |
| ConversionIncompleta | PDF y logs de conversión |
| ExtraccionIncompleta | Markdown, permisos y respuesta del modelo |
| PublicacionIncompleta | Completitud, conflictos S3 y partición Glue |

Los resultados correctos se conservan en S3 para recuperación. Si solo falló Glue,
repetir la publicación de la misma captura permite registrar el Parquet existente;
no sustituir el procedimiento por una copia directa de archivos.

Consultar el historial de Step Functions y los grupos con prefijo
`/aws/lambda/pipeline-fondos-` y sufijos `descarga`, `markdown`, `extraccion` y
`publicacion`, con retención configurada de siete días.
El servicio web registra en journald. No publicar logs con rutas o identificadores
del entorno.

## Programación y costes

El Scheduler está deshabilitado; su programación configurada es el día 15 de cada
mes a las 09:00, Europe/Madrid, para la fuente definida en Terraform (Bestinver por defecto). No equivale
a una programación activa de ambas gestoras.

Detener EC2 reduce el consumo de cómputo, pero no elimina el disco EBS ni los costes
residuales de S3, ECR, logs y almacenamiento/versiones del estado Terraform.
Mientras esté encendida, la instancia y su IPv4 pública pueden generar costes;
las consultas Athena y nuevas inferencias también consumen presupuesto.
El límite de 100 MiB del workgroup se aplica a cada consulta, no al gasto total.
Mantener Scheduler deshabilitado y revisar el presupuesto antes de nuevas capturas.
