-- Resultado esperado comunicado, pendiente de ejecutar: azvalor/20261201 = 11,
-- bestinver/20261130 = 22. Total esperado: 33. Se consultan solo esas particiones.
SELECT fuente, fecha_captura, count(*) AS registros
FROM pipeline_fondos.fondos_kid
WHERE (fuente = 'bestinver' AND fecha_captura = '20261130')
   OR (fuente = 'azvalor' AND fecha_captura = '20261201')
GROUP BY fuente, fecha_captura
ORDER BY fuente, fecha_captura;
