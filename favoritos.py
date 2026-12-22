from fastapi import APIRouter, Depends, HTTPException

from auth import usuario_actual
from db import get_conexion

router = APIRouter(prefix="/favoritos", tags=["favoritos"])


@router.get("")
def mis_favoritos(usuario: dict = Depends(usuario_actual)):
    with get_conexion() as conexion:
        filas = conexion.execute(
            """
            SELECT n.id, n.nombre, n.tipo, n.direccion,
                   COALESCE(
                           json_agg(
                                   json_build_object(
                                           'id', p.id,
                                           'bolsa', b.nombre,
                                           'precio', b.precio,
                                           'valor_original', b.valor_original,
                                           'cantidad_disponible', p.cantidad_disponible,
                                           'retiro_inicio', p.retiro_inicio,
                                           'retiro_fin', p.retiro_fin
                                   )
                                       ORDER BY p.retiro_inicio
                           ) FILTER (WHERE p.id IS NOT NULL),
                           '[]'
                   ) AS ofertas
            FROM favorito f
                     JOIN negocio n ON n.id = f.negocio_id AND n.activo
                     LEFT JOIN bolsa b ON b.negocio_id = n.id AND b.activa
                     LEFT JOIN publicacion p ON p.bolsa_id = b.id
                AND p.fecha = CURRENT_DATE
                AND p.cantidad_disponible > 0
            WHERE f.usuario_id = %s
            GROUP BY n.id, f.creado_en
            ORDER BY COUNT(p.id) > 0 DESC, f.creado_en DESC
            """,
            (usuario["id"],),
        ).fetchall()
    return filas


# Va ANTES de /{negocio_id}: si no, FastAPI intentaría leer "ids" como un número
@router.get("/ids")
def ids_favoritos(usuario: dict = Depends(usuario_actual)):
    with get_conexion() as conexion:
        filas = conexion.execute(
            "SELECT negocio_id FROM favorito WHERE usuario_id = %s",
            (usuario["id"],),
        ).fetchall()
    return [fila["negocio_id"] for fila in filas]


@router.get("/{negocio_id}")
def es_favorito(negocio_id: int, usuario: dict = Depends(usuario_actual)):
    with get_conexion() as conexion:
        fila = conexion.execute(
            "SELECT 1 FROM favorito WHERE usuario_id = %s AND negocio_id = %s",
            (usuario["id"], negocio_id),
        ).fetchone()
    return {"negocio_id": negocio_id, "favorito": fila is not None}


@router.put("/{negocio_id}")
def guardar_favorito(negocio_id: int, usuario: dict = Depends(usuario_actual)):
    with get_conexion() as conexion:
        negocio = conexion.execute(
            "SELECT id FROM negocio WHERE id = %s AND activo",
            (negocio_id,),
        ).fetchone()
        if negocio is None:
            raise HTTPException(status_code=404, detail="Ese negocio no existe.")

        conexion.execute(
            """
            INSERT INTO favorito (usuario_id, negocio_id)
            VALUES (%s, %s)
                ON CONFLICT DO NOTHING
            """,
            (usuario["id"], negocio_id),
        )
    return {"negocio_id": negocio_id, "favorito": True}


@router.delete("/{negocio_id}")
def quitar_favorito(negocio_id: int, usuario: dict = Depends(usuario_actual)):
    with get_conexion() as conexion:
        conexion.execute(
            "DELETE FROM favorito WHERE usuario_id = %s AND negocio_id = %s",
            (usuario["id"], negocio_id),
        )
    return {"negocio_id": negocio_id, "favorito": False}
