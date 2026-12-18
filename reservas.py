import secrets

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from auth import usuario_actual
from db import get_conexion

router = APIRouter(prefix="/reservas", tags=["reservas"])

LETRAS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generar_codigo() -> str:
    return "".join(secrets.choice(LETRAS) for _ in range(4))


class ReservaEntrada(BaseModel):
    publicacion_id: int


@router.post("", status_code=201)
def reservar(datos: ReservaEntrada, usuario: dict = Depends(usuario_actual)):
    with get_conexion() as conexion:
        publicacion = conexion.execute(
            """
            UPDATE publicacion p
            SET cantidad_disponible = p.cantidad_disponible - 1
                FROM bolsa b
            JOIN negocio n ON n.id = b.negocio_id
            WHERE p.id = %s
              AND b.id = p.bolsa_id
              AND p.fecha = CURRENT_DATE
              AND p.cantidad_disponible > 0
              AND b.activa AND n.activo
                RETURNING p.id AS publicacion_id, p.fecha, p.retiro_inicio, p.retiro_fin,
                b.nombre AS bolsa, b.precio, b.valor_original,
                n.nombre AS negocio, n.direccion
            """,
            (datos.publicacion_id,),
        ).fetchone()

        if publicacion is None:
            raise HTTPException(status_code=409, detail="Ya no quedan bolsas de esta publicación.")

        reserva = conexion.execute(
            """
            INSERT INTO reserva (usuario_id, publicacion_id, cantidad, precio_pagado,
                                 codigo_retiro, estado, expira_en)
            VALUES (%s, %s, 1, %s, %s, 'pendiente_pago', %s + %s)
                RETURNING id, codigo_retiro
            """,
            (usuario["id"], publicacion["publicacion_id"], publicacion["precio"],
             generar_codigo(), publicacion["fecha"], publicacion["retiro_fin"]),
        ).fetchone()

    return publicacion | reserva


@router.get("/mias")
def mis_reservas(usuario: dict = Depends(usuario_actual)):
    with get_conexion() as conexion:
        filas = conexion.execute(
            """
            SELECT r.id, r.codigo_retiro, r.estado, r.precio_pagado,
                   p.fecha, p.fecha = CURRENT_DATE AS es_hoy,
                   p.retiro_inicio, p.retiro_fin,
                   r.estado = 'pendiente_pago'
                       AND (p.fecha > CURRENT_DATE
                       OR (p.fecha = CURRENT_DATE AND p.retiro_inicio > LOCALTIME))
                                                   AS se_puede_cancelar,
                   b.nombre AS bolsa, n.nombre AS negocio, n.direccion
            FROM reserva r
                     JOIN publicacion p ON p.id = r.publicacion_id
                     JOIN bolsa b       ON b.id = p.bolsa_id
                     JOIN negocio n     ON n.id = b.negocio_id
            WHERE r.usuario_id = %s
            ORDER BY p.fecha DESC, p.retiro_inicio, r.id DESC
                LIMIT 50
            """,
            (usuario["id"],),
        ).fetchall()
    return filas


@router.post("/{reserva_id}/cancelar")
def cancelar(reserva_id: int, usuario: dict = Depends(usuario_actual)):
    with get_conexion() as conexion:
        reserva = conexion.execute(
            """
            UPDATE reserva r
            SET estado = 'cancelada'
                FROM publicacion p
            WHERE r.id = %s
              AND r.usuario_id = %s
              AND p.id = r.publicacion_id
              AND r.estado = 'pendiente_pago'
              AND (p.fecha > CURRENT_DATE
               OR (p.fecha = CURRENT_DATE AND p.retiro_inicio > LOCALTIME))
                RETURNING r.id, r.publicacion_id, r.cantidad
            """,
            (reserva_id, usuario["id"]),
        ).fetchone()

        if reserva is None:
            raise HTTPException(status_code=409, detail="Esta reserva ya no se puede cancelar.")

        conexion.execute(
            """
            UPDATE publicacion
            SET cantidad_disponible = cantidad_disponible + %s
            WHERE id = %s
            """,
            (reserva["cantidad"], reserva["publicacion_id"]),
        )

    return {"id": reserva["id"], "estado": "cancelada"}
