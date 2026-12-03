"""Dashboard público de fondos de inversión a partir de los KID extraídos por el pipeline.

Ejecución local (desde la raíz del repo):
    streamlit run dashboard/app.py                      # modo demo con datos sintéticos
    DASHBOARD_MODO=json DASHBOARD_RUTA=ruta/extraction streamlit run dashboard/app.py
    DASHBOARD_MODO=athena streamlit run dashboard/app.py   # requiere credenciales y ATHENA_*

La interfaz solo lee datos a través de data_access.py; no ejecuta el pipeline ni Bedrock,
ni admite SQL del usuario.
"""

from __future__ import annotations

import sys
from dataclasses import asdict
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
import data_access as da  # noqa: E402

st.set_page_config(
    page_title="Fondos KID · MIAX",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="auto",  # plegada en móvil,
)

# Paleta categórica (slots 1-3 validados para todos los pares, en orden fijo; ver README).
COLORES_FUENTE = ["#257de0", "#f47230", "#00b894"]
COLOR_GRIS = "#8c8c8c"
MAX_COMPARAR = 6

AVISO_CORTO = (
    "Proyecto académico del Máster MIAX (Instituto BME). Información extraída automáticamente de "
    "documentos KID mediante un modelo de lenguaje: puede contener errores. No constituye "
    "asesoramiento ni recomendación de inversión. Consulte siempre el KID oficial de la gestora."
)

ICONOS_ESTADO = {
    "verificada": "✅ Evidencia verificada",
    "no_verificada": "⚠️ Evidencia no encontrada en el texto",
    "sin_comprobar": "❔ Evidencia sin comprobar",
    "sin_evidencia": "➖ Valor sin evidencia",
    "nulo": "⛔ Dato ausente",
}


# --------------------------------------------------------------------------- datos


def leer_config() -> da.Config:
    try:
        secretos = dict(st.secrets)
    except Exception:  # sin secrets.toml: se usan variables de entorno
        secretos = {}
    return da.Config.desde_entorno(secretos)


@st.cache_data(show_spinner="Cargando datos…")
def cargar_datos(parametros: dict, _ttl_marca: int) -> pd.DataFrame:
    return da.cargar(da.Config(**parametros))


def obtener_datos(config: da.Config) -> pd.DataFrame:
    # La marca de tiempo agrupa las cargas en ventanas de cache_segundos: como mucho una
    # consulta a Athena por ventana, compartida por todos los visitantes.
    import time

    marca = int(time.time() // max(config.cache_segundos, 60))
    return cargar_datos(asdict(config), marca)


def escala_fuentes(fuentes: list[str]) -> alt.Scale:
    """El color sigue a la fuente (orden alfabético del conjunto completo), no al filtro."""
    dominio = sorted(fuentes)
    colores = [COLORES_FUENTE[i] if i < len(COLORES_FUENTE) else COLOR_GRIS for i in range(len(dominio))]
    return alt.Scale(domain=[da.nombre_fuente(f) for f in dominio], range=colores)


# --------------------------------------------------------------------------- barra lateral


def barra_lateral(df: pd.DataFrame, config: da.Config) -> tuple[da.Filtros, bool]:
    st.sidebar.header("Filtros")
    fuentes = sorted(df["fuente"].dropna().unique())
    sel_fuentes = st.sidebar.multiselect(
        "Fuente (gestora del bucket)", fuentes, format_func=da.nombre_fuente,
        placeholder="Todas", help="Carpeta normalizada de origen en el pipeline.",
    )
    base_gestoras = df[df["fuente"].isin(sel_fuentes)] if sel_fuentes else df
    gestoras = sorted(base_gestoras["gestora"].dropna().unique())
    sel_gestoras = st.sidebar.multiselect(
        "Gestora (según el KID)", gestoras, placeholder="Todas",
        help="Nombre del productor tal y como lo ha extraído el modelo.",
    )
    texto = st.sidebar.text_input("Buscar por nombre o ISIN", placeholder="p. ej. renta fija, ES01…")

    st.sidebar.subheader("Riesgo (SRI)")
    sri = st.sidebar.slider("Rango SRI", 1, 7, (1, 7), help="Indicador resumido de riesgo: 1 (bajo) a 7 (alto).")
    sri_nulo = st.sidebar.checkbox("Incluir registros sin SRI", value=True)

    st.sidebar.subheader("Costes")
    gastos = df["gastos_corrientes_pct"].dropna()
    tope = float(max(3.0, round(gastos.max() + 0.25, 1))) if len(gastos) else 3.0
    gastos_max = st.sidebar.slider(
        "Gastos corrientes máximos (% anual)", 0.0, tope, tope, step=0.05, format="%.2f %%",
    )
    gastos_nulo = st.sidebar.checkbox("Incluir registros sin gastos corrientes", value=True)

    st.sidebar.subheader("Horizonte recomendado")
    horizontes = df["periodo_mantenimiento_anios"].dropna()
    h_max = float(max(10.0, horizontes.max())) if len(horizontes) else 10.0
    horizonte = st.sidebar.slider("Años", 0.0, h_max, (0.0, h_max), step=0.5)
    horizonte_nulo = st.sidebar.checkbox("Incluir registros sin horizonte", value=True)

    st.sidebar.divider()
    historico = st.sidebar.toggle(
        "Incluir capturas anteriores",
        value=False,
        help="Por defecto se muestra solo el último KID capturado de cada clase (ISIN).",
    )
    st.sidebar.caption(
        f"Modo de datos: **{config.modo}**"
        + (" (datos sintéticos)" if config.modo == "demo" and not config.ruta else "")
    )

    filtros = da.Filtros(
        fuentes=sel_fuentes, gestoras=sel_gestoras, texto=texto,
        sri=sri, incluir_sri_nulo=sri_nulo,
        gastos_max=None if gastos_max >= tope else gastos_max, incluir_gastos_nulos=gastos_nulo,
        horizonte=None if horizonte == (0.0, h_max) else horizonte, incluir_horizonte_nulo=horizonte_nulo,
    )
    return filtros, historico


# --------------------------------------------------------------------------- pestañas


def pestana_resumen(vista: pd.DataFrame, todas_fuentes: list[str]) -> None:
    r = da.resumen(vista)
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Clases (ISIN)", r["clases"], help="Clases de participación distintas (clave lógica: ISIN).")
    c2.metric("Fondos", r["fondos"], help="Productos distintos por fuente, agrupando sus clases.")
    c3.metric("Fuentes", r["fuentes"], help=f"{r['gestoras']} gestoras extraídas de los KID.")
    c4.metric(
        "Gastos corrientes medios", da.fmt_pct(r["gastos_medios"]),
        help=f"Media simple sobre {r['gastos_n']} clases con dato; los registros sin dato no cuentan como 0. "
             f"Mediana: {da.fmt_pct(r['gastos_mediana'])}.",
    )
    c5.metric("Última captura", da.fmt_fecha(r["ultima_captura"]),
              help="Fecha de ejecución del pipeline, no la fecha del documento.")

    if vista.empty:
        st.info("Ningún registro cumple los filtros seleccionados.")
        return

    izquierda, derecha = st.columns([3, 2], gap="large")
    with izquierda:
        st.subheader("Distribución del riesgo (SRI)")
        datos = da.distribucion_sri(vista)
        datos["Fuente"] = datos["fuente"].map(da.nombre_fuente)
        sin_sri = int(vista["sri"].isna().sum())
        grafico = (
            alt.Chart(datos)
            .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, stroke="white", strokeWidth=1)
            .encode(
                x=alt.X("sri:O", title="SRI (1 = menor riesgo, 7 = mayor riesgo)", axis=alt.Axis(labelAngle=0)),
                y=alt.Y("sum(clases):Q", title="Número de clases", axis=alt.Axis(tickMinStep=1)),
                color=alt.Color("Fuente:N", scale=escala_fuentes(todas_fuentes), legend=alt.Legend(orient="top")),
                tooltip=[alt.Tooltip("Fuente:N"), alt.Tooltip("sri:O", title="SRI"),
                         alt.Tooltip("clases:Q", title="Clases")],
            )
            .properties(height=300)
        )
        st.altair_chart(grafico, width="stretch")
        if sin_sri:
            st.caption(f"{sin_sri} clase(s) sin SRI extraído no aparecen en el gráfico.")

    with derecha:
        st.subheader("Por fuente")
        filas = []
        for fuente, grupo in vista.groupby("fuente"):
            g = grupo["gastos_corrientes_pct"].dropna()
            filas.append({
                "Fuente": da.nombre_fuente(fuente),
                "Clases": grupo["clave_clase"].nunique(),
                "SRI mediano": da.fmt_numero(grupo["sri"].median(), 0) if grupo["sri"].notna().any() else da.NO_DISPONIBLE,
                "Gastos corrientes (media)": da.fmt_pct(g.mean() if len(g) else None),
                "Con dato de gastos": f"{len(g)} de {len(grupo)}",
                "Última captura": da.fmt_fecha(grupo["fecha_captura"].max()),
            })
        st.dataframe(pd.DataFrame(filas), hide_index=True, width="stretch")
        st.caption("Comparación descriptiva entre fuentes; no es un ranking de calidad de las gestoras.")


def pestana_explorador(vista: pd.DataFrame) -> None:
    st.subheader(f"Explorador · {len(vista)} registro(s)")
    columnas = ["fuente", "fecha_captura"] + list(da.CAMPOS) + ["campos_ausentes", "evidencias_no_verificadas"]
    tabla = vista[columnas].copy()
    tabla["fuente"] = tabla["fuente"].map(da.nombre_fuente)
    st.dataframe(
        tabla,
        hide_index=True,
        width="stretch",
        column_config={
            "fuente": st.column_config.TextColumn("Fuente"),
            "fecha_captura": st.column_config.DateColumn("Captura", format="DD/MM/YYYY"),
            "isin": st.column_config.TextColumn("ISIN"),
            "nombre_producto": st.column_config.TextColumn("Fondo", width="large"),
            "nombre_clase": st.column_config.TextColumn("Clase"),
            "gestora": st.column_config.TextColumn("Gestora (KID)"),
            "fecha_documento": st.column_config.DateColumn("Fecha KID", format="DD/MM/YYYY"),
            "sri": st.column_config.NumberColumn("SRI", format="%d", help="1 a 7"),
            "periodo_mantenimiento_anios": st.column_config.NumberColumn("Horizonte (años)", format="localized"),
            "gastos_corrientes_pct": st.column_config.NumberColumn(
                "Gastos corrientes (%)", format="localized", help="% anual. 1,8 significa 1,8 %."),
            "costes_entrada_pct": st.column_config.NumberColumn("Entrada (%)", format="localized"),
            "costes_salida_pct": st.column_config.NumberColumn("Salida (%)", format="localized"),
            "campos_ausentes": st.column_config.NumberColumn("Campos ausentes", format="%d"),
            "evidencias_no_verificadas": st.column_config.NumberColumn("Evid. no verificadas", format="%d"),
        },
    )
    st.caption(
        "Las celdas vacías indican que el dato no se ha extraído: **no equivalen a 0**. "
        "Los porcentajes están en puntos porcentuales. Haga clic en una cabecera para ordenar."
    )
    exportar = vista[["fuente", "fecha_captura", "tipo_documento", "markdown_origen", "modelo"] + list(da.CAMPOS)]
    st.download_button(
        "Descargar selección (CSV)",
        exportar.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
        file_name="fondos_kid_filtrados.csv",
        mime="text/csv",
    )


def grafico_barras(datos: pd.DataFrame, campo: str, titulo: str, escala_x: alt.Scale,
                   escala_color: alt.Scale, orden: list[str], marcas: list | None = None) -> alt.Chart:
    """Barra horizontal por clase en el orden de selección.

    Los nulos no se pintan como 0: su barra tiene longitud nula y se rotulan «No disponible»."""
    tabla = pd.DataFrame({
        "Clase": datos["Clase"],
        "Fuente": datos["Fuente"],
        "valor": pd.to_numeric(datos[campo], errors="coerce").fillna(0.0).astype(float),
        "texto": datos[f"{campo}_txt"],
    })
    base = alt.Chart(tabla).encode(
        y=alt.Y("Clase:N", sort=orden, title=None, axis=alt.Axis(labelLimit=230)),
        x=alt.X("valor:Q", title=titulo, scale=escala_x, axis=alt.Axis(values=marcas) if marcas else alt.Axis()),
        tooltip=[alt.Tooltip("Clase:N"), alt.Tooltip("Fuente:N"), alt.Tooltip("texto:N", title=titulo)],
    )
    barras = base.mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4).encode(
        color=alt.Color("Fuente:N", scale=escala_color, legend=alt.Legend(orient="top", title=None)),
    )
    etiquetas = base.mark_text(align="left", dx=6, fontSize=12).encode(text="texto:N")
    return (barras + etiquetas).properties(height=alto_comparador(orden))


def alto_comparador(orden: list[str]) -> int:
    return max(120, 44 * len(orden))


def pestana_comparador(vista: pd.DataFrame, todas_fuentes: list[str]) -> None:
    st.subheader("Comparador de clases")
    if vista.empty:
        st.info("Ningún registro cumple los filtros seleccionados.")
        return
    opciones = vista.drop_duplicates("etiqueta")["etiqueta"].tolist()
    # Por defecto, dos clases de cada fuente para mostrar la comparación entre gestoras.
    defecto = vista.groupby("fuente", sort=True).head(2)["etiqueta"].drop_duplicates().tolist()[:4]
    seleccion = st.multiselect(
        f"Seleccione entre 2 y {MAX_COMPARAR} clases", opciones, default=defecto, max_selections=MAX_COMPARAR,
    )
    if len(seleccion) < 2:
        st.info("Seleccione al menos dos clases para compararlas.")
        return

    elegidos = vista.drop_duplicates("etiqueta").set_index("etiqueta").loc[seleccion].reset_index()
    st.caption(
        "Las clases aparecen en el orden en que se han seleccionado. Este comparador es descriptivo: "
        "riesgo, costes y horizonte no bastan por sí solos para valorar un fondo."
    )

    tabla = {}
    for _, fila in elegidos.iterrows():
        columna = {da.NOMBRES_CAMPOS[c]: da.fmt_campo(c, fila[c]) for c in da.CAMPOS}
        columna["Fuente"] = da.nombre_fuente(fila["fuente"])
        columna["Fecha de captura"] = da.fmt_fecha(fila["fecha_captura"])
        columna["Evidencias no verificadas"] = str(fila["evidencias_no_verificadas"])
        tabla[fila["etiqueta"]] = columna
    st.dataframe(pd.DataFrame(tabla), width="stretch")

    datos = pd.DataFrame({
        "Clase": elegidos["etiqueta"],
        "Fuente": elegidos["fuente"].map(da.nombre_fuente),
        "sri": elegidos["sri"],
        "gastos_corrientes_pct": elegidos["gastos_corrientes_pct"],
        "periodo_mantenimiento_anios": elegidos["periodo_mantenimiento_anios"],
    })
    datos["sri_txt"] = elegidos["sri"].map(da.fmt_sri)
    datos["gastos_corrientes_pct_txt"] = elegidos["gastos_corrientes_pct"].map(da.fmt_pct)
    datos["periodo_mantenimiento_anios_txt"] = elegidos["periodo_mantenimiento_anios"].map(da.fmt_anios)
    color = escala_fuentes(todas_fuentes)

    g1, g2 = st.columns(2, gap="large")
    with g1:
        st.markdown("**Riesgo (SRI)**")
        st.altair_chart(
            grafico_barras(datos, "sri", "SRI (escala 1-7)", alt.Scale(domain=[0, 7]), color, seleccion,
                           marcas=list(range(1, 8))),
            width="stretch", height=alto_comparador(seleccion) + 90,
        )
    with g2:
        st.markdown("**Gastos corrientes (% anual)**")
        maximo = max(3.0, (datos["gastos_corrientes_pct"].dropna().max() or 0) * 1.25)
        st.altair_chart(
            grafico_barras(datos, "gastos_corrientes_pct", "Gastos corrientes (%)",
                           alt.Scale(domain=[0, maximo]), color, seleccion),
            width="stretch", height=alto_comparador(seleccion) + 90,
        )
    st.markdown("**Período de mantenimiento recomendado (años)**")
    h = datos["periodo_mantenimiento_anios"].dropna()
    st.altair_chart(
        grafico_barras(datos, "periodo_mantenimiento_anios", "Años",
                       alt.Scale(domain=[0, max(8.0, (h.max() if len(h) else 0) * 1.2)]), color, seleccion),
        width="stretch", height=alto_comparador(seleccion) + 90,
    )
    st.caption("Los costes de entrada y salida son puntuales (no anuales) y se muestran solo en la tabla.")


def pestana_ficha(vista: pd.DataFrame, datos: pd.DataFrame) -> None:
    st.subheader("Ficha individual")
    if vista.empty:
        st.info("Ningún registro cumple los filtros seleccionados.")
        return
    registros = vista.reset_index(drop=True)
    etiquetas = [
        f"{e} · captura {da.fmt_fecha(f)}" for e, f in zip(registros["etiqueta"], registros["fecha_captura"])
    ]
    indice = st.selectbox("Clase", range(len(registros)), format_func=lambda i: etiquetas[i])
    fila = registros.iloc[indice]

    st.markdown(f"### {da.fmt_texto(fila['nombre_producto'])}")
    st.caption(
        f"{da.fmt_texto(fila['nombre_clase']) if not da.es_nulo(fila['nombre_clase']) else 'Sin clase indicada'}"
        f" · ISIN {da.fmt_texto(fila['isin'])} · {da.fmt_texto(fila['gestora'])}"
    )
    def corto(texto: str) -> str:
        return "N/D" if texto == da.NO_DISPONIBLE else texto

    m = st.columns(5)
    m[0].metric("SRI", corto(da.fmt_sri(fila["sri"])))
    m[1].metric("Horizonte", corto(da.fmt_anios(fila["periodo_mantenimiento_anios"])))
    m[2].metric("Gastos corrientes", corto(da.fmt_pct(fila["gastos_corrientes_pct"])))
    m[3].metric("Costes de entrada", corto(da.fmt_pct(fila["costes_entrada_pct"])))
    m[4].metric("Costes de salida", corto(da.fmt_pct(fila["costes_salida_pct"])))
    st.caption("N/D: dato no disponible en la extracción (no equivale a 0).")

    st.markdown("#### Datos y evidencias")
    filas = [{
        "Campo": da.NOMBRES_CAMPOS[c],
        "Valor": da.fmt_campo(c, fila[c]),
        "Evidencia textual (fragmento del KID)": da.fmt_texto(fila[f"{c}_evidencia"]),
        "Estado": ICONOS_ESTADO[fila[f"estado_{c}"]],
    } for c in da.CAMPOS]
    st.dataframe(pd.DataFrame(filas), hide_index=True, width="stretch",
                 column_config={"Evidencia textual (fragmento del KID)": st.column_config.TextColumn(width="large")})
    st.caption(
        "«Verificada» significa que el fragmento aparece literalmente en el Markdown del documento; "
        "no garantiza que el valor se haya interpretado correctamente."
    )

    st.markdown("#### Procedencia")
    p1, p2 = st.columns(2)
    p1.markdown(
        f"- **Fuente:** {da.nombre_fuente(fila['fuente'])}\n"
        f"- **Fecha de captura:** {da.fmt_fecha(fila['fecha_captura'])}\n"
        f"- **Fecha del documento:** {da.fmt_fecha(fila['fecha_documento'])}\n"
        f"- **Tipo de documento:** {da.fmt_texto(fila['tipo_documento'])}"
    )
    p2.markdown(
        f"- **Markdown de origen:** `{da.fmt_texto(fila['markdown_origen'])}`\n"
        f"- **Modelo de extracción:** `{da.fmt_texto(fila['modelo'])}`\n"
        f"- **Clave lógica:** `{fila['clave_clase']}`"
        + ("" if fila["isin_valido"] else " (sin ISIN válido: se usa fuente + fichero)")
    )

    historico = datos[datos["clave_clase"] == fila["clave_clase"]].sort_values("fecha_captura", ascending=False)
    if len(historico) > 1:
        st.markdown("#### Histórico de capturas")
        st.dataframe(pd.DataFrame({
            "Captura": historico["fecha_captura"].map(da.fmt_fecha),
            "Fecha del documento": historico["fecha_documento"].map(da.fmt_fecha),
            "SRI": historico["sri"].map(da.fmt_sri),
            "Gastos corrientes": historico["gastos_corrientes_pct"].map(da.fmt_pct),
            "Horizonte": historico["periodo_mantenimiento_anios"].map(da.fmt_anios),
        }), hide_index=True, width="stretch")


def pestana_calidad(vista: pd.DataFrame, datos: pd.DataFrame) -> None:
    st.subheader("Calidad de la extracción")
    calidad = da.calidad_por_campo(vista)
    total = len(vista) * len(da.CAMPOS)
    verificadas = int(calidad["verificada"].sum())
    con_evidencia = int(calidad[["verificada", "no_verificada", "sin_comprobar"]].sum().sum())
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Registros", len(vista))
    c2.metric("Campos ausentes", f"{int(calidad['nulo'].sum())} de {total}")
    c3.metric("Evidencias no verificadas", int(calidad["no_verificada"].sum()))
    c4.metric("Tasa de verificación",
              da.fmt_pct(100 * verificadas / con_evidencia if con_evidencia else None, 1),
              help="Evidencias encontradas literalmente en el texto / evidencias aportadas.")

    tabla = calidad.rename(columns={"nombre": "Campo", **da.NOMBRES_ESTADOS}).drop(columns="campo")
    tabla["% verificado"] = (100 * calidad["verificada"] / len(vista)).round(1) if len(vista) else 0
    st.dataframe(
        tabla, hide_index=True, width="stretch",
        column_config={"% verificado": st.column_config.ProgressColumn(
            "% verificado", min_value=0, max_value=100, format="%.0f %%")},
    )
    st.caption("«Clase» ausente puede ser legítimo en fondos con una sola clase.")

    st.markdown("#### Incidencias por registro")
    incidencias = da.incidencias(vista)
    if incidencias.empty:
        st.success("No hay campos ausentes ni evidencias sin verificar en la selección.")
    else:
        incidencias["fuente"] = incidencias["fuente"].map(da.nombre_fuente)
        incidencias["fecha_captura"] = incidencias["fecha_captura"].map(da.fmt_fecha)
        st.dataframe(incidencias.rename(columns={
            "etiqueta": "Clase", "fuente": "Fuente", "fecha_captura": "Captura", "campo": "Campo", "estado": "Estado",
        }), hide_index=True, width="stretch")

    st.markdown("#### Capturas y modelos")
    capturas = (datos.groupby(["fuente", "fecha_captura", "modelo"], dropna=False)
                .size().reset_index(name="Registros").sort_values("fecha_captura", ascending=False))
    capturas["fuente"] = capturas["fuente"].map(da.nombre_fuente)
    capturas["fecha_captura"] = capturas["fecha_captura"].map(da.fmt_fecha)
    capturas["modelo"] = capturas["modelo"].map(da.fmt_texto)
    st.dataframe(capturas.rename(columns={"fuente": "Fuente", "fecha_captura": "Captura", "modelo": "Modelo"}),
                 hide_index=True, width="stretch")

    st.markdown("#### Metodología y límites")
    st.markdown(
        """
- **Origen:** los KID (Documento de Datos Fundamentales) publicados por las gestoras se descargan,
  se convierten a Markdown (PyMuPDF y OCR) y un modelo de lenguaje en Amazon Bedrock extrae diez campos
  con un esquema validado (Pydantic). Cada campo lleva el fragmento literal del que procede.
- **Verificación:** se comprueba que ese fragmento aparece en el texto del documento. Es una
  comprobación textual: **no garantiza la corrección semántica** del valor extraído.
- **Nulos:** un dato ausente significa que no se ha podido extraer; un coste ausente **no equivale a 0**.
  Las medias se calculan solo con los registros que tienen dato.
- **Porcentajes:** se expresan en puntos porcentuales (1,80 % = 1,80; no 0,018).
- **Fechas:** la *fecha de captura* es la ejecución del pipeline; la *fecha del documento* es la que
  figura en el KID. Por defecto se muestra el último KID capturado por clase.
- **Finalidad:** académica e informativa. No es asesoramiento ni recomendación de inversión, y no se
  ordenan fondos por «mejor» o «peor». Consulte el KID oficial antes de tomar cualquier decisión.
"""
    )


# --------------------------------------------------------------------------- principal


def main() -> None:
    st.title("Fondos de inversión · Datos fundamentales (KID)")
    st.caption(AVISO_CORTO)

    try:
        config = leer_config()
        datos = obtener_datos(config)
    except Exception as error:  # mensaje controlado, sin traza en la web pública
        st.error("No se han podido cargar los datos. Inténtelo de nuevo más tarde.")
        print(f"[dashboard] error al cargar datos: {error!r}")
        st.stop()

    if datos.empty:
        st.warning("No hay datos disponibles todavía.")
        st.stop()

    if config.modo == "demo" and not config.ruta:
        st.info("Modo demostración: todos los fondos, gestoras e ISIN mostrados son **sintéticos**.", icon="🧪")

    filtros, historico = barra_lateral(datos, config)
    base = datos[datos["tipo_documento"] == "datos_fundamentales"] if historico else da.vista_actual(datos)
    vista = da.filtrar(base, filtros)
    todas_fuentes = sorted(datos["fuente"].dropna().unique())

    resumen, explorador, comparador, ficha, calidad = st.tabs(
        ["Resumen", "Explorador", "Comparador", "Ficha", "Calidad y metodología"]
    )
    with resumen:
        pestana_resumen(vista, todas_fuentes)
    with explorador:
        pestana_explorador(vista)
    with comparador:
        pestana_comparador(vista, todas_fuentes)
    with ficha:
        pestana_ficha(vista, datos)
    with calidad:
        pestana_calidad(vista, datos)


main()
