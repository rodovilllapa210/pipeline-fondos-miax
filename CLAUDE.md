# CLAUDE.md

Guía para Claude Code en este repositorio.

## Proyecto

Fund Intelligence: adquisición de KID de Bestinver y Azvalor, extracción, publicación
Parquet/Glue y consulta Athena desde Streamlit en EC2. Proyecto del curso MIAX 2026.
Ver `README.md` y `docs/` para arquitectura, operación y resultados del cierre v1.0.0.

## Entorno

- Entorno local Windows con Python 3.13 para las validaciones documentadas y entorno virtual en `.venv/` o `venv/` (no se versionan). Las imágenes Lambda fijan su propia versión de Python en cada Dockerfile.
- Dependencias generales en `requirements.txt` y específicas en cada etapa o en `streamlit_app/requirements.txt`.
- Ejecutar scripts desde la raíz del repo: `python <carpeta>/<script>.py`. Los scripts añaden la raíz al `sys.path` para importar `common`.

## Estructura

- `common/almacenamiento_s3.py`: almacenamiento compartido de las etapas documentales. Publicación analítica y consulta tienen sus propios adaptadores AWS.
- `webscrapper/descargar_kids_bestinver.py` y `descargar_kids_azvalor.py`: etapa 1, scraping; `webscrapper/app.py` selecciona la gestora.
- `pdf_markdown/pdf_a_markdown.py`: etapa 2, conversión de PDF a Markdown.
- `structured_output/extractor_kid.py`: etapa 3, extracción de datos del KID con un LLM.
- `athena_data_layer/`: etapa 4, publicación Parquet y registro de particiones Glue. Conserva el resumen de extracción y añade `publicacion` con resultado y fallos propios.
- Lambda: las cuatro carpetas de etapa tienen `Dockerfile`, `requirements.txt` y `app.py`. Las imágenes se construyen desde la raíz (`docker build -f <carpeta>/Dockerfile .`). Mantener compatibles `bucket`, `prefijo`, `fecha`, `claves` y `fallos`; Step Functions encadena los resúmenes y comprueba los fallos de cada etapa.
- Infraestructura: dos raíces Terraform independientes. `terraform/` gestiona el pipeline y su CI/CD OIDC; `terraform_streamlit/` gestiona EC2 y su rol de consulta. Usar siempre `-chdir` y el estado correcto; no ejecutar `destroy` en el pipeline para retirar la web. Las etapas están en `terraform/etapas.tf` y su orquestación en `terraform/step_functions.tf`. La etiqueta de cada imagen procede de `terraform/etiquetas_imagen.sh`; el workflow manual `.github/workflows/deploy.yaml` construye selectivamente y aplica si se marca `desplegar_infraestructura`. No hacer `apply` salvo que se pida; el procedimiento de operación está en `docs/despliegue-operacion.md`.
- `streamlit_app/`: dashboard independiente en EC2 con systemd, sin Dockerfile ni integración en el CI/CD del pipeline. No es una quinta Lambda.
- Almacenamiento: bucket privado configurado por entorno; PDF en `download/<gestora>/<AAAAMMDD>/`, Markdown en `markdown/...`, JSON en `extraction/...` y Parquet en `curated/fondos/...`. Las aplicaciones usan roles IAM sin credenciales permanentes. `descargas/` queda en `.gitignore` para las copias locales.

## Convenciones

- Código, comentarios, mensajes de consola y documentación en **español**.
- Scraping: `requests` + `lxml` con XPath mientras las webs sean HTML estático. Solo usar Selenium/Playwright si la página necesita JavaScript.
- Cada scraper:
  - usa los XPath encontrados en la web como selector principal, con un selector más general de respaldo que avisa por consola;
  - identifica los documentos por el texto del enlace normalizado (minúsculas, sin acentos);
  - deja una pausa entre peticiones (`--delay`) y envía un User-Agent de navegador;
  - sube los ficheros a S3 y acepta `--bucket`, `--prefijo` (por defecto, la gestora) y `--fecha` (AAAAMMDD, por defecto hoy);
  - nombra los ficheros `<slug-del-fondo>_<tipo>.pdf`;
  - termina con un resumen de subidas y fallos.
- Una nueva gestora va en su propio script `webscrapper/descargar_kids_<gestora>.py` y se documenta en el README como una sección nueva.

## Al terminar un cambio

- Actualizar `README.md` si cambia el uso, la salida o se añade una etapa.
- No hacer commit salvo que se pida.
