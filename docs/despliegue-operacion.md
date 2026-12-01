# Despliegue y operación

## Infraestructura

Región AWS: eu-west-3.

Terraform gestiona los recursos del pipeline y utiliza un backend
remoto S3 con versionado y bloqueo del estado.

El bootstrap IAM y los recursos de estado deben estar configurados
antes del primer despliegue.

La cuarta etapa Parquet/Glue/Athena requiere un bootstrap IAM adicional antes del
workflow. Sus permisos, comandos propuestos de despliegue y carga histórica están en
[athena_data_layer/DESPLIEGUE.md](../athena_data_layer/DESPLIEGUE.md).

## CI/CD

Workflow: .github/workflows/deploy.yaml

El despliegue se inicia manualmente desde GitHub Actions,
utilizando la rama main y autenticación OIDC.

| Fase | Acción |
|---|---|
| Preparar | Calcular etiquetas y verificar imágenes ECR |
| Construir | Construir únicamente imágenes inexistentes |
| Aplicar | Ejecutar Terraform plan y apply |

Las imágenes se etiquetan mediante el SHA de los commits
que afectan a cada etapa.

La variable de repositorio AWS_DEPLOY_ROLE_ARN identifica
el rol autorizado para el despliegue.

Con desplegar_infraestructura desmarcado, el workflow puede preparar
ECR y construir imágenes, pero no actualiza las Lambda ni Step Functions.

## Verificación Terraform

Con el backend inicializado y las etiquetas de imagen actualizadas:

```powershell
terraform -chdir=terraform validate
terraform -chdir=terraform plan -no-color
```

El resultado esperado tras un despliegue satisfactorio es No changes.

## Ejecución de Step Functions

Máquina de estados: pipeline-fondos.

Ejemplo de entrada para procesamiento completo:

```json
{
  "modo": "completo",
  "bucket": "BUCKET_DATOS",
  "prefijo": "bestinver",
  "fecha": "AAAAMMDD",
  "delay": 2.0
}
```

Ejemplo de recuperación desde PDF:

```json
{
  "modo": "desde_pdf",
  "bucket": "BUCKET_DATOS",
  "prefijo": "bestinver",
  "fecha": "AAAAMMDD",
  "claves": [
    "download/bestinver/AAAAMMDD/fondo_datos_fundamentales.pdf"
  ]
}
```

El modo desde_markdown utiliza claves equivalentes de la capa markdown
con extensión .md.

Sustituir los valores de ejemplo por los correspondientes al entorno.

Las ejecuciones pueden iniciarse desde la consola AWS o mediante AWS CLI.

## Recuperación de errores

| Error | Acción |
|---|---|
| EntradaInvalida | Revisar modo y parámetros |
| DescargaIncompleta | Revisar scraping y disponibilidad |
| ConversionIncompleta | Revisar PDF y logs de conversión |
| ExtraccionIncompleta | Revisar Markdown y extracción |
| PublicacionIncompleta | Revisar captura, escritura condicional y partición Glue |

Los resultados correctos permanecen en S3 y pueden reutilizarse
en ejecuciones posteriores.

## Monitorización

Historial de ejecuciones disponible en Step Functions.

Grupos de logs CloudWatch:

- /aws/lambda/pipeline-fondos-descarga
- /aws/lambda/pipeline-fondos-markdown
- /aws/lambda/pipeline-fondos-extraccion
- /aws/lambda/pipeline-fondos-publicacion (tras desplegar la cuarta etapa)

Retención configurada: 7 días.

## Control de costes

- Reutilización de resultados existentes.
- Selección exclusiva de KID para procesamiento posterior.
- Construcción selectiva de imágenes.
- Scheduler deshabilitado durante las pruebas.
- Concurrencia limitada de conversión documental.

La programación definida corresponde al día 15 de cada mes a las
09:00, zona horaria Europe/Madrid.

No habilitar el Scheduler ni ejecutar nuevos lotes sin comprobar
previamente el presupuesto disponible.
