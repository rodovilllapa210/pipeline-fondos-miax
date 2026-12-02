# Validación y resultados

## Alcance del cierre

Las cifras de esta página corresponden a las ejecuciones y comprobaciones reales
comunicadas para el cierre del 02/12/2026. La actualización documental no las repite
ni realiza consultas nuevas a AWS.

## Capturas analíticas publicadas

| Fuente | Fecha de captura | KID publicados |
|---|---|---:|
| Bestinver | 20261130 | 22 |
| Azvalor | 20261201 | 11 |
| **Total** | **Dos particiones** | **33** |

Los 55 KID procesados históricamente son 22 de Bestinver/20261127, 22 de
Bestinver/20261130 y 11 de Azvalor/20261201. La captura Bestinver del 27/11
pertenece al histórico procesado y no se suma a los 33 registros analíticos publicados.

## Validación independiente de los 33 registros

utils/validar_extracciones.py comprueba de forma determinista los JSON y Markdown,
independientemente del modelo: estructura, tipos, rangos, formato y checksum de ISIN,
duplicados, nulos, coincidencia de evidencias y advertencias de costes condicionados.
Normaliza Unicode, HTML y espacios para buscar evidencias.

| Indicador | Resultado |
|---|---:|
| Registros evaluados | 33 |
| Campos evaluados, diez por registro | 330 |
| Campos informados | 310 |
| Campos nulos | 20 |
| Cobertura | 93,94 % |
| Informados con coincidencia textual independiente | 310/310 |
| Documentos con advertencias de costes condicionados | 5 |
| Campos de costes condicionados advertidos | 8 |

La coincidencia textual comprueba que la evidencia figura en el documento; no
garantiza interpretación correcta, exactitud semántica ni vigencia financiera.
Los costes condicionados dependen del plazo, importe o supuesto descrito en su
evidencia y de la fecha del documento. No deben presentarse como comisiones vigentes
incondicionales.

Las recuperaciones del validador independiente no sustituyen las verificaciones
originales del extractor que se conservan en JSON y Parquet. Data Quality se ejecuta
fuera de Step Functions. Para una revisión local con archivos autorizados:

```powershell
python utils/validar_extracciones.py --json-dir RUTA_JSON --markdown-dir RUTA_MD --salida informe.json
```

## Validaciones en AWS

| Fecha y escenario | Duración | Resultado comunicado |
|---|---:|---|
| 30/11/2026 · Bestinver, ejecución completa desde descarga | 503,096 s | 22 extracciones nuevas, sin fallos |
| 01/12/2026 · Azvalor, procesamiento desde PDF | 258,944 s | 11 extracciones nuevas, sin fallos |
| Consulta Athena de recuento | 1.021 ms | 33 registros, dos particiones |
| 02/12/2026 · Step Functions, modo desde_markdown | 18,33 s | SUCCEEDED; 22 JSON reutilizados, cero extracciones nuevas, Parquet reutilizado, partición Glue existente y cero fallos |

La duración de Athena corresponde a una consulta de recuento, no a la carga histórica.
La validación final desde_markdown acredita el recorrido de reutilización de extracción
y publicación con resultados existentes. No vuelve a ejecutar scraping ni OCR y no
constituye una nueva ejecución completa con las cuatro etapas y documentos nuevos
después de integrar Athena.

Fund Intelligence se validó públicamente con datos reales y filtros funcionales.
También se comprobó el reinicio de EC2 y el arranque automático de Streamlit mediante
systemd. La dirección pública se facilita fuera del repositorio.

## Antecedentes de validación

Antes de integrar Athena se registraron siete escenarios funcionales AWS: rechazo
de modo inválido y entrada incompleta, reutilización de Markdown y PDF, reutilización
de 22 KID, Markdown ausente y ejecución completa desde cero; resultado 7/7.
La reutilización desde PDF de 22 documentos tardó 3,572 s sin nuevas inferencias.
Estos recorridos tienen trabajos distintos; sus tiempos no constituyen un benchmark
comparable.

La comparación histórica de las dos capturas Bestinver usó 22 pares de Markdown
con SHA-256 idénticos: coincidieron 219/220 valores exactamente y 220/220 al ignorar
capitalización; los 110 campos numéricos coincidieron. Las evidencias coincidieron
exactamente en 202/206 casos, aunque todas superaron la comprobación textual.
Estos resultados pertenecen a esas dos capturas y no se extrapolan a toda la muestra.

Se conservan los resultados previos de seis pruebas unitarias del extractor.
En el refuerzo de PR #7 se ejecutaron solo las 85 pruebas de Azvalor afectadas,
todas satisfactorias, además de git diff --check y revisión de secretos de los cambios.
No se repiten suites ni validaciones AWS durante este cierre documental.

## Seguridad

La auditoría estática realizada antes del refuerzo final revisó 31 commits, cinco
etiquetas, 96 rutas históricas y 165 versiones únicas de archivos, incluidas versiones
eliminadas y metadatos Git. Se utilizó Git y Python al no estar disponible Gitleaks.
No se detectaron credenciales privadas; una revisión estática no garantiza la ausencia
absoluta de secretos desconocidos ni certifica la configuración real de la cuenta.

PR #7 reforzó .gitignore y .dockerignore para claves, credenciales, variantes .env,
secrets.toml, estados, planes, variables reales Terraform y temporales; mantuvo plantillas
y archivos .terraform.lock.hcl. Sustituyó tres parámetros securitytoken de Morningstar
por valores sintéticos en los fixtures actuales, conservando los enlaces.
Se comprobó estáticamente que las fuentes de los cuatro Dockerfiles seguían disponibles.

No se reescribió el historial: conserva identificadores técnicos, metadatos personales
y valores originales. El refuerzo preventivo está publicado en Git, sin reconstrucción
de las imágenes desplegadas. HTTP público se limita a la demostración temporal.

## Limitaciones

- Solo dos gestoras y un volumen documental limitado: 33 registros publicados.
- Las fechas de vigencia y los costes condicionados requieren interpretación documental.
- La verificación textual no es una validación financiera exhaustiva ni un ground truth humano.
- La completitud analítica depende de los PDF almacenados; no demuestra por sí sola la cobertura de toda la web.
- La reutilización por nombre no detecta automáticamente documentos cambiados dentro de la misma fecha.
- HTTP temporal y despliegue Streamlit independiente del CI/CD del pipeline.
- No se ha realizado una nueva ejecución completa con las cuatro etapas y documentos nuevos tras integrar Athena.
