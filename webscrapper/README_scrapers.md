# Etapa 1: descarga de KID (Bestinver y Azvalor)

Un script por gestora. El handler Lambda (`app.py`) elige el script por `prefijo` (`bestinver` por defecto, `azvalor`); otro valor lanza `ErrorEtapa`.

## Evento
```json
{"bucket": "<bucket>", "prefijo": "azvalor", "fecha": "AAAAMMDD", "delay": 1.0}
```
Con EventBridge Scheduler: `{"time": "<aws.scheduler.scheduled-time>", "prefijo": "azvalor", "bucket": "<bucket>"}`.

## Salida
- `download/azvalor/<AAAAMMDD>/<slug>[_<clase>]_datos_fundamentales.pdf`: 13 KID, una clase por fichero.
- `_manifiesto.json` en la misma carpeta: `clave_s3, sha256, url_origen, fecha_descarga` de cada PDF. Los metadatos del objeto en S3 llevan `url-origen`, `fecha-descarga` y `sha256`.
- Devuelve `{"bucket","prefijo","fecha","carpeta","claves","manifiesto","fallos"}`, el evento de entrada de la etapa Markdown.

## Línea de comandos
```powershell
python webscrapper/descargar_kids_azvalor.py --bucket <bucket> --fecha 20261201
python webscrapper/descargar_kids_azvalor.py --solo-listar   # sin S3 ni descargas; escribe manifiesto_azvalor.json
```

## Comportamiento
- Lee `robots.txt` y espera `--delay` segundos (1 por defecto) entre peticiones.
- Solo guarda lo que empieza por `%PDF`; los fallos se registran en `fallos` y no paran el resto.
- Azvalor Global Value Empleo no publica KID: se salta sin contar como fallo.

## Límite conocido
Cinco KID de Azvalor Luxemburgo son «Print To PDF» y no tienen texto: la conversión a Markdown necesita OCR.

## Pruebas
```powershell
python -m pytest webscrapper/tests -q
```
Sin red ni AWS: usan páginas guardadas en `tests/fixtures/` y un S3 simulado.
