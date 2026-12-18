from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from auth import usuario_actual
from db import get_conexion

router = APIRouter(prefix="/mi-negocio", tags=["mi negocio"])

class EntregaEntrada(BaseModel):
    codigo: str


@router.get("")
def mis_negocios(usuario: dict = Depends(usuario_actual)):
    with get_conexion() as conexion:
        negocios = conexion.execute(
            """
            SELECT id, nombre, tipo, direccion
            FROM negocio
            WHERE propietario_id = %s AND activo
            ORDER BY nombre
            """,
            (usuario["id"],),
        ).fetchall()
    return negocios


@router.get("/pedidos-hoy")
def pedidos_de_hoy(usuario: dict = Depends(usuario_actual)):
    with get_conexion() as conexion:
        pedidos = conexion.execute(
            """
            SELECT r.id, r.codigo_retiro, r.estado, r.precio_pagado,
                   p.retiro_inicio, p.retiro_fin,
                   b.nombre AS bolsa, n.nombre AS negocio,
                   COALESCE(u.nombre, 'Cliente') AS cliente
            FROM reserva r
                     JOIN publicacion p ON p.id = r.publicacion_id
                     JOIN bolsa b       ON b.id = p.bolsa_id
                     JOIN negocio n     ON n.id = b.negocio_id
                     JOIN usuario u     ON u.id = r.usuario_id
            WHERE n.propietario_id = %s
              AND p.fecha = CURRENT_DATE
              AND r.estado <> 'cancelada'
            ORDER BY r.estado = 'entregada', p.retiro_inicio, r.id
            """,
            (usuario["id"],),
        ).fetchall()
    return pedidos


@router.post("/entregar")
def entregar(datos: EntregaEntrada, usuario: dict = Depends(usuario_actual)):
    codigo = datos.codigo.strip().upper().removeprefix("#")

    with get_conexion() as conexion:
        pedido = conexion.execute(
            """
            UPDATE reserva r
            SET estado = 'entregada', entregada_en = now()
                FROM publicacion p
            JOIN bolsa b   ON b.id = p.bolsa_id
                JOIN negocio n ON n.id = b.negocio_id
            WHERE r.codigo_retiro = %s
              AND p.id = r.publicacion_id
              AND n.propietario_id = %s
              AND p.fecha = CURRENT_DATE
              AND r.estado IN ('pendiente_pago', 'pagada')
                RETURNING r.id, r.codigo_retiro, r.precio_pagado, b.nombre AS bolsa
            """,
            (codigo, usuario["id"]),
        ).fetchone()

        if pedido is None:
            motivo = conexion.execute(
                """
                SELECT r.estado
                FROM reserva r
                         JOIN publicacion p ON p.id = r.publicacion_id
                         JOIN bolsa b       ON b.id = p.bolsa_id
                         JOIN negocio n     ON n.id = b.negocio_id
                WHERE r.codigo_retiro = %s
                  AND n.propietario_id = %s
                  AND p.fecha = CURRENT_DATE
                """,
                (codigo, usuario["id"]),
            ).fetchone()

            if motivo is None:
                raise HTTPException(status_code=404, detail="No hay ningún pedido de hoy con ese código.")
            if motivo["estado"] == "entregada":
                raise HTTPException(status_code=409, detail="Ese pedido ya fue entregado.")
            raise HTTPException(status_code=409, detail="Ese pedido fue cancelado.")

    return pedido
