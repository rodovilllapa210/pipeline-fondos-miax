# Guion de demostración del dashboard (≈ 90 s dentro de los 5 min)

Antes de empezar: URL pública abierta en la pestaña **Resumen**, sin filtros y con la ventana
ancha. Plan B: `streamlit run dashboard/app.py` en local, en modo demo.

1. **Contexto (10 s).** «Esta es la última pieza del pipeline: los KID descargados, convertidos y
   extraídos con Bedrock acaban en Parquet, se consultan con Athena y se muestran aquí. La web es
   pública, pero el bucket y el catálogo siguen siendo privados.»
2. **Resumen (15 s).** Clases, fondos y fuentes; distribución SRI por gestora. Remarcar que los
   gastos medios solo usan registros con dato y que la *última captura* es la fecha de
   ejecución, no la del documento.
3. **Filtros y explorador (15 s).** Filtrar por una fuente y SRI 4-7; pasar al Explorador, ordenar
   por gastos corrientes y señalar una celda vacía: «nulo, no cero».
4. **Comparador (20 s).** Dos clases de cada gestora: tabla y barras de SRI, gastos y horizonte.
   «Mantiene el orden de selección: es descriptivo, no un ranking ni una recomendación.»
5. **Ficha (15 s).** Abrir una clase: evidencia literal de cada dato y estado de verificación,
   Markdown de origen y modelo, e histórico si hay varias capturas.
6. **Calidad (15 s).** Tasa de verificación, campos ausentes e incidencias. Cerrar con el límite:
   «verificar el texto no garantiza que el valor sea correcto; por eso enseñamos la evidencia».

## Preguntas probables

- *¿Cuánto cuesta Athena?* Una consulta fija como mucho cada hora, compartida por todos los
  visitantes; los filtros se aplican en memoria. El volumen es de unos pocos KB.
- *¿Qué pasa si falta un dato?* Se muestra «No disponible» y no entra en las medias.
- *¿Puede un usuario lanzar SQL?* No. La consulta es fija y los identificadores se validan.
- *¿Qué permisos tiene la web?* Solo lectura de Glue y `curated/`, y escritura en su prefijo de
  resultados de Athena dentro de un workgroup propio.
- *¿Cómo distinguís clases?* Con el ISIN. Sin ISIN, con fuente + fichero, para no fusionar clases.
