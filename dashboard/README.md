# Dashboard Streamlit

Web pública, en español, para explorar y comparar fondos a partir de los KID extraídos por el
pipeline. Solo **lee** datos: no ejecuta el pipeline ni Bedrock y no admite SQL del usuario.
El bucket y el catálogo siguen siendo privados.

```
download/ → markdown/ → extraction/ (JSON) → curated/ (Parquet) → Glue + Athena → dashboard
                                   └──────── modo json (pruebas locales) ────────┘
```

## Páginas

| Pestaña | Contenido |
|---|---|
| Resumen | clases, fondos, fuentes, gastos corrientes medios (solo registros con dato), última captura, distribución SRI y tabla por fuente |
| Explorador | tabla ordenable con los diez campos, campos ausentes, evidencias no verificadas y descarga CSV |
| Comparador | de 2 a 6 clases: tabla y gráficos de SRI, gastos corrientes y horizonte, en el orden elegido (sin rankings) |
| Ficha | datos, evidencia literal y estado de verificación de cada campo, procedencia e histórico de capturas |
| Calidad y metodología | estados por campo, incidencias, capturas y modelos, límites de la extracción y aviso legal |

Filtros en la barra lateral: fuente, gestora extraída, nombre o ISIN, rango SRI, gastos corrientes
máximos y horizonte. Cada filtro numérico permite incluir o excluir los registros sin dato. Por
defecto se muestra el último KID de cada clase; el interruptor «Incluir capturas anteriores»
muestra el histórico.

## Estructura

```
dashboard/
├── app.py                  # interfaz (solo presentación)
├── data_access.py          # modos demo/json/athena, normalización, filtros, métricas y formato
├── requirements.txt
├── CONTRATO_DATOS.md       # esquema tabular acordado con la capa Athena
├── GUION_DEMO.md           # guion para la presentación
├── Dockerfile              # opcional (App Runner/ECS/EC2)
├── despliegue/politica_iam_dashboard.json   # permisos mínimos (propuesta, no aplicada)
├── .streamlit/config.toml  # tema y opciones (sin secretos)
├── .streamlit/secrets.toml.example
├── fixtures/               # datos SINTÉTICOS (ISIN ZZ…, gestoras ficticias)
│   ├── generar_fixtures.py
│   ├── fondos_sinteticos.csv
│   └── extraction/<fuente>/<AAAAMMDD>/*.json
└── tests/                  # unittest: capa de datos, Athena simulado y prueba de humo de la app
```

## Uso en local

```bash
python -m venv venv-dashboard
source venv-dashboard/bin/activate        # Windows: venv-dashboard\Scripts\activate
pip install -r dashboard/requirements.txt
streamlit run dashboard/app.py            # modo demo, abre http://localhost:8501
```

### Modos de datos

Se eligen con variables de entorno o con `dashboard/.streamlit/secrets.toml`
(ver `secrets.toml.example`; ese fichero está en `.gitignore`).

| `DASHBOARD_MODO` | Origen | Variables |
|---|---|---|
| `demo` (por defecto) | CSV/Parquet tabular; sin ruta, el fixture sintético | `DASHBOARD_RUTA` (opcional) |
| `json` | carpeta con JSON de la etapa 3, p. ej. descargados con `aws s3 sync s3://miax14-pipeline-fondos/extraction dashboard/datos_locales/extraction` | `DASHBOARD_RUTA` |
| `athena` | tabla Glue consultada con Athena | `ATHENA_DATABASE`, `ATHENA_TABLA`, `ATHENA_WORKGROUP`, `ATHENA_SALIDA` (opcional), `AWS_REGION`, credenciales estándar de AWS |

```bash
# PowerShell: $env:DASHBOARD_MODO="json"; $env:DASHBOARD_RUTA="dashboard/datos_locales/extraction"
DASHBOARD_MODO=json DASHBOARD_RUTA=dashboard/datos_locales/extraction streamlit run dashboard/app.py
```

`dashboard/datos_locales/` está en `.gitignore`: los datos reales no se suben a GitHub.

### Pruebas

```bash
python -m unittest discover -s dashboard/tests -v
```

Cubren: aplanado JSON → fila, tipos y nulos, porcentajes sin reescalar, clave lógica sin ISIN,
deduplicación de capturas, filtros con y sin nulos, métricas, formato español, consulta Athena fija
y validada, Athena simulado con `MagicMock` (paginación, error) y una prueba de humo de la
interfaz con `streamlit.testing` (modos demo y json, filtro, error controlado).

Para regenerar los fixtures: `python dashboard/fixtures/generar_fixtures.py`.

## Decisiones

- **Separación UI / datos.** `app.py` solo llama a `data_access`. Los tres modos devuelven el
  mismo DataFrame normalizado, y `data_access` no importa Streamlit, así que se prueba con unittest.
- **Una consulta Athena cacheada.** Se cargan todas las filas (límite 5000) como mucho una vez por
  hora y se filtra en memoria. Coste y latencia mínimos para el volumen previsto (decenas de KID).
- **Modo json.** Permite probar con extracciones reales sin esperar a la capa Parquet/Athena y
  sirve de referencia para el aplanado (`registro_desde_json`).
- **Nulos visibles.** «No disponible» en tablas y fichas; las medias excluyen nulos; un coste nulo
  no se pinta como barra 0 sino con un rótulo. SRI fuera de 1-7 se trata como nulo.
- **Porcentajes en puntos porcentuales.** `1.8` se muestra como «1,80 %»; nunca se multiplica.
- **Fuente ≠ gestora extraída; captura ≠ fecha del documento.** Se muestran por separado.
- **Sin rankings.** El comparador conserva el orden de selección y avisa de que los indicadores no
  bastan para valorar un fondo. Los costes de entrada y salida (puntuales) no se mezclan en el
  gráfico con los gastos corrientes (anuales).
- **Colores.** El color identifica la fuente y es estable aunque se filtre (dominio = todas las
  fuentes). Se usan tres tonos categóricos (azul, naranja, verde agua), con leyenda y rótulos de
  valor, de modo que la identidad no depende solo del color. A partir de una cuarta fuente se usa gris.
- **Errores controlados.** Si falla la carga, la web muestra un mensaje genérico (sin trazas) y el
  detalle va al log del servidor. `showErrorDetails = "none"` en `config.toml`.

## Despliegue (lo realiza integración)

El dashboard no crea infraestructura. Opciones, de más rápida a más integrada:

1. **Streamlit Community Cloud** (gratis, URL pública en minutos). App: `dashboard/app.py`.
   - Sin AWS: `DASHBOARD_MODO = "demo"` → URL funcional garantizada para la presentación.
   - Con Athena: secretos como en `secrets.toml.example`, con las claves de un usuario IAM
     `pipeline-fondos-dashboard` con la política `despliegue/politica_iam_dashboard.json`. Son
     claves de larga duración: crearlas con Terraform, guardarlas solo en los secretos de la
     plataforma y rotarlas o borrarlas tras la entrega.
2. **AWS con rol (sin claves)**: imagen `dashboard/Dockerfile` en App Runner, ECS Fargate o una
   EC2 pequeña, con un rol de instancia que tenga la misma política. Tiene coste mientras está
   encendida, así que el equipo debe revisarlo antes de crearla. Comprobad que el servicio
   elegido está disponible en `eu-west-3`.

### Permisos mínimos (`despliegue/politica_iam_dashboard.json`)

- Athena: iniciar, consultar estado y resultados, y parar consultas **solo** en el workgroup
  `pipeline-fondos-dashboard`.
- Glue: lectura de la base `pipeline_fondos` y sus tablas.
- S3: lectura de `curated/*` y lectura/escritura **solo** en `athena-results/dashboard/*`.
- Ningún permiso sobre `download/`, `markdown/`, `extraction/`, Lambda, Step Functions ni Bedrock.

Se recomienda un workgroup propio con la ubicación de resultados fijada (*enforce*), un límite de
datos escaneados por consulta (p. ej. 100 MB) y una regla de ciclo de vida que borre
`athena-results/` a los pocos días. Sustituir `<CUENTA>` y ajustar los nombres a lo que defina
Terraform.

## Limitaciones

- La verificación de evidencias es textual: no garantiza la corrección semántica.
- Los fixtures son sintéticos. Con datos reales hay que revisar nombres de fuentes y volúmenes, y
  confirmar el contrato con la capa Athena.
- Los formatos numéricos de la tabla del explorador siguen la configuración regional del navegador.
  Las fichas, el comparador y las métricas usan siempre el formato español.
- Las fichas comerciales (`_ficha_fondo`) no tienen el esquema DatosKID: se excluyen de la vista
  principal.
