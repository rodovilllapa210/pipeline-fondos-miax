"""Fund Intelligence: interfaz académica de consulta; sin documentos ni inferencias."""

import os

import pandas as pd
import streamlit as st

if __package__:
    from . import consultas as q
    from .datos_demo import cargar_demo
else:
    import consultas as q
    from datos_demo import cargar_demo

ETIQUETAS = {
    'fuente': 'Fuente', 'fecha_captura': 'Captura', 'isin': 'ISIN', 'nombre_producto': 'Producto',
    'nombre_clase': 'Clase', 'gestora': 'Gestora', 'fecha_documento': 'Fecha KID', 'sri': 'SRI',
    'periodo_mantenimiento_anios': 'Periodo recomendado (años)', 'gastos_corrientes_pct': 'Gastos corrientes (%)',
    'costes_entrada_pct': 'Entrada (%)', 'costes_salida_pct': 'Salida (%)', 'modelo': 'Modelo de extracción',
}


@st.cache_data(ttl=900, max_entries=2, show_spinner=False)
def obtener_datos(demo, config):
    return cargar_demo() if demo else q.cargar_datos(config)


def tabla_financiera(df):
    return df.reindex(columns=q.CSV_COLUMNAS).rename(columns=ETIQUETAS)


def formato(valor, decimales=1, sufijo=''):
    return '—' if pd.isna(valor) else f'{valor:,.{decimales}f}{sufijo}'


def main():
    st.set_page_config(page_title='Fund Intelligence · MIA-X', page_icon='📊', layout='wide')
    st.set_option('client.showErrorDetails', 'none')
    st.set_option('client.toolbarMode', 'minimal')
    st.set_option('client.disableDataExport', True)  # Solo se ofrece el CSV financiero saneado.
    st.markdown('''<style>
      .block-container {max-width: 1440px; padding-top: 2rem;}
      [data-testid="stMetric"] {border:1px solid #dce5ed; border-radius:12px; padding:1rem;}
      [data-testid="stSidebar"] {background:#f1f5f9;}
      h1 {letter-spacing:-.04em; color:#102b46;}
    </style>''', unsafe_allow_html=True)
    st.title('Fund Intelligence')
    st.caption('MIA-X XIV — Pipeline de información financiera')
    st.info('Proyecto académico. Consulte la documentación oficial vigente antes de tomar decisiones. '
            'Los valores corresponden a capturas documentales y no constituyen recomendaciones de inversión.')
    demo = os.getenv('FUND_DEMO', '0') == '1'
    if demo:
        st.warning('DEMOSTRACIÓN · Datos sintéticos. No representan productos ni resultados reales.')
    try:
        with st.spinner('Cargando capturas…'):
            datos = obtener_datos(demo, q.Configuracion.entorno())
    except q.ErrorConsulta as error:
        st.error(str(error))
        return
    except Exception:
        # Ningún mensaje bruto de SDK/configuración se envía al navegador.
        st.error('No se pudieron cargar los datos. Contacte con el responsable del dashboard.')
        return
    if datos.empty:
        st.info('No hay capturas publicadas disponibles.')
        return

    st.sidebar.title('Explorar capturas')
    st.sidebar.caption('Actualización cada 15 minutos. Los filtros actúan sobre las capturas cargadas.')
    elecciones = {}
    with st.sidebar.expander('Fecha por fuente', expanded=False):
        for fuente, filas in datos.groupby('fuente', sort=True):
            fechas = sorted(filas.fecha_captura.dropna().unique(), reverse=True)
            elecciones[fuente] = st.selectbox(str(fuente), fechas, key=f'captura_{fuente}')
    captura = q.seleccionar_capturas(datos, elecciones)
    fuentes = st.sidebar.multiselect('Fuente', sorted(captura.fuente.dropna().unique()))
    gestoras = st.sidebar.multiselect('Gestora', sorted(captura.gestora.dropna().unique()))
    isin = st.sidebar.text_input('ISIN contiene')
    nombre = st.sidebar.text_input('Producto contiene')
    sris = st.sidebar.multiselect('Nivel SRI', sorted(int(x) for x in captura.sri.dropna().unique()))
    gastos_max, periodo_min = None, None
    if st.sidebar.checkbox('Limitar gastos corrientes'):
        maximo = captura.gastos_corrientes_pct.max()
        gastos_max = st.sidebar.number_input('Gastos máximos (%)', min_value=0.0,
                                             value=max(0.0, float(maximo)) if pd.notna(maximo) else 0.0, step=0.1)
    if st.sidebar.checkbox('Filtrar periodo recomendado'):
        minimo = captura.periodo_mantenimiento_anios.min()
        periodo_min = st.sidebar.number_input('Periodo mínimo (años)', min_value=0.0,
                                              value=max(0.0, float(minimo)) if pd.notna(minimo) else 0.0, step=0.5)
    st.sidebar.caption('Los filtros numéricos activos excluyen valores nulos. Sin filtro se conservan.')
    df = q.filtrar(captura, fuentes=fuentes, gestoras=gestoras, isin=isin, nombre=nombre,
                   sris=sris, gastos_max=gastos_max, periodo_min=periodo_min)
    fechas_usadas = captura[['fuente', 'fecha_captura']].drop_duplicates()
    st.caption('Capturas seleccionadas: ' + ' · '.join(f'{r.fuente}: {r.fecha_captura}' for r in fechas_usadas.itertuples()))
    kpi = q.indicadores(df)
    for columna, titulo, valor in zip(st.columns(4), ['KID', 'Fuentes', 'SRI medio', 'Campos informados'],
                                    [str(kpi['kids']), str(kpi['fuentes']), formato(kpi['sri_medio']), formato(kpi['cobertura'], sufijo=' %')]):
        columna.metric(titulo, valor)
    st.caption('Indicadores del universo filtrado. La cobertura cuenta los diez campos, incluido un coste igual a cero.')
    resumen, explorador, comparador, calidad = st.tabs(['Resumen', 'Explorador', 'Comparador', 'Trazabilidad y calidad'])
    if df.empty:
        st.info('No hay productos con estos filtros. Amplíe la selección de la barra lateral.')
        return

    with resumen:
        a, b = st.columns(2)
        with a:
            st.subheader('KID por fuente')
            st.bar_chart(df.groupby('fuente').size().rename('KID'), color='#137d8d')
        with b:
            st.subheader('Distribución del riesgo')
            st.bar_chart(df.sri.dropna().value_counts().sort_index().rename('KID'), color='#3269a8')
        st.subheader('Gastos corrientes declarados por fuente')
        medias = df.groupby('fuente').gastos_corrientes_pct.mean().dropna()
        if not medias.empty:
            st.bar_chart(medias.rename('Media documental (%)'), color='#137d8d')
        st.caption('Media de valores informados, sin imputar nulos. Incluye declaraciones condicionadas; '
                   'no mide comisiones vigentes ni sirve para ordenar productos como mejores.')

    with explorador:
        st.subheader('Explorador de fondos')
        st.dataframe(tabla_financiera(df), hide_index=True, width='stretch')
        st.download_button('Descargar datos financieros CSV', q.exportar_csv(df),
                           file_name='fund-intelligence.csv', mime='text/csv')
        st.caption('Exportación financiera del universo filtrado: fuente, captura y los diez campos del KID.')

    with comparador:
        st.subheader('Comparación documental')
        ambiguos = df['isin'].isna() | df.duplicated(['fuente', 'isin'], keep=False)
        productos = df.loc[~ambiguos].copy()
        if ambiguos.any():
            st.warning(f'{int(ambiguos.sum())} registros sin identidad única fuente/ISIN quedan fuera del comparador; siguen en el explorador.')
        opciones = list(zip(productos.fuente, productos['isin']))
        etiquetas = {(r.fuente, r.isin): f'{r.nombre_producto} · Clase {r.nombre_clase if pd.notna(r.nombre_clase) else "sin informar"} · {r.fuente} · {r.isin}'
                     for r in productos.itertuples()}
        elegidos = st.multiselect('Seleccione entre dos y cuatro productos', opciones,
                                  default=opciones[:2], max_selections=4, format_func=etiquetas.get)
        if len(elegidos) < 2:
            st.info('Seleccione al menos dos productos con identidad única.')
        else:
            seleccion = productos.loc[[(f, i) in elegidos for f, i in zip(productos.fuente, productos['isin'])]].copy()
            st.dataframe(tabla_financiera(seleccion), hide_index=True, width='stretch')
            seleccion['Producto'] = seleccion.apply(lambda r: f'{r.nombre_producto} · {r.fuente} · {r["isin"]}', axis=1)
            graficos = st.columns(2)
            for indice, campo in enumerate(('sri', 'gastos_corrientes_pct', 'costes_entrada_pct', 'costes_salida_pct', 'periodo_mantenimiento_anios')):
                columna = graficos[indice % 2]
                with columna:
                    st.caption(ETIQUETAS[campo])
                    valores = seleccion.set_index('Producto')[campo].dropna()
                    if valores.empty:
                        st.write('Sin datos informados')
                    else:
                        st.bar_chart(valores, color='#3269a8')
            st.caption('Escalas independientes y valores nulos sin imputar. Compare también el riesgo, el horizonte y las condiciones documentales.')

    with calidad:
        st.subheader('Trazabilidad y calidad')
        st.caption('Indicadores originales del extractor. Las verificaciones recuperadas por Data Quality '
                   'no están incorporadas aquí. Una coincidencia textual no garantiza exactitud semántica.')
        informacion = df[['fuente', 'fecha_captura', 'isin', 'fecha_documento', 'modelo',
                          'isin_formato_valido', 'isin_duplicado_captura']].copy()
        informacion['Campos informados'] = df[list(q.CAMPOS)].notna().sum(axis=1)
        informacion['Campos nulos'] = len(q.CAMPOS) - informacion['Campos informados']
        st.table(informacion.rename(columns={**ETIQUETAS, 'isin_formato_valido': 'Formato ISIN válido',
                                              'isin_duplicado_captura': 'ISIN duplicado en captura'}))
        verificaciones = pd.DataFrame({
            'Campo': [ETIQUETAS.get(c, c) for c in q.CAMPOS],
            'Coincidencia textual': [int(df[c].eq(True).sum()) for c in q.VERIFICACIONES],
            'Sin coincidencia': [int(df[c].eq(False).sum()) for c in q.VERIFICACIONES],
            'No disponible': [int(df[c].isna().sum()) for c in q.VERIFICACIONES],
        })
        st.table(verificaciones)
        condicionados = df[list(q.CONDICIONES)].eq(True).any(axis=1)
        if condicionados.any():
            st.warning(f'{int(condicionados.sum())} productos tienen indicios de costes condicionados en la documentación.')
            st.table(df.loc[condicionados, ['fuente', 'isin', 'nombre_producto', *q.CONDICIONES]].rename(columns={
                **ETIQUETAS, **{c: ETIQUETAS[c.removesuffix('_condicionado')] + ' condicionado' for c in q.CONDICIONES}}))


if __name__ == '__main__':
    main()
