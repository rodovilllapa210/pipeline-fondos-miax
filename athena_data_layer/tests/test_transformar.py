import json
import sys
import tempfile
import unittest
from pathlib import Path

import pyarrow.parquet as pq

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from transformar import convertir, procesar
from soporte import SinAWS


class TestTransformacion(SinAWS):
    def test_fixtures_del_repositorio(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta, total = procesar(BASE / "fixtures" / "entrada", carpeta, "bestinver", "20261127")
            self.assertEqual(ruta.relative_to(carpeta).as_posix(), "curated/fondos/bestinver/20261127/fondos.parquet")
            filas = pq.ParquetFile(ruta).read().to_pylist()
            self.assertEqual(total, 2)
            self.assertEqual(filas[0]["markdown_origen"], "markdown/bestinver/20261127/fondo_a_datos_fundamentales.md")
            self.assertEqual(filas[0]["isin_evidencia"], "ISIN de ejemplo")
            self.assertTrue(filas[0]["isin_verificada"])
            self.assertIsNone(filas[1]["isin"])

    def test_campos_y_repeticion(self):
        with tempfile.TemporaryDirectory() as carpeta:
            entrada = Path(carpeta) / "entrada"
            entrada.mkdir()
            (entrada / "a.json").write_text(json.dumps({"datos": {"sri": 4, "gastos_corrientes_pct": 1.8, "costes_entrada_pct": 0}, "verificacion_evidencias": {"sri": False}}), encoding="utf-8")
            ruta, total = procesar(entrada, carpeta, "bestinver", "20261127")
            procesar(entrada, carpeta, "bestinver", "20261127")
            filas = pq.ParquetFile(ruta).read().to_pylist()
            self.assertEqual((total, len(filas)), (1, 1))
            self.assertEqual(filas[0]["gastos_corrientes_pct"], 1.8)
            self.assertEqual(filas[0]["costes_entrada_pct"], 0)
            self.assertIsNone(filas[0]["costes_salida_pct"])
            self.assertFalse(filas[0]["sri_verificada"])
            self.assertIsNone(filas[0]["isin_verificada"])

    def test_fallo_no_sustituye_captura(self):
        with tempfile.TemporaryDirectory() as carpeta:
            entrada = Path(carpeta) / "entrada"
            entrada.mkdir()
            archivo = entrada / "a.json"
            archivo.write_text('{"datos": {"sri": 4}}', encoding="utf-8")
            ruta, _ = procesar(entrada, carpeta, "test", "20261127")
            archivo.write_text('{"datos": {"sri": 9}}', encoding="utf-8")
            with self.assertRaises(ValueError):
                procesar(entrada, carpeta, "test", "20261127")
            self.assertEqual(pq.ParquetFile(ruta).read().to_pylist()[0]["sri"], 4)

    def test_tipos_invalidos(self):
        for datos in ({"sri": True}, {"gastos_corrientes_pct": "1.8"}, {"fecha_documento": "27/11/2026"}):
            with self.subTest(datos=datos), self.assertRaises(ValueError):
                convertir({"datos": datos}, "origen")

    def test_reemplazo_explicito_y_duplicados(self):
        with tempfile.TemporaryDirectory() as carpeta:
            entrada = Path(carpeta) / "entrada"
            entrada.mkdir()
            documento = json.dumps({"datos": {"isin": "ES0000000000", "fecha_documento": "2026-11-15"}})
            (entrada / "a.json").write_text(documento, encoding="utf-8")
            ruta, _ = procesar(entrada, carpeta, "bestinver", "20261127")
            (entrada / "b.json").write_text(documento, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "--reemplazar"):
                procesar(entrada, carpeta, "bestinver", "20261127")
            self.assertEqual(len(pq.ParquetFile(ruta).read()), 1)
            procesar(entrada, carpeta, "bestinver", "20261127", reemplazar=True)
            filas = pq.ParquetFile(ruta).read().to_pylist()
            self.assertEqual(len(filas), 2)
            self.assertTrue(all(f["isin_duplicado_captura"] for f in filas))
            self.assertEqual(str(filas[0]["fecha_documento"]), "2026-11-15")
            anterior, _ = procesar(entrada, carpeta, "bestinver", "20261126")
            self.assertNotEqual(anterior, ruta)

    def test_bloqueo_protege_particion(self):
        with tempfile.TemporaryDirectory() as carpeta:
            entrada = Path(carpeta) / "entrada"
            entrada.mkdir()
            (entrada / "a.json").write_text('{"datos": {}}', encoding="utf-8")
            ruta, _ = procesar(entrada, carpeta, "test", "20261127")
            bloqueo = ruta.parent / ".procesando.lock"
            bloqueo.touch()
            with self.assertRaisesRegex(ValueError, "bloqueada"):
                procesar(entrada, carpeta, "test", "20261127")
            self.assertTrue(bloqueo.exists())


if __name__ == "__main__":
    unittest.main()
