from fastapi import APIRouter, HTTPException, Query

from db import get_conexion
from mi_negocio import TipoNegocio

router = APIRouter(prefix="/publicaciones", tags=["publicaciones"])

COLUMNAS = """
    p.id, n.id AS negocio_id, n.nombre AS negocio, n.direccion, n.tipo,
    b.nombre AS bolsa, b.descripcion, b.valor_original, b.precio,
    p.cantidad_disponible, p.retiro_inicio, p.retiro_fin
"""

# Kilómetros entre el negocio y tu punto, sobre la curva de la Tierra (fórmula del haversine)
DISTANCIA = """
    6371 * 2 * asin(sqrt(
        power(sin(radians(n.latitud - %(latitud)s) / 2), 2)
        + cos(radians(%(latitud)s)) * cos(radians(n.latitud))
        * power(sin(radians(n.longitud - %(longitud)s) / 2), 2)
    ))
"""


@router.get("/hoy")
def publicaciones_de_hoy(
        q: str | None = Query(default=None, min_length=2, max_length=60),
        tipo: TipoNegocio | None = None,
        precio_max: int | None = Query(default=None, gt=0),
        latitud: float | None = Query(default=None, ge=8, le=11.3),
        longitud: float | None = Query(default=None, ge=-86, le=-82.5),
        radio_km: float | None = Query(default=None, gt=0, le=50),
):
    if (latitud is None) != (longitud is None):
        raise HTTPException(status_code=400, detail="Mandá latitud y longitud juntas.")
    con_punto = latitud is not None
    if radio_km is not None and not con_punto:
        raise HTTPException(status_code=400, detail="Para filtrar por distancia hace falta tu ubicación.")

    condiciones = [
        "p.fecha = CURRENT_DATE",
        "p.cantidad_disponible > 0",
        "b.activa",
        "n.activo",
    ]
    valores = {"latitud": latitud, "longitud": longitud}

    if q is not None:
        condiciones.append("(b.nombre ILIKE %(texto)s OR n.nombre ILIKE %(texto)s OR b.descripcion ILIKE %(texto)s)")
        valores["texto"] = "%" + q + "%"
    if tipo is not None:
        condiciones.append("n.tipo = %(tipo)s")
        valores["tipo"] = tipo
    if precio_max is not None:
        condiciones.append("b.precio <= %(precio_max)s")
        valores["precio_max"] = precio_max
    if radio_km is not None:
        condiciones.append(f"({DISTANCIA}) <= %(radio_km)s")
        valores["radio_km"] = radio_km

    if con_punto:
        distancia = f"round(({DISTANCIA})::numeric, 1)"
        orden = "distancia_km, p.retiro_inicio"
    else:
        distancia = "NULL::numeric"
        orden = "p.retiro_inicio"

    consulta = f"""
        SELECT {COLUMNAS}, {distancia} AS distancia_km
        FROM publicacion p
        JOIN bolsa b   ON b.id = p.bolsa_id
        JOIN negocio n ON n.id = b.negocio_id
        WHERE {" AND ".join(condiciones)}
        ORDER BY {orden}
    """
    with get_conexion() as conexion:
        filas = conexion.execute(consulta, valores).fetchall()
    return filas


@router.get("/{publicacion_id}")
def publicacion_por_id(publicacion_id: int):
    with get_conexion() as conexion:
        fila = conexion.execute(
            f"""
            SELECT {COLUMNAS}
            FROM publicacion p
            JOIN bolsa b   ON b.id = p.bolsa_id
            JOIN negocio n ON n.id = b.negocio_id
            WHERE p.id = %s AND p.fecha = CURRENT_DATE
            """,
            (publicacion_id,),
        ).fetchone()
    if fila is None:
        raise HTTPException(status_code=404, detail="Esta bolsa ya no está publicada.")
    return fila
