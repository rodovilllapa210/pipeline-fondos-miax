# Etapa 1: descarga de KID (Bestinver y Azvalor)

El handler `app.py` selecciona `bestinver` (por defecto) o `azvalor` mediante una lista
cerrada de módulos. Bestinver conserva su scraper. La interfaz común sigue siendo
`descargar_documentos(bucket, prefijo, fecha, delay)`.

## Contrato

```json
{"bucket": "<bucket>", "prefijo": "azvalor", "fecha": "20261201", "delay": 1.0}
```

Se admiten eventos de EventBridge y sobres de Lambda Destinations. Sin fecha explícita,
la hora programada determina la fecha UTC. `delay` debe ser finito y no negativo;
Azvalor valida fecha de ocho dígitos, calendario, bucket y prefijo antes de operar.
La salida conserva `bucket`, `prefijo`, `fecha`, `carpeta`, `claves`, `fallos` y añade
`manifiesto`. Solo los PDF escritos correctamente aparecen en `claves`:

```text
download/azvalor/AAAAMMDD/<slug>[_<clase>]_datos_fundamentales.pdf
```

`_manifiesto.json` se guarda aparte. Conserva URL original y ficha, ISIN cuando se
conoce, clase, fecha documental inferida del nombre (o null), fecha de descarga UTC,
bytes y SHA-256 de cada PDF escrito. S3 incluye metadatos de origen, gestora, fecha de
descarga, hash e ISIN si existe. No se fabrican ISIN ni se altera `DatosKID`.
El sufijo es compatible con los filtros de Step Functions y del extractor; Markdown y
JSON conservan el nombre y la clase. Los permisos actuales abarcan `download/*`.

## Alcance, errores y adquisición

- Solo se descubren fichas de `fondos-de-inversion` y `sicavs`; se excluye toda la
  sección `fondos-de-pensiones`, incluidos los planes de empleo.
- Un listado vacío o ilegible aborta con `ErrorEtapa`. Fichas sin KID o sin título,
  descargas inválidas, colisiones y errores de escritura se registran en `fallos`.
  El manifiesto solo recoge los PDF escritos; si falla su escritura, se devuelve
  `manifiesto=null` y un fallo. Step Functions detiene el flujo ante cualquier fallo.
- Solo se permite HTTPS en `www.azvalor.com`, puerto 443, sin usuario/contraseña.
  Cada redirección (máximo cinco) revalida origen, direcciones DNS públicas y robots.
  Otros dominios documentales requieren revisión.
- Se consulta `robots.txt` primero; 401, 403, 429, 5xx o estados inesperados abortan.
  Otros 4xx se consideran ausencia de reglas. Se respeta `Disallow` y `Crawl-delay`.
  Hay un tope de 60 peticiones, incluidos saltos, espera entre peticiones y timeouts
  de 30 s para HTML/robots y 60 s para PDF. No se heredan proxies ni autenticación
  `.netrc`. La comprobación DNS previa no fija la IP de conexión: los cambios DNS
  entre comprobación y conexión requieren protección mediante restricciones de red.

## Uso con acceso real

La captura Azvalor del 01/12/2026 se procesó desde PDF y está publicada en la capa
analítica. El [informe de validación](../docs/validacion.md) recoge los resultados
comunicados. Los comandos siguientes permiten reproducir operaciones autorizadas;
no se ejecutan durante este cierre documental.

```powershell
.\.venv\Scripts\python.exe webscrapper/descargar_kids_azvalor.py --bucket <bucket> --fecha 20261201
.\.venv\Scripts\python.exe webscrapper/descargar_kids_azvalor.py --solo-listar --manifiesto-local <ruta-temporal>
```

`--solo-listar` consulta la web, pero no usa S3 ni descarga PDF. Sus claves son previstas
y el manifiesto local tiene hash, tamaño y fecha de descarga nulos; no debe pasarse
como resultado de descarga al pipeline.

## Pruebas y alcance de la validación

```powershell
.\.venv\Scripts\python.exe -m pytest webscrapper/tests -v
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m pip check
git diff --check
```

HTTP, DNS, S3, conversión y modelo están simulados, con bloqueos de conexiones externas.
Los fixtures se analizan como HTML inerte y sus parámetros Morningstar son sintéticos
desde PR #7. El menú guardado contiene **11 fichas en alcance: 5 fondos y 6 SICAV**,
de las cuales 5 son clases de Luxemburgo; las pruebas de fixtures no validan PDF reales.
El escenario reducido original tiene 4 fichas: ahora visita y descarga
solo 2, excluyendo ambas de pensiones. Se prueban clases, colisiones, manifiesto/hash,
errores y el paso simulado a Markdown y extracción.

La aportación original comunicaba 13 KID y cinco documentos de Luxemburgo «Print To
PDF» sin texto. Son resultados previos del compañero, con el alcance anterior, no
reproducidos aquí. El cierre registra posteriormente 11 extracciones reales de Azvalor
desde PDF, sin fallos, y la validación independiente de las capturas publicadas.
Ese resultado no convierte las pruebas simuladas en una certificación exhaustiva
de integridad de cada PDF ni de cobertura de toda la web.
La cabecera `%PDF` no detecta truncamiento, corrupción interna, cifrado, ausencia de
páginas ni legibilidad; SHA-256 identifica bytes, no certifica integridad semántica.
No se añaden dependencias al contenedor. Docker copia ambos scrapers y mantiene Python
3.14; las pruebas locales usan Python 3.13. El refuerzo preventivo de PR #7 está en Git,
sin reconstrucción de las imágenes desplegadas. Sus 85 pruebas de Azvalor pasaron;
no se repiten durante este cierre documental.

## Idempotencia: limitación existente

Repetir gestora y fecha sobrescribe PDF y manifiesto. Si cambia el contenido, Markdown
y JSON existentes pueden quedar desactualizados porque se reutilizan por nombre.
Una repetición con fallos puede dejar PDF antiguos fuera del manifiesto nuevo; procesar
por listado en vez de las `claves` devueltas también puede incluirlos. Las escrituras
no son transaccionales: evitar ejecuciones concurrentes para la misma gestora y fecha.

Prevención compatible: usar una fecha de captura nueva para una captura nueva y consumir
claves explícitas. Para repetir la misma fecha, revisar hashes y regenerar Markdown y
JSON con `--sobrescribir` bajo control humano. El flujo completo fija `sobrescribir=false`
en extracción: la regeneración requiere etapas controladas. No se cambia aquí el almacenamiento.
