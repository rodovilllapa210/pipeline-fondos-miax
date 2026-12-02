# Fund Intelligence — cierre v1.0.0

**XIV Máster en Inteligencia Artificial y Computación Cuántica — Instituto BME**

Taller de Puesta en Producción | Diciembre de 2026

Proyecto académico para adquirir KID de Bestinver y Azvalor, extraer diez campos
financieros con evidencias y consultarlos en un dashboard. El pipeline de datos es
serverless; la aplicación web Streamlit se ejecuta por separado en EC2.
Este es el cierre documental de v1.0.0; la etiqueta todavía no se ha publicado.

## Arquitectura

```mermaid
flowchart TD
    subgraph Pipeline["Adquisición y publicación de datos"]
        B[Bestinver y Azvalor] --> L1["1. Lambda: descarga PDF"]
        L1 --> PDF[("S3 privado: PDF")]
        PDF --> L2["2. Lambda: Markdown y OCR"]
        L2 --> MD[("S3 privado: Markdown")]
        MD --> L3["3. Lambda: extracción estructurada"]
        BR[Amazon Bedrock] <--> L3
        L3 --> JSON[("S3 privado: JSON con evidencias")]
        JSON --> L4["4. Lambda: publicación Parquet"]
        L4 --> PQ[("S3 privado: Parquet")]
        L4 --> GL[Glue Data Catalog]
        JSON -.-> DQ[Data Quality independiente]
        SC[EventBridge Scheduler deshabilitado] -.-> SF[Step Functions]
        SF -.-> L1
        SF -.-> L2
        SF -.-> L3
        SF -.-> L4
        CI["GitHub Actions + OIDC"] --> TF["Terraform: raíz terraform/"]
        TF -.-> SF
    end
    subgraph Web["Capa web de consulta"]
        TW["Terraform: raíz terraform_streamlit/"] -.-> UI["Fund Intelligence: Streamlit en EC2"]
        UI <--> AT[Athena]
        GL -.-> AT
        PQ --> AT
        AT --> RES[("S3 privado: resultados Athena")]
    end
```

Las cuatro Lambda usan imágenes Docker en ECR. Streamlit funciona en Amazon Linux
2023, instancia t3.small, con arranque automático mediante systemd; tiene un rol IAM
de consulta y no ejecuta el pipeline ni invoca Bedrock. Las aplicaciones usan roles
IAM sin credenciales permanentes. Las dos raíces Terraform mantienen estados separados.

## Datos publicados y resultados

| Captura analítica | KID |
|---|---:|
| Bestinver · 20261130 | 22 |
| Azvalor · 20261201 | 11 |
| **Total publicado** | **33** |

Sobre esos 33 registros se evaluaron **330 campos**: 310 informados y 20 nulos,
con una cobertura del **93,94 %**. Los 310 campos informados tuvieron coincidencia
textual en la validación independiente. Cinco documentos presentan advertencias
relativas a ocho campos de costes condicionados.

La coincidencia textual acredita trazabilidad, no exactitud semántica ni vigencia
de las comisiones. Los **55 KID procesados históricamente** corresponden a dos
capturas Bestinver y una Azvalor; no son 55 registros analíticos publicados.

La validación final de Step Functions del 02/12/2026 terminó en SUCCEEDED en
18,33 s: reutilizó 22 JSON, el Parquet y la partición Glue, sin extracciones nuevas
ni fallos. Se ejecutó en modo desde_markdown; no fue un recorrido nuevo desde scraping.
Los tiempos, pruebas AWS y alcance de las cifras están en [Validación](docs/validacion.md).

## Consulta e instalación local

Fund Intelligence ofrece resumen, explorador, filtros, comparación de dos a cuatro
productos, trazabilidad y exportación CSV. La URL pública de entrega se facilitará
separadamente al profesor; no se publica en el repositorio.

Para previsualizar la aplicación con datos sintéticos, sin AWS, desde la raíz y con
Python 3.13 y Git instalados:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r streamlit_app/requirements.txt
$env:FUND_DEMO = '1'
.\.venv\Scripts\python.exe -m streamlit run streamlit_app/app.py --server.address=127.0.0.1 --browser.gatherUsageStats=false
```

La demo no sustituye silenciosamente los datos reales cuando Athena falla.
Las dependencias del procesamiento documental están en requirements.txt y las de cada
etapa en su carpeta. Véase [Streamlit](streamlit_app/README.md) para el contrato de consulta.

## Operación y documentación

Step Functions admite completo, desde_pdf y desde_markdown. Los tres modos alcanzan
la publicación analítica cuando la captura está completa; los lotes parciales de
recuperación pueden finalizar con una omisión explícita de publicación.

- [Arquitectura y contratos](docs/arquitectura.md).
- [Despliegue, estados, arranque/parada de EC2 y costes](docs/despliegue-operacion.md).
- [Validación, resultados y auditoría de seguridad](docs/validacion.md).
- [Scrapers](webscrapper/README_scrapers.md), [Parquet/Glue/Athena](athena_data_layer/README.md)
  y [despliegue EC2](streamlit_app/DESPLIEGUE.md).

El Scheduler permanece deshabilitado. El CI/CD del pipeline se inicia manualmente
con GitHub Actions y OIDC; el despliegue de Streamlit es independiente.

## Seguridad y limitaciones

Git y Docker incorporan las exclusiones reforzadas en PR #7; los fixtures Morningstar
contienen valores sintéticos en la versión actual. La auditoría estática previa no
detectó credenciales privadas, pero no garantiza la ausencia absoluta de secretos
desconocidos. El historial conserva identificadores técnicos, metadatos personales
y valores originales; no se ha reescrito.

El alcance se limita a dos gestoras y un volumen documental reducido. Data Quality es
independiente de Step Functions y verifica texto, no realiza una validación financiera
exhaustiva. Las fechas documentales y los costes condicionados requieren interpretación.

La web usa HTTP público únicamente para una demostración temporal. El refuerzo
preventivo está publicado en Git, sin reconstrucción de las imágenes desplegadas.
No se ha realizado una nueva ejecución completa con las cuatro etapas y documentos
nuevos después de integrar Athena.

## Referencias y autoría

Proyecto académico del XIV Máster MIA-X del Instituto BME.

- [Repositorio base](https://github.com/Ardark27/pipeline-fondos).
- [Material docente](https://github.com/Ardark27/miax-cloud).
- [Repositorio del equipo](https://github.com/rodovilllapa210/pipeline-fondos-miax).
