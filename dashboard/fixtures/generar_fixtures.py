"""Genera los fixtures SINTÉTICOS del dashboard.

Todos los fondos, gestoras, ISIN y evidencias son ficticios (ISIN con prefijo ZZ, que no
corresponde a ningún país). No proceden de ningún KID real.

Salida:
    dashboard/fixtures/extraction/<fuente>/<AAAAMMDD>/<slug>_datos_fundamentales.json
        con el mismo formato que la etapa 3 (structured_output/extractor_kid.py)
    dashboard/fixtures/fondos_sinteticos.csv
        los mismos registros aplanados al esquema tabular de CONTRATO_DATOS.md

Uso (desde la raíz del repo):
    python dashboard/fixtures/generar_fixtures.py
"""

import json
import shutil
import sys
from pathlib import Path

import pandas as pd

DIRECTORIO = Path(__file__).resolve().parent
sys.path.insert(0, str(DIRECTORIO.parent))
import data_access as da  # noqa: E402

MODELO = "global.moonshotai.kimi-k3.1"
GESTORAS = {
    "demo_norte": "Gestora Sintética Norte, SGIIC (ficticia)",
    "demo_sur": "Gestora Sintética Sur, SGIIC (ficticia)",
}


def isin_ficticio(numero: int) -> str:
    """ISIN con prefijo ZZ y dígito de control Luhn válido."""
    base = f"ZZ{numero:09d}"
    digitos = "".join(str(ord(c) - 55) if c.isalpha() else c for c in base)
    total = 0
    for i, c in enumerate(reversed(digitos)):
        n = int(c) * (2 if i % 2 == 0 else 1)
        total += n // 10 + n % 10
    return base + str((10 - total % 10) % 10)


# (fuente, fecha_captura, slug, nº isin o None, producto, clase, fecha_doc, sri, horizonte,
#  gastos, entrada, salida, campos con evidencia NO verificada)
FONDOS = [
    ("demo_norte", "20261127", "rf_corto_plazo_a", 101, "Fondo Sintético Renta Fija Corto Plazo", "Clase A",
     "2026-10-01", 2, 1.0, 0.45, 0.0, 0.0, []),
    ("demo_norte", "20261127", "rf_corto_plazo_i", 102, "Fondo Sintético Renta Fija Corto Plazo", "Clase I",
     "2026-10-01", 2, 1.0, 0.25, 0.0, 0.0, []),
    ("demo_norte", "20261127", "mixto_flexible", 103, "Fondo Sintético Mixto Flexible", None,
     "2026-09-15", 3, 3.0, 1.15, 0.0, None, []),
    ("demo_norte", "20261127", "rv_europa_a", 104, "Fondo Sintético Renta Variable Europa", "Clase A",
     "2026-11-02", 4, 5.0, 1.80, 0.0, 0.0, []),
    ("demo_norte", "20261127", "rv_europa_b", 105, "Fondo Sintético Renta Variable Europa", "Clase B",
     "2026-11-02", 4, 5.0, 1.30, 0.0, 0.0, ["gastos_corrientes_pct"]),
    ("demo_norte", "20261127", "rv_global", 106, "Fondo Sintético Renta Variable Global", None,
     None, 5, 7.0, 1.95, 2.0, 0.0, []),
    ("demo_norte", "20261127", "pequenas_companias", 107, "Fondo Sintético Pequeñas Compañías", None,
     "2026-08-20", 6, None, 2.10, 0.0, None, ["sri"]),
    # Histórico: captura anterior de una clase que ya aparece arriba
    ("demo_norte", "20261120", "rv_europa_a", 104, "Fondo Sintético Renta Variable Europa", "Clase A",
     "2026-05-02", 4, 5.0, 1.85, 0.0, 0.0, []),
    ("demo_sur", "20261128", "monetario", 201, "Fondo Sintético Monetario", None,
     "2026-10-30", 1, 0.5, 0.15, 0.0, 0.0, []),
    ("demo_sur", "20261128", "valor_internacional_r", 202, "Fondo Sintético Valor Internacional", "Clase R",
     "2026-11-10", 4, 5.0, 1.75, 0.0, 0.0, []),
    ("demo_sur", "20261128", "valor_internacional_i", 203, "Fondo Sintético Valor Internacional", "Clase I",
     "2026-11-10", 4, 5.0, 1.05, 0.0, 0.0, ["nombre_clase"]),
    ("demo_sur", "20261128", "valor_iberico", 204, "Fondo Sintético Valor Ibérico", None,
     "2026-11-10", 5, 5.0, 1.80, None, None, []),
    ("demo_sur", "20261128", "materias_primas", 205, "Fondo Sintético Materias Primas", None,
     "2026-07-01", 6, 5.0, 2.25, 0.0, 1.0, []),
    ("demo_sur", "20261128", "rf_flexible", None, "Fondo Sintético Renta Fija Flexible", None,
     "2026-11-10", None, 3.0, 0.90, 0.0, 0.0, []),
    ("demo_sur", "20261121", "valor_internacional_r", 202, "Fondo Sintético Valor Internacional", "Clase R",
     "2026-06-10", 4, 5.0, 1.78, 0.0, 0.0, []),
]


def evidencias(producto, clase, isin, gestora, fecha_doc, sri, horizonte, gastos, entrada, salida):
    def pct(v):
        return f"{v:.2f}".replace(".", ",") + " %"

    return {
        "isin": isin and f"ISIN: {isin} [sintético]",
        "nombre_producto": f"Producto: {producto}",
        "nombre_clase": clase and f"{clase} del {producto}",
        "gestora": f"Productor del PRIIP: {gestora}",
        "fecha_documento": fecha_doc and f"Este documento es válido a fecha de {fecha_doc}",
        "sri": sri and f"Hemos clasificado este producto en la clase de riesgo {sri} en una escala de 7",
        "periodo_mantenimiento_anios": horizonte and f"Período de mantenimiento recomendado: {horizonte:g} años",
        "gastos_corrientes_pct": gastos is not None and f"Comisiones de gestión y otros costes: {pct(gastos)}",
        "costes_entrada_pct": entrada is not None and f"Costes de entrada: {pct(entrada)}",
        "costes_salida_pct": salida is not None and (
            f"Costes de salida: hasta {pct(salida)} durante el primer año" if salida
            else f"Costes de salida: {pct(salida)}"
        ),
    }


def generar() -> list[dict]:
    salida_json = DIRECTORIO / "extraction"
    if salida_json.exists():
        shutil.rmtree(salida_json)

    filas = []
    for (fuente, fecha, slug, n_isin, producto, clase, fecha_doc, sri, horizonte,
         gastos, entrada, salida, no_verificadas) in FONDOS:
        isin = isin_ficticio(n_isin) if n_isin else None
        gestora = GESTORAS[fuente]
        valores = {
            "isin": isin, "nombre_producto": producto, "nombre_clase": clase, "gestora": gestora,
            "fecha_documento": fecha_doc, "sri": sri, "periodo_mantenimiento_anios": horizonte,
            "gastos_corrientes_pct": gastos, "costes_entrada_pct": entrada, "costes_salida_pct": salida,
        }
        textos = evidencias(producto, clase, isin, gestora, fecha_doc, sri, horizonte, gastos, entrada, salida)
        datos, verificacion = {}, {}
        for campo in da.CAMPOS:
            evidencia = textos[campo] or None
            if campo in no_verificadas and evidencia:
                evidencia = evidencia + " (texto reformulado por el modelo)"
            datos[campo] = valores[campo]
            datos[f"{campo}_evidencia"] = evidencia
            if evidencia:
                verificacion[campo] = campo not in no_verificadas

        markdown = f"markdown/{fuente}/{fecha}/{slug}_datos_fundamentales.md"
        contenido = {
            "markdown_origen": markdown,
            "modelo": MODELO,
            "datos": datos,
            "verificacion_evidencias": verificacion,
        }
        ruta = salida_json / fuente / fecha / f"{slug}_datos_fundamentales.json"
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(json.dumps(contenido, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        filas.append(da.registro_desde_json(contenido, f"extraction/{fuente}/{fecha}/{ruta.name}"))

    columnas = list(da.COLUMNAS_PROCEDENCIA)
    for campo in da.CAMPOS:
        columnas += [campo, f"{campo}_evidencia", f"{campo}_verificada"]
    tabla = pd.DataFrame(filas)[columnas]
    tabla["sri"] = tabla["sri"].astype("Int64")
    tabla.to_csv(DIRECTORIO / "fondos_sinteticos.csv", index=False, lineterminator="\n")
    print(f"{len(filas)} registros sintéticos -> {salida_json} y fondos_sinteticos.csv")
    return filas


if __name__ == "__main__":
    generar()
