-- Capturas completas; filtrar fuente y fecha reduce las particiones leídas.
SELECT * FROM pipeline_fondos.fondos_kid
WHERE fuente = 'bestinver' AND fecha_captura = '20261127';

-- Costes declarados en la captura; no se afirma vigencia actual ni incondicionalidad.
SELECT fuente, fecha_captura, isin, nombre_producto, nombre_clase, gestora, sri, gastos_corrientes_pct
FROM pipeline_fondos.fondos_kid
WHERE fuente = 'bestinver' AND fecha_captura = '20261127'
  AND gestora = 'Gestora sintética' AND sri BETWEEN 1 AND 7
ORDER BY gastos_corrientes_pct ASC NULLS LAST;

-- Comparación sobre una captura explícita, sin convertir null a cero.
SELECT fuente, gestora, count(*) AS registros,
       avg(CASE WHEN gastos_corrientes_pct_condicionado = false
                THEN gastos_corrientes_pct END) AS media_sin_condicion_detectada_pct,
       count(gastos_corrientes_pct) AS registros_con_gastos
FROM pipeline_fondos.fondos_kid
WHERE fecha_captura = '20261127'
GROUP BY fuente, gestora;

-- Última captura por fuente e ISIN. Si la última captura es ambigua se
-- excluye la clase, sin presentar una captura anterior como actual.
SELECT * FROM (
  SELECT *, max(fecha_captura) OVER (PARTITION BY fuente, isin) AS ultima_captura
  FROM pipeline_fondos.fondos_kid
  WHERE isin IS NOT NULL AND isin_formato_valido
) WHERE fecha_captura = ultima_captura AND NOT isin_duplicado_captura;

-- Histórico de una clase: sustituir el ISIN.
SELECT fuente, fecha_captura, fecha_documento, isin, sri, gastos_corrientes_pct, json_origen
FROM pipeline_fondos.fondos_kid
WHERE isin = 'ES0000000000'
ORDER BY fuente, fecha_captura DESC;

-- Calidad por captura; una verificación ausente no equivale a false.
SELECT fuente, fecha_captura, count(*) AS registros,
       sum(CASE WHEN isin IS NULL THEN 1 ELSE 0 END) AS isin_ausente,
       sum(CASE WHEN isin_duplicado_captura THEN 1 ELSE 0 END) AS isin_ambiguo,
       sum(CASE WHEN sri IS NULL THEN 1 ELSE 0 END) AS sri_ausente,
       sum(CASE WHEN gastos_corrientes_pct IS NULL THEN 1 ELSE 0 END) AS gastos_ausentes,
       sum(CASE WHEN isin_verificada = false THEN 1 ELSE 0 END) AS evidencias_isin_no_verificadas
FROM pipeline_fondos.fondos_kid GROUP BY fuente, fecha_captura;
