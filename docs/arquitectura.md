# Arquitectura técnica

## Dos capas independientes

El pipeline serverless adquiere y publica datos de Bestinver y Azvalor. La capa web
consulta la información publicada mediante Athena. El [diagrama del README](../README.md#arquitectura)
muestra ambos recorridos; Streamlit no es una quinta Lambda ni forma parte del
CI/CD del pipeline.

| Componente | Responsabilidad |
|---|---|
| Cuatro Lambda y ECR | Descarga PDF, Markdown/OCR, extracción y publicación Parquet |
| S3 privado | PDF, Markdown, JSON, Parquet y resultados de consulta |
| Amazon Bedrock | Extracción estructurada con evidencias |
| Step Functions | Orquestación, reutilización y control de fallos |
| EventBridge Scheduler | Programación del pipeline; actualmente deshabilitado |
| Glue Data Catalog | Esquema y particiones analíticas |
| Athena | Consulta de los Parquet publicados |
| EC2 y systemd | Ejecución y arranque automático de Fund Intelligence |
| IAM y CloudWatch | Roles de servicio, permisos y registros |
| Terraform y GitHub Actions | Infraestructura y CI/CD del pipeline mediante OIDC |

## Persistencia y contrato analítico

```text
download/<fuente>/<AAAAMMDD>/
markdown/<fuente>/<AAAAMMDD>/
extraction/<fuente>/<AAAAMMDD>/
curated/fondos/<fuente>/<AAAAMMDD>/fondos.parquet
athena-results/
```

S3 bloquea el acceso público y cifra el almacenamiento. Los PDF y los JSON con
evidencias se conservan como origen documental. La fecha de captura permanece
separada de la fecha de elaboración del KID.

La cuarta etapa publica una fila por JSON y registra en Glue la partición
fuente, fecha_captura de pipeline_fondos.fondos_kid. No elimina duplicados ni
reemplaza las verificaciones originales por las del validador independiente.
Los diez campos son ISIN, producto, clase, gestora, fecha documental, SRI, periodo
recomendado y costes corrientes, de entrada y de salida. Se conservan evidencias,
modelo y trazabilidad; cero y null son distintos.
El contrato y los controles de completitud están en
[athena_data_layer/README.md](../athena_data_layer/README.md).

## Orquestación y recursos Lambda

Step Functions usa Amazon States Language y JSONata. El modo completo comienza
en descarga; desde_pdf comienza en conversión y desde_markdown en extracción.
Después de cada etapa se comprueban los fallos. Markdown distribuye los PDF
mediante Map con concurrencia por defecto de dos. Hay reintentos controlados
para errores transitorios de Lambda.

| Etapa | Memoria configurada | Timeout |
|---|---:|---:|
| Descarga Bestinver/Azvalor | 256 MiB | 300 s |
| Markdown y OCR | 3008 MiB | 900 s |
| Extracción Bedrock | 512 MiB | 900 s |
| Publicación Parquet y registro Glue | 1024 MiB | 180 s |

Las cuatro funciones usan imágenes Docker x86_64. El extractor utiliza
global.moonshotai.kimi-k3.1 mediante ChatBedrockConverse, un esquema Pydantic
y el método json_schema. Cada campo informado incorpora evidencia textual.
Data Quality se ejecuta por separado; no es una quinta etapa de Step Functions.

## Reutilización y consistencia

Markdown y extracción reutilizan resultados existentes por nombre. Step Functions
mantiene sobrescribir=false. Repetir fuente y fecha puede sobrescribir PDF y
manifiesto sin regenerar Markdown/JSON: usar una fecha nueva para documentos nuevos
o revisar y regenerar de forma controlada.

La publicación contrasta los JSON con los KID almacenados y las claves recibidas.
Un lote parcial puede terminar con publicacion.estado=omitida_captura_incompleta;
SUCCEEDED no implica siempre una publicación nueva. La creación/reutilización del
Parquet y el registro de Glue evitan duplicaciones y rechazan conflictos. S3 y Glue
no forman una transacción: si falla el registro, repetir la captura permite recuperarlo.

## Capa web

Fund Intelligence ejecuta Streamlit en EC2 Amazon Linux 2023 x86_64, t3.small,
con systemd. Su instance profile permite consultar Athena, leer metadatos Glue y
Parquet, y escribir/leer resultados de consulta. No permite leer documentos originales,
modificar Glue, publicar Parquet ni invocar Bedrock o Lambda.

La consulta predefinida recupera hasta las cinco capturas más recientes por fuente.
Por defecto el dashboard selecciona la última de cada una; los filtros operan en
memoria. La caché dura 900 s y el límite es de 2000 filas, con rechazo del exceso.
El workgroup limita cada consulta a 100 MiB escaneados; no es un presupuesto diario.
Las evidencias completas y las rutas internas no se proyectan al navegador.

## Infraestructura y seguridad

| Raíz Terraform | Alcance | Clave de estado S3 |
|---|---|---|
| terraform/ | Pipeline, catálogo, workgroup, roles y Scheduler | pipeline-fondos/terraform.tfstate |
| terraform_streamlit/ | EC2, security group y rol de consulta | fund-intelligence/terraform.tfstate |

Ambos backends usan bloqueo S3. Compartir un bucket de estado no significa compartir
el mismo estado. El despliegue web no amplía el rol OIDC ni modifica el Scheduler.
Las aplicaciones usan roles IAM sin credenciales permanentes; GitHub Actions usa OIDC.

EC2 exige IMDSv2, cifra el disco y restringe SSH a la dirección de administración
configurada. HTTP en 8501 es público solo durante la demostración temporal.
El [informe de validación](validacion.md#seguridad) delimita la auditoría estática,
el refuerzo de exclusiones y la información que permanece en el historial.
