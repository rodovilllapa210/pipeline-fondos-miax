"""Prueba de humo de la interfaz con streamlit.testing (sin navegador ni AWS)."""

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

DASHBOARD = Path(__file__).resolve().parents[1]
APP = str(DASHBOARD / "app.py")


class TestApp(unittest.TestCase):

    def ejecutar(self, entorno):
        with patch.dict(os.environ, entorno, clear=False):
            app = AppTest.from_file(APP, default_timeout=60)
            app.run()
        return app

    def test_modo_demo(self):
        app = self.ejecutar({"DASHBOARD_MODO": "demo"})
        self.assertFalse(app.exception, app.exception)
        self.assertEqual(len(app.tabs), 5)
        etiquetas = [m.label for m in app.metric]
        self.assertIn("Clases (ISIN)", etiquetas)
        clases = next(m for m in app.metric if m.label == "Clases (ISIN)")
        self.assertEqual(clases.value, "13")

    def test_modo_json(self):
        app = self.ejecutar({"DASHBOARD_MODO": "json",
                             "DASHBOARD_RUTA": str(DASHBOARD / "fixtures" / "extraction")})
        self.assertFalse(app.exception, app.exception)

    def test_filtro_fuente(self):
        app = self.ejecutar({"DASHBOARD_MODO": "demo"})
        app.sidebar.multiselect[0].select("demo_sur").run()
        self.assertFalse(app.exception, app.exception)
        clases = next(m for m in app.metric if m.label == "Clases (ISIN)")
        self.assertEqual(clases.value, "6")

    def test_error_de_datos_controlado(self):
        app = self.ejecutar({"DASHBOARD_MODO": "json", "DASHBOARD_RUTA": "/ruta/que/no/existe"})
        self.assertFalse(app.exception)
        self.assertTrue(app.error)


if __name__ == "__main__":
    sys.exit(unittest.main())
