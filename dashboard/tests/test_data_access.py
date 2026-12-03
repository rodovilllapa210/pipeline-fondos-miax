"""Pruebas de la capa de datos del dashboard (sin AWS: Athena se simula con MagicMock).

Ejecución desde la raíz del repo:
    python -m unittest discover -s dashboard/tests -v
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import pandas as pd

DASHBOARD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DASHBOARD))
import data_access as da  # noqa: E402

FIXTURE_JSON = DASHBOARD / "fixtures" / "extraction"


def json_sintetico(**cambios):
    """Ejemplo del contrato de datos (ISIN ficticio)."""
    datos = {
        "isin": "ES0000000000", "isin_evidencia": "Fragmento de ejemplo",
        "nombre_producto": "Fondo sintético A", "nombre_producto_evidencia": "Fragmento de ejemplo",
        "nombre_clase": None, "nombre_clase_evidencia": None,
        "gestora": "Gestora de ejemplo", "gestora_evidencia": "Fragmento de ejemplo",
        "fecha_documento": "2026-11-15", "fecha_documento_evidencia": "Fragmento de ejemplo",
        "sri": 4, "sri_evidencia": "Fragmento de ejemplo",
        "periodo_mantenimiento_anios": 5.0, "periodo_mantenimiento_anios_evidencia": "Fragmento de ejemplo",
        "gastos_corrientes_pct": 1.8, "gastos_corrientes_pct_evidencia": "Fragmento de ejemplo",
        "costes_entrada_pct": 0.0, "costes_entrada_pct_evidencia": "Fragmento de ejemplo",
        "costes_salida_pct": None, "costes_salida_pct_evidencia": None,
    }
    datos.update(cambios)
    return {
        "markdown_origen": "markdown/bestinver/20261127/fondo_datos_fundamentales.md",
        "modelo": "global.moonshotai.kimi-k3.1",
        "datos": datos,
        "verificacion_evidencias": {"isin": True, "nombre_producto": True, "sri": False},
    }


class TestRegistroDesdeJson(unittest.TestCase):

    def test_aplana_contrato(self):
        fila = da.registro_desde_json(json_sintetico())
        self.assertEqual(fila["fuente"], "bestinver")
        self.assertEqual(fila["fecha_captura"], "20261127")
        self.assertEqual(fila["slug"], "fondo")
        self.assertEqual(fila["tipo_documento"], "datos_fundamentales")
        self.assertEqual(fila["gastos_corrientes_pct"], 1.8)
        self.assertTrue(fila["isin_verificada"])
        self.assertFalse(fila["sri_verificada"])
        self.assertIsNone(fila["gestora_verificada"])

    def test_json_sin_datos_falla(self):
        with self.assertRaises(ValueError):
            da.registro_desde_json({"modelo": "x"})

    def test_info_ruta_ficha(self):
        info = da.info_ruta("extraction/azvalor/20261201/azvalor_iberia_ficha_fondo.json")
        self.assertEqual(info["fuente"], "azvalor")
        self.assertEqual(info["tipo_documento"], "ficha_fondo")
        self.assertEqual(info["slug"], "azvalor_iberia")
        self.assertEqual(da.info_ruta("ruta/sin/formato.json"), {})


class TestNormalizar(unittest.TestCase):

    def setUp(self):
        self.df = da.normalizar(pd.DataFrame([da.registro_desde_json(json_sintetico())]))
        self.fila = self.df.iloc[0]

    def test_tipos(self):
        self.assertEqual(str(self.df["sri"].dtype), "Int64")
        self.assertEqual(str(self.df["gastos_corrientes_pct"].dtype), "Float64")
        self.assertEqual(self.fila["fecha_documento"], pd.Timestamp("2026-11-15"))
        self.assertEqual(self.fila["fecha_captura"], pd.Timestamp("2026-11-27"))

    def test_porcentaje_no_se_reescala(self):
        self.assertAlmostEqual(self.fila["gastos_corrientes_pct"], 1.8)
        self.assertEqual(da.fmt_pct(self.fila["gastos_corrientes_pct"]), "1,80 %")

    def test_coste_nulo_no_es_cero(self):
        self.assertTrue(pd.isna(self.fila["costes_salida_pct"]))
        self.assertEqual(self.fila["costes_entrada_pct"], 0.0)
        self.assertEqual(da.fmt_pct(self.fila["costes_salida_pct"]), da.NO_DISPONIBLE)
        self.assertEqual(da.fmt_pct(self.fila["costes_entrada_pct"]), "0,00 %")

    def test_estados(self):
        self.assertEqual(self.fila["estado_isin"], "verificada")
        self.assertEqual(self.fila["estado_sri"], "no_verificada")
        self.assertEqual(self.fila["estado_gestora"], "sin_comprobar")
        self.assertEqual(self.fila["estado_nombre_clase"], "nulo")
        self.assertEqual(self.fila["estado_costes_salida_pct"], "nulo")
        self.assertEqual(self.fila["campos_ausentes"], 2)
        self.assertEqual(self.fila["evidencias_no_verificadas"], 1)

    def test_sri_fuera_de_rango_es_nulo(self):
        df = da.normalizar(pd.DataFrame([{"isin": "ES0000000000", "sri": "9"},
                                         {"isin": "ES0000000001", "sri": "3.5"}]))
        self.assertTrue(df["sri"].isna().all())

    def test_columnas_ausentes_y_texto_athena(self):
        # Athena devuelve todo como texto y puede no traer todas las columnas.
        crudo = pd.DataFrame([{
            "fuente": "azvalor", "fecha_captura": "20261201", "isin": "es0000000000",
            "sri": "5", "gastos_corrientes_pct": "1.25", "isin_verificada": "true",
        }])
        fila = da.normalizar(crudo).iloc[0]
        self.assertEqual(fila["isin"], "ES0000000000")
        self.assertEqual(fila["sri"], 5)
        self.assertAlmostEqual(fila["gastos_corrientes_pct"], 1.25)
        self.assertTrue(fila["isin_verificada"])
        self.assertTrue(pd.isna(fila["costes_entrada_pct"]))

    def test_verificacion_como_columna_json(self):
        crudo = pd.DataFrame([{
            "isin": "ES0000000000", "isin_evidencia": "x",
            "verificacion_evidencias": json.dumps({"isin": False}),
        }])
        self.assertEqual(da.normalizar(crudo).iloc[0]["estado_isin"], "no_verificada")

    def test_clave_sin_isin_no_colisiona(self):
        a = da.registro_desde_json(json_sintetico(isin=None), "extraction/bestinver/20261127/a_datos_fundamentales.json")
        b = da.registro_desde_json(json_sintetico(isin=None), "extraction/bestinver/20261127/b_datos_fundamentales.json")
        a["markdown_origen"] = "markdown/bestinver/20261127/a_datos_fundamentales.md"
        b["markdown_origen"] = "markdown/bestinver/20261127/b_datos_fundamentales.md"
        a["slug"], b["slug"] = "a", "b"
        df = da.normalizar(pd.DataFrame([a, b]))
        self.assertEqual(df["clave_clase"].nunique(), 2)
        self.assertFalse(df["isin_valido"].any())


class TestFixtures(unittest.TestCase):

    def setUp(self):
        self.demo = da.cargar(da.Config())
        self.json = da.cargar(da.Config(modo="json", ruta=str(FIXTURE_JSON)))

    def test_demo_y_json_coinciden(self):
        columnas = sorted(self.demo.columns)
        self.assertEqual(columnas, sorted(self.json.columns))
        pd.testing.assert_frame_equal(self.demo[columnas], self.json[columnas], check_dtype=False)

    def test_vista_actual_deduplica(self):
        actual = da.vista_actual(self.demo)
        self.assertEqual(len(self.demo), 15)
        self.assertEqual(len(actual), 13)
        self.assertTrue(actual["clave_clase"].is_unique)
        europa_a = actual[actual["slug"] == "rv_europa_a"].iloc[0]
        self.assertEqual(europa_a["fecha_captura"], pd.Timestamp("2026-11-27"))
        self.assertAlmostEqual(europa_a["gastos_corrientes_pct"], 1.80)

    def test_resumen(self):
        r = da.resumen(da.vista_actual(self.demo))
        self.assertEqual(r["clases"], 13)
        self.assertEqual(r["fondos"], 10)
        self.assertEqual(r["fuentes"], 2)
        self.assertEqual(r["gastos_n"], 13)
        self.assertAlmostEqual(r["gastos_medios"], 1.30, places=6)
        self.assertEqual(r["ultima_captura"], pd.Timestamp("2026-11-28"))

    def test_media_ignora_nulos(self):
        df = da.vista_actual(self.demo).copy()
        df.loc[df.index[0], "gastos_corrientes_pct"] = pd.NA
        r = da.resumen(df)
        self.assertEqual(r["gastos_n"], 12)
        esperado = df["gastos_corrientes_pct"].dropna().astype(float).mean()
        self.assertAlmostEqual(r["gastos_medios"], esperado)

    def test_distribucion_sri_completa(self):
        dist = da.distribucion_sri(da.vista_actual(self.demo))
        self.assertEqual(len(dist), 14)  # 7 niveles x 2 fuentes
        self.assertEqual(dist["clases"].sum(), 12)  # una clase sin SRI

    def test_calidad(self):
        calidad = da.calidad_por_campo(self.demo).set_index("campo")
        self.assertEqual(calidad.loc["isin", "nulo"], 1)
        self.assertEqual(calidad.loc["sri", "no_verificada"], 1)
        self.assertEqual(calidad[list(da.ESTADOS)].sum(axis=1).unique().tolist(), [15])
        self.assertFalse(da.incidencias(self.demo).empty)

    def test_json_ilegible_se_ignora(self):
        with tempfile.TemporaryDirectory() as tmp:
            carpeta = Path(tmp) / "extraction" / "bestinver" / "20261127"
            carpeta.mkdir(parents=True)
            (carpeta / "roto_datos_fundamentales.json").write_text("{no es json", encoding="utf-8")
            (carpeta / "ok_datos_fundamentales.json").write_text(json.dumps(json_sintetico()), encoding="utf-8")
            df = da.cargar_json_dir(Path(tmp) / "extraction")
        self.assertEqual(len(df), 1)


class TestFiltros(unittest.TestCase):

    def setUp(self):
        self.df = da.vista_actual(da.cargar(da.Config()))

    def test_sin_filtros(self):
        self.assertEqual(len(da.filtrar(self.df, da.Filtros())), len(self.df))

    def test_fuente_y_texto(self):
        self.assertEqual(set(da.filtrar(self.df, da.Filtros(fuentes=["demo_sur"]))["fuente"]), {"demo_sur"})
        por_texto = da.filtrar(self.df, da.Filtros(texto="europa"))
        self.assertEqual(len(por_texto), 2)
        isin = self.df["isin"].dropna().iloc[0]
        self.assertEqual(len(da.filtrar(self.df, da.Filtros(texto=isin.lower()))), 1)

    def test_sri_con_y_sin_nulos(self):
        con_nulo = da.filtrar(self.df, da.Filtros(sri=(4, 4)))
        sin_nulo = da.filtrar(self.df, da.Filtros(sri=(4, 4), incluir_sri_nulo=False))
        self.assertEqual(len(con_nulo), len(sin_nulo) + 1)
        self.assertTrue((sin_nulo["sri"] == 4).all())

    def test_gastos_maximos(self):
        filtrado = da.filtrar(self.df, da.Filtros(gastos_max=1.0, incluir_gastos_nulos=False))
        self.assertTrue((filtrado["gastos_corrientes_pct"] <= 1.0).all())
        self.assertEqual(len(filtrado), 4)  # 0,15 · 0,25 · 0,45 · 0,90

    def test_horizonte_excluye_nulos(self):
        filtrado = da.filtrar(self.df, da.Filtros(horizonte=(4.0, 10.0), incluir_horizonte_nulo=False))
        self.assertTrue((filtrado["periodo_mantenimiento_anios"] >= 4).all())
        self.assertFalse(filtrado["periodo_mantenimiento_anios"].isna().any())


class TestFormato(unittest.TestCase):

    def test_formatos(self):
        self.assertEqual(da.fmt_pct(1.8), "1,80 %")
        self.assertEqual(da.fmt_pct(0), "0,00 %")
        self.assertEqual(da.fmt_pct(None), da.NO_DISPONIBLE)
        self.assertEqual(da.fmt_pct(pd.NA), da.NO_DISPONIBLE)
        self.assertEqual(da.fmt_numero(1234.5, 1), "1.234,5")
        self.assertEqual(da.fmt_anios(5.0), "5 años")
        self.assertEqual(da.fmt_anios(1), "1 año")
        self.assertEqual(da.fmt_anios(0.5), "0,5 años")
        self.assertEqual(da.fmt_fecha(pd.Timestamp("2026-11-15")), "15/11/2026")
        self.assertEqual(da.fmt_sri(4), "4 / 7")
        self.assertEqual(da.nombre_fuente("demo_norte"), "Demo Norte")


class TestConfigYAthena(unittest.TestCase):

    def test_config_desde_secretos(self):
        config = da.Config.desde_entorno({"DASHBOARD_MODO": "athena", "ATHENA_TABLA": "fondos_kid_actual"})
        self.assertEqual(config.modo, "athena")
        self.assertEqual(config.athena_tabla, "fondos_kid_actual")
        with self.assertRaises(ValueError):
            da.Config.desde_entorno({"DASHBOARD_MODO": "postgres"})

    def test_consulta_fija_y_validada(self):
        config = da.Config(modo="athena")
        self.assertEqual(da.consulta_athena(config), 'SELECT * FROM "pipeline_fondos"."fondos_kid" LIMIT 5000')
        with self.assertRaises(ValueError):
            da.consulta_athena(da.Config(modo="athena", athena_tabla="fondos; DROP TABLE x"))

    def test_cargar_athena_simulado(self):
        cliente = MagicMock()
        cliente.start_query_execution.return_value = {"QueryExecutionId": "q1"}
        cliente.get_query_execution.return_value = {"QueryExecution": {"Status": {"State": "SUCCEEDED"}}}

        def celdas(*valores):
            return {"Data": [{"VarCharValue": v} if v is not None else {} for v in valores]}

        paginas = [
            {"ResultSet": {
                "ResultSetMetadata": {"ColumnInfo": [{"Name": "isin"}, {"Name": "sri"}, {"Name": "fuente"}]},
                "Rows": [celdas("isin", "sri", "fuente"), celdas("ES0000000000", "4", "bestinver")],
            }},
            {"ResultSet": {"Rows": [celdas("ES0000000001", None, "azvalor")]}},
        ]
        cliente.get_paginator.return_value.paginate.return_value = paginas

        config = da.Config(modo="athena", athena_workgroup="pipeline-fondos",
                           athena_salida="s3://bucket/athena-results/")
        crudo = da.cargar_athena(config, cliente=cliente)
        self.assertEqual(len(crudo), 2)
        argumentos = cliente.start_query_execution.call_args.kwargs
        self.assertEqual(argumentos["WorkGroup"], "pipeline-fondos")
        self.assertEqual(argumentos["ResultConfiguration"]["OutputLocation"], "s3://bucket/athena-results/")

        df = da.normalizar(crudo)
        self.assertEqual(df["sri"].isna().sum(), 1)
        self.assertEqual(df["fuente"].nunique(), 2)

    def test_athena_fallida(self):
        cliente = MagicMock()
        cliente.start_query_execution.return_value = {"QueryExecutionId": "q1"}
        cliente.get_query_execution.return_value = {
            "QueryExecution": {"Status": {"State": "FAILED", "StateChangeReason": "Table not found"}}}
        with self.assertRaises(RuntimeError):
            da.cargar_athena(da.Config(modo="athena"), cliente=cliente)


if __name__ == "__main__":
    unittest.main()
