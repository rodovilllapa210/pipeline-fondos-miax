"""Datos exclusivamente sintéticos para previsualizar y probar sin AWS."""

try:
    from .consultas import CAMPOS, convertir_filas
except ImportError:
    from consultas import CAMPOS, convertir_filas


def cargar_demo():
    filas = []
    for fuente, fecha, prefijo in [('fuente-alfa', '20261128', 'XX'), ('fuente-beta', '20261129', 'XY')]:
        for i in range(3):
            fila = dict(fuente=fuente, fecha_captura=fecha, isin=f'{prefijo}{i:010d}',
                        nombre_producto=f'Producto sintético {fuente[-4:]} {i + 1}',
                        nombre_clase=['A', 'I', None][i], gestora='Gestora sintética',
                        fecha_documento='2026-10-01', sri=i + 2, periodo_mantenimiento_anios=3 + i,
                        gastos_corrientes_pct=[0, 1.2, None][i], costes_entrada_pct=0,
                        costes_salida_pct=None, modelo='modelo-demostracion',
                        campos_informados=9, isin_formato_valido=True, isin_duplicado_captura=False,
                        gastos_corrientes_pct_condicionado=i == 1, costes_entrada_pct_condicionado=False)
            fila.update({c + '_verificada': True if i == 0 else None for c in CAMPOS})
            filas.append(fila)
    antiguo = {**filas[0], 'fecha_captura': '20261120', 'sri': 6}
    return convertir_filas([antiguo, *filas])
