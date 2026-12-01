"""Transforma capturas completas de JSON de KID en particiones Parquet locales."""

import argparse
import json
import math
import os
import re
import tempfile
from datetime import date, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq


CAMPOS_TEXTO = ("isin", "nombre_producto", "nombre_clase", "gestora")
CAMPOS_NUMERO = ("periodo_mantenimiento_anios", "gastos_corrientes_pct", "costes_entrada_pct", "costes_salida_pct")
CAMPOS = (*CAMPOS_TEXTO, "fecha_documento", "sri", *CAMPOS_NUMERO)
CAMPOS_COSTES = ("gastos_corrientes_pct", "costes_entrada_pct", "costes_salida_pct")
RE_CONDICION = re.compile(
    r"\b(desde|hasta|excepto|siempre que|en caso de|durante|antes de|"
    r"despues de|después de|a partir de)\b", re.IGNORECASE,
)
PATRON_FUENTE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


def esquema():
    campos = [pa.field(c, pa.string()) for c in CAMPOS_TEXTO]
    campos += [pa.field("fecha_documento", pa.date32()), pa.field("sri", pa.int32())]
    campos += [pa.field(c, pa.float64()) for c in CAMPOS_NUMERO]
    campos += [pa.field(c + "_evidencia", pa.string()) for c in CAMPOS]
    campos += [pa.field(c + "_verificada", pa.bool_()) for c in CAMPOS]
    campos += [pa.field(c + "_condicionado", pa.bool_()) for c in CAMPOS_COSTES]
    campos += [pa.field(c, pa.string()) for c in ("json_origen", "markdown_origen", "modelo")]
    campos += [pa.field("campos_informados", pa.int32()), pa.field("isin_formato_valido", pa.bool_()), pa.field("isin_duplicado_captura", pa.bool_())]
    return pa.schema(campos)


def texto(valor, campo):
    if valor is not None and not isinstance(valor, str):
        raise ValueError(f"{campo}: se esperaba texto o null")
    return valor


def convertir(documento, origen):
    if not isinstance(documento, dict) or not isinstance(documento.get("datos"), dict):
        raise ValueError("El JSON debe contener un objeto 'datos'")
    datos = documento["datos"]
    verificaciones = documento.get("verificacion_evidencias", {})
    if not isinstance(verificaciones, dict):
        raise ValueError("verificacion_evidencias debe ser un objeto")
    fila = {c: texto(datos.get(c), c) for c in CAMPOS_TEXTO}
    valor_fecha = datos.get("fecha_documento")
    if valor_fecha is not None:
        if not isinstance(valor_fecha, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", valor_fecha):
            raise ValueError("fecha_documento debe tener formato AAAA-MM-DD")
        valor_fecha = date.fromisoformat(valor_fecha)
    fila["fecha_documento"] = valor_fecha
    sri = datos.get("sri")
    if sri is not None and (isinstance(sri, bool) or not isinstance(sri, int) or not 1 <= sri <= 7):
        raise ValueError("sri debe ser un entero de 1 a 7 o null")
    fila["sri"] = sri
    for campo in CAMPOS_NUMERO:
        valor = datos.get(campo)
        if valor is not None and (isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor)):
            raise ValueError(f"{campo}: se esperaba un número finito o null")
        fila[campo] = float(valor) if valor is not None else None
    for campo in CAMPOS:
        fila[campo + "_evidencia"] = texto(datos.get(campo + "_evidencia"), campo + "_evidencia")
        verificada = verificaciones.get(campo)
        if verificada is not None and not isinstance(verificada, bool):
            raise ValueError(f"verificación de {campo}: se esperaba booleano o null")
        fila[campo + "_verificada"] = verificada
    # Se conserva el valor declarado; la marca no convierte un coste condicionado en vigente.
    for campo in CAMPOS_COSTES:
        evidencia = fila[campo + "_evidencia"]
        fila[campo + "_condicionado"] = None if evidencia is None else bool(RE_CONDICION.search(evidencia))
    fila.update(json_origen=origen, markdown_origen=texto(documento.get("markdown_origen"), "markdown_origen"), modelo=texto(documento.get("modelo"), "modelo"))
    fila["campos_informados"] = sum(fila[c] is not None for c in CAMPOS)
    fila["isin_formato_valido"] = None if fila["isin"] is None else bool(re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", fila["isin"]))
    fila["isin_duplicado_captura"] = False
    return fila


def procesar(entrada, salida, fuente, fecha, reemplazar=False):
    """Procesa todos los JSON de una captura completa; publica solo tras validar todos."""
    if not PATRON_FUENTE.fullmatch(fuente):
        raise ValueError("fuente debe contener solo minúsculas, números, guiones o guiones bajos")
    if not re.fullmatch(r"\d{8}", fecha):
        raise ValueError("fecha de captura debe tener formato AAAAMMDD")
    datetime.strptime(fecha, "%Y%m%d")
    entrada, salida = Path(entrada), Path(salida)
    if not entrada.is_dir():
        raise ValueError("La carpeta de entrada no existe")
    archivos = sorted(archivo for archivo in entrada.iterdir() if archivo.is_file() and archivo.suffix.lower() == ".json")
    if not archivos:
        raise ValueError("No se encontraron archivos JSON")
    filas = []
    for archivo in archivos:
        try:
            with archivo.open(encoding="utf-8") as f:
                documento = json.load(f)
            filas.append(convertir(documento, f"extraction/{fuente}/{fecha}/{archivo.name}"))
        except (ValueError, OSError) as exc:
            raise ValueError(f"{archivo.name}: {exc}") from exc
    conteos = {}
    for fila in filas:
        isin = fila["isin"]
        if isin:
            conteos[isin] = conteos.get(isin, 0) + 1
    for fila in filas:
        fila["isin_duplicado_captura"] = bool(fila["isin"] and conteos[fila["isin"]] > 1)
    tabla = pa.Table.from_pylist(filas, schema=esquema())
    particion = salida / "curated" / "fondos" / fuente / fecha
    particion.mkdir(parents=True, exist_ok=True)
    temporal = None
    bloqueo = particion / ".procesando.lock"
    try:
        descriptor = os.open(bloqueo, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise ValueError(f"Partición bloqueada: {bloqueo}") from exc
    os.close(descriptor)
    try:
        destino = particion / "fondos.parquet"
        if destino.exists():
            anterior = pq.ParquetFile(destino).read()
            if anterior.equals(tabla):
                return destino, len(filas)
            if not reemplazar:
                raise ValueError("La partición ya existe con datos diferentes; compruebe que la captura esté completa y utilice --reemplazar")
        with tempfile.NamedTemporaryFile(prefix=".fondos-", suffix=".tmp", dir=particion, delete=False) as f:
            temporal = Path(f.name)
        pq.write_table(tabla, temporal, compression="snappy")
        os.replace(temporal, destino)
    finally:
        if temporal is not None and temporal.exists():
            temporal.unlink()
        bloqueo.unlink()
    return destino, len(filas)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entrada", required=True, help="Carpeta local con todos los JSON de una captura")
    parser.add_argument("--salida", required=True, help="Directorio raíz de salida local")
    parser.add_argument("--fuente", required=True)
    parser.add_argument("--fecha", required=True, help="Fecha de captura AAAAMMDD")
    parser.add_argument("--reemplazar", action="store_true", help="Reemplaza una partición existente con contenido diferente")
    args = parser.parse_args()
    try:
        ruta, cantidad = procesar(args.entrada, args.salida, args.fuente, args.fecha, args.reemplazar)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Error: {exc}\n")
    print(f"{cantidad} registros escritos en {ruta}")


if __name__ == "__main__":
    main()
