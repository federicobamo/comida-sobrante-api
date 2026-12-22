import secrets
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from auth import usuario_actual
from db import get_conexion

router = APIRouter(prefix="/reservas", tags=["reservas"])

LETRAS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generar_codigo() -> str:
    return "".join(secrets.choice(LETRAS) for _ in range(4))


class ReservaEntrada(BaseModel):
    publicacion_id: int


class CalificacionEntrada(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    estrellas: int = Field(ge=1, le=5)
    comentario: str | None = Field(default=None, max_length=300)


MotivoReporte = Literal["no_entregada", "mal_estado", "incompleta", "otro"]


class ReporteEntrada(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    motivo: MotivoReporte
    detalle: str | None = Field(default=None, max_length=500)


# Sin retirar y con el horario de retiro ya terminado. No se guarda: se calcula.
VENCIDA = """
    r.estado IN ('pendiente_pago', 'pagada')
    AND (p.fecha < CURRENT_DATE OR (p.fecha = CURRENT_DATE AND p.retiro_fin < LOCALTIME))
"""


def reserva_propia(conexion, reserva_id: int, usuario_id: int) -> dict:
    reserva = conexion.execute(
        "SELECT id, estado FROM reserva WHERE id = %s AND usuario_id = %s",
        (reserva_id, usuario_id),
    ).fetchone()
    if reserva is None:
        raise HTTPException(status_code=404, detail="No encontramos ese pedido.")
    return reserva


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
            f"""
            SELECT r.id, r.codigo_retiro, r.estado, r.precio_pagado,
                   p.fecha, p.fecha = CURRENT_DATE AS es_hoy,
                   p.retiro_inicio, p.retiro_fin,
                   r.estado = 'pendiente_pago'
                       AND (p.fecha > CURRENT_DATE
                       OR (p.fecha = CURRENT_DATE AND p.retiro_inicio > LOCALTIME))
                                                   AS se_puede_cancelar,
                   ({VENCIDA}) AS vencida,
                   c.reserva_id IS NOT NULL AS calificada,
                   b.nombre AS bolsa, n.nombre AS negocio, n.direccion
            FROM reserva r
                     JOIN publicacion p ON p.id = r.publicacion_id
                     JOIN bolsa b       ON b.id = p.bolsa_id
                     JOIN negocio n     ON n.id = b.negocio_id
                     LEFT JOIN calificacion c ON c.reserva_id = r.id
            WHERE r.usuario_id = %s
            ORDER BY p.fecha DESC, p.retiro_inicio, r.id DESC
                LIMIT 50
            """,
            (usuario["id"],),
        ).fetchall()
    return filas


# Va ANTES de /{reserva_id}, igual que /favoritos/ids
@router.get("/activas")
def cantidad_activas(usuario: dict = Depends(usuario_actual)):
    with get_conexion() as conexion:
        fila = conexion.execute(
            """
            SELECT COUNT(*) AS cantidad
            FROM reserva r
                     JOIN publicacion p ON p.id = r.publicacion_id
            WHERE r.usuario_id = %s
              AND r.estado IN ('pendiente_pago', 'pagada')
              AND p.fecha = CURRENT_DATE
              AND p.retiro_fin >= LOCALTIME
            """,
            (usuario["id"],),
        ).fetchone()
    return fila


@router.get("/{reserva_id}")
def ver_reserva(reserva_id: int, usuario: dict = Depends(usuario_actual)):
    with get_conexion() as conexion:
        reserva = conexion.execute(
            f"""
            SELECT r.id, r.codigo_retiro, r.estado, r.precio_pagado, r.entregada_en,
                   b.valor_original, b.nombre AS bolsa, b.descripcion,
                   p.fecha, p.fecha = CURRENT_DATE AS es_hoy, p.retiro_inicio, p.retiro_fin,
                   r.estado = 'pendiente_pago'
                       AND (p.fecha > CURRENT_DATE
                       OR (p.fecha = CURRENT_DATE AND p.retiro_inicio > LOCALTIME))
                                                   AS se_puede_cancelar,
                   ({VENCIDA}) AS vencida,
                   n.nombre AS negocio, n.direccion, n.telefono,
                   c.estrellas, c.comentario,
                   rep.motivo AS reporte_motivo
            FROM reserva r
            JOIN publicacion p ON p.id = r.publicacion_id
            JOIN bolsa b       ON b.id = p.bolsa_id
            JOIN negocio n     ON n.id = b.negocio_id
            LEFT JOIN calificacion c ON c.reserva_id = r.id
            LEFT JOIN reporte rep    ON rep.reserva_id = r.id
            WHERE r.id = %s AND r.usuario_id = %s
            """,
            (reserva_id, usuario["id"]),
        ).fetchone()
    if reserva is None:
        raise HTTPException(status_code=404, detail="No encontramos ese pedido.")
    return reserva


@router.post("/{reserva_id}/calificacion", status_code=201)
def calificar(reserva_id: int, datos: CalificacionEntrada, usuario: dict = Depends(usuario_actual)):
    with get_conexion() as conexion:
        reserva = reserva_propia(conexion, reserva_id, usuario["id"])
        if reserva["estado"] != "entregada":
            raise HTTPException(status_code=409, detail="Solo podés calificar una bolsa que ya retiraste.")

        calificacion = conexion.execute(
            """
            INSERT INTO calificacion (reserva_id, estrellas, comentario)
            VALUES (%s, %s, %s)
                ON CONFLICT (reserva_id) DO NOTHING
            RETURNING estrellas, comentario
            """,
            (reserva_id, datos.estrellas, datos.comentario or None),
        ).fetchone()

    if calificacion is None:
        raise HTTPException(status_code=409, detail="Ya calificaste esta bolsa.")
    return calificacion


@router.post("/{reserva_id}/reporte", status_code=201)
def reportar(reserva_id: int, datos: ReporteEntrada, usuario: dict = Depends(usuario_actual)):
    if datos.motivo == "otro" and not datos.detalle:
        raise HTTPException(status_code=400, detail="Contanos qué pasó.")

    with get_conexion() as conexion:
        reserva = reserva_propia(conexion, reserva_id, usuario["id"])
        if reserva["estado"] == "cancelada":
            raise HTTPException(status_code=409, detail="Una reserva cancelada no se puede reportar.")

        reporte = conexion.execute(
            """
            INSERT INTO reporte (reserva_id, motivo, detalle)
            VALUES (%s, %s, %s)
                ON CONFLICT (reserva_id) DO NOTHING
            RETURNING id, motivo
            """,
            (reserva_id, datos.motivo, datos.detalle or None),
        ).fetchone()

    if reporte is None:
        raise HTTPException(status_code=409, detail="Ya reportaste este pedido. Te vamos a escribir pronto.")
    return reporte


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
