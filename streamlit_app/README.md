# Fund Intelligence

Dashboard académico Streamlit para el contrato `pipeline_fondos.fondos_kid`. Lee Athena
con boto3 en `eu-west-3`, catálogo `AwsDataCatalog` y workgroup `pipeline-fondos`.
No modifica el pipeline, no necesita API adicional ni utiliza Bedrock.

La aplicación está desplegada en EC2 y validada con datos reales; el estado y alcance
de las comprobaciones están en [Validación](../docs/validacion.md). La URL de entrega
se facilita separadamente al profesor. El acceso HTTP público es temporal.

## Funcionalidades

- Resumen dinámico de KID, fuentes, SRI medio, cobertura de los diez campos, distribución
  por fuente y riesgo y gastos corrientes medios declarados por fuente.
- Explorador con fuente, gestora, ISIN, producto, SRI, gastos y periodo recomendado.
  Los filtros numéricos son opcionales: al activarlos se excluyen nulos, nunca se imputan ceros.
- Comparador de dos a cuatro identidades `fuente + ISIN`, con clase visible y escalas
  independientes para riesgo, gastos, entrada, salida y periodo. Las identidades ambiguas
  o sin ISIN no se comparan; sus registros permanecen en el explorador.
- Trazabilidad de fuente, fechas, modelo, informados/nulos, formato y duplicados de ISIN,
  verificaciones originales y advertencias de costes condicionados.

La cobertura se calcula sobre los diez campos, contando cero como informado. Los
promedios excluyen null. Los costes son declaraciones documentales: incluso el gráfico
medio puede incluir condiciones y no certifica comisiones vigentes. No hay ranking ni
recomendaciones personalizadas. La coincidencia textual del extractor no acredita
exactitud semántica. Las recuperaciones de Data Quality no se presentan como verificaciones
originales ni se afirma que sus resultados estén incorporados en la tabla.

## Adquisición y límites

La consulta está predefinida; el visitante no introduce SQL. Proyecta solo columnas
públicas y recupera hasta las cinco capturas registradas más recientes por fuente.
La completitud depende del contrato de publicación de la cuarta etapa: este lector no
vuelve a consultar PDF ni JSON originales para comprobarla. Por defecto utiliza la fecha
más reciente de cada fuente, sin mezclar históricos. La barra lateral permite elegir
otra captura de las cinco cargadas, mostrando siempre la fecha utilizada.

Límite de 2000 filas, detectando y rechazando el exceso en lugar de truncar indicadores.
El workgroup existente conserva el límite de 100 MiB por consulta y su ubicación privada
de resultados; el cliente no la sustituye. Se consulta estado cada segundo, con timeout
de 60 s y solicitud de cancelación cuando procede. Cada llamada SDK tiene timeouts de
conexión/lectura de 5/10 s y dos intentos; estos tiempos pueden prolongar el timeout nominal.
La paginación valida columnas y cabecera, conserva null, tipos numéricos, fechas y booleanos.

Caché Streamlit global en memoria de 900 s, con dos entradas como máximo. Los filtros y
la comparación actúan en memoria: no generan consultas nuevas. La demo y los datos Athena
usan claves de caché diferentes. Los errores se presentan sin mensajes brutos del SDK.

Las rutas de origen y evidencias completas no se seleccionan ni llegan al navegador.
El CSV explícito contiene solo `fuente`, `fecha_captura` y los diez campos financieros;
se protegen textos que podrían interpretarse como fórmulas en una hoja de cálculo.
Los controles nativos de exportación de tablas/gráficos están desactivados; solo se
ofrece el botón del CSV financiero saneado. Los datos analíticos siguen disponibles al
proceso en el rol autorizado; esto no es una política de seguridad
por columnas en Athena ni reemplaza los permisos IAM.

## Ejecutar localmente sin AWS

```powershell
.\.venv\Scripts\python.exe -m pip install -r streamlit_app/requirements.txt
$env:FUND_DEMO = '1'
.\.venv\Scripts\python.exe -m streamlit run streamlit_app/app.py --server.address=127.0.0.1 --browser.gatherUsageStats=false
```

La demo usa productos, fuentes e ISIN sintéticos, identificados como tales en la interfaz.
Nunca se usa como sustitución silenciosa si Athena falla. Para usar Athena, tras aprobación,
fijar `FUND_DEMO=0` y usar la cadena estándar de credenciales boto3; en EC2, instance profile.
No guardar claves, tokens ni perfiles en esta carpeta ni en archivos de configuración.

Configuración no secreta del operador: `FUND_REGION`, `FUND_DATABASE`, `FUND_TABLE`,
`FUND_WORKGROUP`. Los valores por defecto corresponden al contrato del proyecto.
La aplicación no codifica los recuentos de las capturas reales.

## Validación

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s streamlit_app/tests -v
.\.venv\Scripts\python.exe -m pip check
git diff --check
terraform -chdir=terraform_streamlit fmt -check
terraform -chdir=terraform_streamlit validate
```

Las pruebas bloquean AWS y las conexiones externas y permiten únicamente loopback para
asyncio/AppTest en Windows. Comprueban consulta/paginación, tipos, errores/cancelación,
capturas, indicadores, filtros, exportación, navegación y reutilización de caché.
La comprobación HTTP local original usó la demo; el acceso público con datos reales y
el arranque automático tras reinicio EC2 se validaron después. Esta actualización de
documentación no repite pruebas ni ejecuta AWS.
No hay Dockerfile: esta carpeta no se incorpora como quinta Lambda al CI/CD.

[Despliegue, variables y retirada de recursos](DESPLIEGUE.md).
Referencias: [caché Streamlit](https://docs.streamlit.io/develop/api-reference/caching-and-state/st.cache_data),
[parámetros públicos de AMI](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/finding-an-ami-parameter-store.html).
