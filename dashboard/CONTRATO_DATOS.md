# Contrato de datos: capa Athena ↔ dashboard

Propuesta de `feature/streamlit-dashboard` para acordar con `feature/athena-data-layer`.
El dashboard lee **una fila por documento extraído** (un JSON de `extraction/`) con estas columnas.
Los nombres coinciden con `DatosKID` (`structured_output/extractor_kid.py`) para que la
transformación JSON → Parquet sea casi directa.

## Columnas

### Procedencia

| Columna | Tipo Athena | Nulo | Origen | Notas |
|---|---|---|---|---|
| `fuente` | `string` (partición) | no | carpeta `<gestora>` de la clave S3 | normalizada: `bestinver`, `azvalor`… |
| `fecha_captura` | `string` (partición) `AAAAMMDD` | no | carpeta `<AAAAMMDD>` | fecha de ejecución, **no** la del documento |
| `tipo_documento` | `string` | no | sufijo del fichero | `datos_fundamentales` o `ficha_fondo` |
| `slug` | `string` | no | nombre del fichero sin sufijo | único dentro de `fuente` + `fecha_captura` |
| `markdown_origen` | `string` | sí | JSON | clave S3 del Markdown |
| `modelo` | `string` | sí | JSON | p. ej. `global.moonshotai.kimi-k3.1` |

### Campos financieros (los diez de DatosKID)

| Columna | Tipo Athena | Unidades / dominio |
|---|---|---|
| `isin` | `string` | 12 caracteres; puede ser nulo en el futuro |
| `nombre_producto` | `string` | |
| `nombre_clase` | `string` | nulo si el fondo no indica clase |
| `gestora` | `string` | gestora **extraída** del KID (≠ `fuente`) |
| `fecha_documento` | `date` | `AAAA-MM-DD` |
| `sri` | `int` | 1 a 7 |
| `periodo_mantenimiento_anios` | `double` | años |
| `gastos_corrientes_pct` | `double` | **puntos porcentuales**: `1.8` = 1,8 % |
| `costes_entrada_pct` | `double` | puntos porcentuales |
| `costes_salida_pct` | `double` | puntos porcentuales |

**Nulo ≠ 0.** Un coste no extraído debe llegar como `NULL`, nunca como `0`. No hay que reescalar
los porcentajes (ni ×100 ni ÷100).

### Evidencias y verificación (por cada uno de los diez campos)

| Columna | Tipo Athena | Notas |
|---|---|---|
| `<campo>_evidencia` | `string` | fragmento literal del documento |
| `<campo>_verificada` | `boolean` | valor de `verificacion_evidencias[<campo>]`; `NULL` si el JSON no trae esa clave (campo sin evidencia) |

Ejemplo: `sri`, `sri_evidencia`, `sri_verificada`.

Alternativa aceptada: una columna `verificacion_evidencias` con el JSON original como `string`; el
dashboard la expande. Se prefieren las columnas booleanas porque se pueden consultar en Athena.

## Clave lógica y duplicados

- **Clase:** `isin` cuando es válido; si falta, `fuente` + `slug`. Así dos clases sin ISIN no se fusionan.
- **Registro:** (`fuente`, `fecha_captura`, `tipo_documento`, `slug`). Re-ejecutar el mismo día
  debe sobrescribir, no duplicar.
- **Histórico:** se conservan todas las capturas. El dashboard calcula el último KID por clase
  (mayor `fecha_captura` y, a igualdad, mayor `fecha_documento`), así que puede leer la tabla
  completa o una vista `fondos_kid_actual` con la misma estructura (`ATHENA_TABLA=fondos_kid_actual`).

## Lo que lanza el dashboard

Una única consulta fija, cacheada `DASHBOARD_CACHE_SEGUNDOS` (1 h por defecto) y compartida
entre visitantes:

```sql
SELECT * FROM "pipeline_fondos"."fondos_kid" LIMIT 5000
```

Los filtros, medias y comparaciones se hacen en memoria (pandas). Con decenas o cientos de filas
esto es más barato y sencillo que una consulta por interacción. El usuario no puede introducir SQL.
Base de datos, tabla y workgroup se configuran por variables y se validan con `^[A-Za-z0-9_]+$`.

Si Athena omite alguna columna, el dashboard la crea vacía y la muestra como «No disponible».
Como Athena devuelve todo como texto, los tipos se convierten en `data_access.normalizar()`.

## Ficheros de referencia

- `dashboard/fixtures/extraction/**.json`: JSON sintéticos con el formato exacto de la etapa 3
  (entrada de prueba para la transformación a Parquet).
- `dashboard/fixtures/fondos_sinteticos.csv`: los mismos registros ya aplanados a este contrato
  (salida esperada de la tabla).
- `dashboard/data_access.py` → `registro_desde_json()`: aplanado de referencia JSON → fila.
