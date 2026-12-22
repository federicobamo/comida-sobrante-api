from datetime import datetime, time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from auth import usuario_actual
from db import get_conexion

router = APIRouter(prefix="/mi-negocio", tags=["mi negocio"])

TipoNegocio = Literal["panaderia", "soda", "restaurante", "cafeteria", "supermercado", "otro"]


class NegocioNuevo(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    nombre: str = Field(min_length=3, max_length=100)
    tipo: TipoNegocio
    direccion: str = Field(min_length=5, max_length=250)
    latitud: float = Field(ge=8, le=11.3)
    longitud: float = Field(ge=-86, le=-82.5)
    telefono: str | None = Field(default=None, pattern=r"^\d{8}$")


class EntregaEntrada(BaseModel):
    codigo: str


class BolsaDatos(BaseModel):
    nombre: str = Field(min_length=3, max_length=100)
    descripcion: str | None = Field(default=None, max_length=300)
    valor_original: int = Field(gt=0, le=100000)
    precio: int = Field(gt=0)


class BolsaNueva(BolsaDatos):
    negocio_id: int


def revisar_precio(datos: BolsaDatos):
    if datos.precio >= datos.valor_original:
        raise HTTPException(status_code=400, detail="El precio tiene que ser menor que el valor original.")


def revisar_horario(inicio: time, fin: time):
    if fin <= inicio:
        raise HTTPException(status_code=400, detail="La hora de cierre tiene que ser después de la de inicio.")
    if fin <= datetime.now().time():
        raise HTTPException(status_code=400, detail="Ese horario ya pasó. Elegí uno más tarde.")


class OfertaNueva(BolsaNueva):
    cantidad: int = Field(gt=0, le=50)
    retiro_inicio: time
    retiro_fin: time


class VisibilidadEntrada(BaseModel):
    activa: bool


class CambiosPublicacion(BaseModel):
    cantidad: int | None = Field(default=None, gt=0, le=50)
    retiro_inicio: time | None = None
    retiro_fin: time | None = None


class PublicacionEntrada(BaseModel):
    bolsa_id: int
    cantidad: int = Field(gt=0, le=50)
    retiro_inicio: time
    retiro_fin: time


@router.get("")
def mis_negocios(usuario: dict = Depends(usuario_actual)):
    with get_conexion() as conexion:
        negocios = conexion.execute(
            """
            SELECT n.id, n.nombre, n.tipo, n.direccion,
                   round(avg(c.estrellas), 1) AS calificacion,
                   count(c.estrellas) AS calificaciones
            FROM negocio n
                     LEFT JOIN bolsa b        ON b.negocio_id = n.id
                     LEFT JOIN publicacion p  ON p.bolsa_id = b.id
                     LEFT JOIN reserva r      ON r.publicacion_id = p.id
                     LEFT JOIN calificacion c ON c.reserva_id = r.id
            WHERE n.propietario_id = %s AND n.activo
            GROUP BY n.id
            ORDER BY n.nombre
            """,
            (usuario["id"],),
        ).fetchall()
    return negocios


@router.post("", status_code=201)
def crear_negocio(datos: NegocioNuevo, usuario: dict = Depends(usuario_actual)):
    with get_conexion() as conexion:
        repetido = conexion.execute(
            """
            SELECT 1 FROM negocio
            WHERE propietario_id = %s AND lower(nombre) = lower(%s)
            """,
            (usuario["id"], datos.nombre),
        ).fetchone()
        if repetido is not None:
            raise HTTPException(status_code=409, detail="Ya tenés un negocio con ese nombre.")

        negocio = conexion.execute(
            """
            INSERT INTO negocio (propietario_id, nombre, tipo, direccion, latitud, longitud, telefono)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id, nombre, tipo, direccion
            """,
            (
                usuario["id"], datos.nombre, datos.tipo, datos.direccion,
                datos.latitud, datos.longitud, datos.telefono,
            ),
        ).fetchone()
    return negocio


@router.get("/negocios/{negocio_id}")
def ver_negocio(negocio_id: int, usuario: dict = Depends(usuario_actual)):
    with get_conexion() as conexion:
        negocio = conexion.execute(
            """
            SELECT id, nombre, tipo, direccion, latitud, longitud, telefono
            FROM negocio
            WHERE id = %s AND propietario_id = %s AND activo
            """,
            (negocio_id, usuario["id"]),
        ).fetchone()
    if negocio is None:
        raise HTTPException(status_code=404, detail="No encontramos ese negocio en tu cuenta.")
    return negocio


@router.put("/negocios/{negocio_id}")
def editar_negocio(negocio_id: int, datos: NegocioNuevo, usuario: dict = Depends(usuario_actual)):
    with get_conexion() as conexion:
        repetido = conexion.execute(
            """
            SELECT 1 FROM negocio
            WHERE propietario_id = %s AND lower(nombre) = lower(%s) AND id <> %s
            """,
            (usuario["id"], datos.nombre, negocio_id),
        ).fetchone()
        if repetido is not None:
            raise HTTPException(status_code=409, detail="Ya tenés otro negocio con ese nombre.")

        negocio = conexion.execute(
            """
            UPDATE negocio
            SET nombre = %s, tipo = %s, direccion = %s, latitud = %s, longitud = %s, telefono = %s
            WHERE id = %s AND propietario_id = %s AND activo
                RETURNING id, nombre, tipo, direccion, latitud, longitud, telefono
            """,
            (
                datos.nombre, datos.tipo, datos.direccion, datos.latitud, datos.longitud,
                datos.telefono, negocio_id, usuario["id"],
            ),
        ).fetchone()

    if negocio is None:
        raise HTTPException(status_code=404, detail="No encontramos ese negocio en tu cuenta.")
    return negocio


@router.get("/resumen")
def resumen(dias: int = Query(default=7, ge=1, le=30), usuario: dict = Depends(usuario_actual)):
    with get_conexion() as conexion:
        por_dia = conexion.execute(
            """
            WITH mias AS (
                SELECT r.estado, r.precio_pagado, b.valor_original, p.fecha
                FROM reserva r
                         JOIN publicacion p ON p.id = r.publicacion_id
                         JOIN bolsa b ON b.id = p.bolsa_id
                         JOIN negocio n ON n.id = b.negocio_id
                WHERE n.propietario_id = %(usuario)s
                  AND p.fecha > CURRENT_DATE - %(dias)s
            ),
                 calendario AS (
                     SELECT generate_series(CURRENT_DATE - (%(dias)s - 1), CURRENT_DATE, interval '1 day')::date AS fecha
                 )
            SELECT c.fecha,
                   COUNT(m.estado) FILTER (WHERE m.estado = 'entregada') AS entregadas,
                COALESCE(SUM(m.precio_pagado) FILTER (WHERE m.estado = 'entregada'), 0) AS ingresos,
                   COALESCE(SUM(m.valor_original - m.precio_pagado) FILTER (WHERE m.estado = 'entregada'), 0) AS ahorro,
                   COUNT(m.estado) FILTER (WHERE m.estado IN ('pendiente_pago', 'pagada') AND c.fecha < CURRENT_DATE) AS no_retiradas
            FROM calendario c
                     LEFT JOIN mias m ON m.fecha = c.fecha
            GROUP BY c.fecha
            ORDER BY c.fecha
            """,
            {"usuario": usuario["id"], "dias": dias},
        ).fetchall()

        hoy = conexion.execute(
            """
            SELECT COUNT(*) FILTER (WHERE r.estado <> 'cancelada') AS reservadas,
                COUNT(*) FILTER (WHERE r.estado = 'entregada') AS entregadas,
                COUNT(*) FILTER (WHERE r.estado IN ('pendiente_pago', 'pagada')) AS por_entregar
            FROM reserva r
                     JOIN publicacion p ON p.id = r.publicacion_id
                     JOIN bolsa b ON b.id = p.bolsa_id
                     JOIN negocio n ON n.id = b.negocio_id
            WHERE n.propietario_id = %s AND p.fecha = CURRENT_DATE
            """,
            (usuario["id"],),
        ).fetchone()

    totales = {
        "entregadas": sum(d["entregadas"] for d in por_dia),
        "ingresos": sum(d["ingresos"] for d in por_dia),
        "ahorro": sum(d["ahorro"] for d in por_dia),
        "no_retiradas": sum(d["no_retiradas"] for d in por_dia),
    }
    return {"dias": dias, "hoy": hoy, "totales": totales, "por_dia": por_dia}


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


@router.get("/bolsas")
def mis_bolsas(usuario: dict = Depends(usuario_actual)):
    with get_conexion() as conexion:
        bolsas = conexion.execute(
            """
            SELECT b.id, b.nombre, b.descripcion, b.precio, b.valor_original,
                   b.negocio_id, n.nombre AS negocio,
                   p.id AS publicacion_id, p.cantidad_total, p.cantidad_disponible,
                   p.retiro_inicio, p.retiro_fin, b.activa
            FROM bolsa b
                     JOIN negocio n ON n.id = b.negocio_id
                     LEFT JOIN publicacion p ON p.bolsa_id = b.id AND p.fecha = CURRENT_DATE
            WHERE n.propietario_id = %s AND n.activo
            ORDER BY b.activa DESC, n.nombre, b.nombre
            """,
            (usuario["id"],),
        ).fetchall()
    return bolsas


@router.post("/publicar", status_code=201)
def publicar(datos: PublicacionEntrada, usuario: dict = Depends(usuario_actual)):
    revisar_horario(datos.retiro_inicio, datos.retiro_fin)

    with get_conexion() as conexion:
        publicacion = conexion.execute(
            """
            INSERT INTO publicacion (bolsa_id, cantidad_total, cantidad_disponible,
                                     retiro_inicio, retiro_fin)
            SELECT b.id, %s, %s, %s, %s
            FROM bolsa b
                     JOIN negocio n ON n.id = b.negocio_id
            WHERE b.id = %s
              AND n.propietario_id = %s
              AND b.activa AND n.activo
                ON CONFLICT (bolsa_id, fecha) DO NOTHING
            RETURNING id, bolsa_id, cantidad_total, cantidad_disponible,
                      retiro_inicio, retiro_fin
            """,
            (datos.cantidad, datos.cantidad, datos.retiro_inicio, datos.retiro_fin,
             datos.bolsa_id, usuario["id"]),
        ).fetchone()

        if publicacion is None:
            es_mia = conexion.execute(
                """
                SELECT b.id, b.activa
                FROM bolsa b
                         JOIN negocio n ON n.id = b.negocio_id
                WHERE b.id = %s AND n.propietario_id = %s
                """,
                (datos.bolsa_id, usuario["id"]),
            ).fetchone()

            if es_mia is None:
                raise HTTPException(status_code=404, detail="No encontramos esa bolsa en tus negocios.")
            if not es_mia["activa"]:
                raise HTTPException(status_code=409, detail="Esa bolsa está oculta. Mostrala antes de publicarla.")
            raise HTTPException(status_code=409, detail="Ya publicaste esta bolsa hoy.")

    return publicacion


@router.post("/bolsas", status_code=201)
def crear_bolsa(datos: BolsaNueva, usuario: dict = Depends(usuario_actual)):
    revisar_precio(datos)

    with get_conexion() as conexion:
        bolsa = conexion.execute(
            """
            INSERT INTO bolsa (negocio_id, nombre, descripcion, valor_original, precio)
            SELECT n.id, %s, %s, %s, %s
            FROM negocio n
            WHERE n.id = %s AND n.propietario_id = %s AND n.activo
                RETURNING id, negocio_id, nombre, descripcion, valor_original, precio
            """,
            (datos.nombre, datos.descripcion, datos.valor_original, datos.precio,
             datos.negocio_id, usuario["id"]),
        ).fetchone()

    if bolsa is None:
        raise HTTPException(status_code=404, detail="No encontramos ese negocio en tu cuenta.")
    return bolsa


@router.put("/bolsas/{bolsa_id}")
def editar_bolsa(bolsa_id: int, datos: BolsaDatos, usuario: dict = Depends(usuario_actual)):
    revisar_precio(datos)

    with get_conexion() as conexion:
        bolsa = conexion.execute(
            """
            UPDATE bolsa b
            SET nombre = %s, descripcion = %s, valor_original = %s, precio = %s
                FROM negocio n
            WHERE b.id = %s
              AND n.id = b.negocio_id
              AND n.propietario_id = %s
                RETURNING b.id, b.negocio_id, b.nombre, b.descripcion, b.valor_original, b.precio
            """,
            (datos.nombre, datos.descripcion, datos.valor_original, datos.precio,
             bolsa_id, usuario["id"]),
        ).fetchone()

    if bolsa is None:
        raise HTTPException(status_code=404, detail="No encontramos esa bolsa en tus negocios.")
    return bolsa


@router.post("/ofertas", status_code=201)
def crear_oferta(datos: OfertaNueva, usuario: dict = Depends(usuario_actual)):
    revisar_precio(datos)
    revisar_horario(datos.retiro_inicio, datos.retiro_fin)

    with get_conexion() as conexion:
        bolsa = conexion.execute(
            """
            INSERT INTO bolsa (negocio_id, nombre, descripcion, valor_original, precio)
            SELECT n.id, %s, %s, %s, %s
            FROM negocio n
            WHERE n.id = %s AND n.propietario_id = %s AND n.activo
                RETURNING id, nombre
            """,
            (datos.nombre, datos.descripcion, datos.valor_original, datos.precio,
             datos.negocio_id, usuario["id"]),
        ).fetchone()

        if bolsa is None:
            raise HTTPException(status_code=404, detail="No encontramos ese negocio en tu cuenta.")

        publicacion = conexion.execute(
            """
            INSERT INTO publicacion (bolsa_id, cantidad_total, cantidad_disponible,
                                     retiro_inicio, retiro_fin)
            VALUES (%s, %s, %s, %s, %s)
                RETURNING id, cantidad_total, retiro_inicio, retiro_fin
            """,
            (bolsa["id"], datos.cantidad, datos.cantidad, datos.retiro_inicio, datos.retiro_fin),
        ).fetchone()

    return {"bolsa_id": bolsa["id"], "nombre": bolsa["nombre"]} | publicacion


@router.patch("/bolsas/{bolsa_id}")
def cambiar_visibilidad(bolsa_id: int, datos: VisibilidadEntrada, usuario: dict = Depends(usuario_actual)):
    with get_conexion() as conexion:
        bolsa = conexion.execute(
            """
            UPDATE bolsa b
            SET activa = %s
                FROM negocio n
            WHERE b.id = %s
              AND n.id = b.negocio_id
              AND n.propietario_id = %s
                RETURNING b.id, b.nombre, b.activa
            """,
            (datos.activa, bolsa_id, usuario["id"]),
        ).fetchone()
    if bolsa is None:
        raise HTTPException(status_code=404, detail="No encontramos esa bolsa en tus negocios.")
    return bolsa


@router.patch("/publicaciones/{publicacion_id}")
def editar_publicacion(publicacion_id: int, datos: CambiosPublicacion, usuario: dict = Depends(usuario_actual)):
    with get_conexion() as conexion:
        actual = conexion.execute(
            """
            SELECT p.cantidad_total, p.cantidad_disponible, p.retiro_inicio, p.retiro_fin
            FROM publicacion p
                     JOIN bolsa b ON b.id = p.bolsa_id
                     JOIN negocio n ON n.id = b.negocio_id
            WHERE p.id = %s
              AND n.propietario_id = %s
              AND p.fecha = CURRENT_DATE
                FOR UPDATE OF p
            """,
            (publicacion_id, usuario["id"]),
        ).fetchone()
        if actual is None:
            raise HTTPException(status_code=404, detail="No encontramos esa oferta de hoy en tus negocios.")

        reservadas = actual["cantidad_total"] - actual["cantidad_disponible"]

        cantidad = actual["cantidad_total"]
        if datos.cantidad is not None:
            cantidad = datos.cantidad
        if cantidad < reservadas:
            raise HTTPException(
                status_code=409,
                detail=f"Ya hay {reservadas} reservadas: la cantidad no puede ser menor.",
            )

        inicio = actual["retiro_inicio"]
        if datos.retiro_inicio is not None:
            inicio = datos.retiro_inicio
        fin = actual["retiro_fin"]
        if datos.retiro_fin is not None:
            fin = datos.retiro_fin

        if inicio != actual["retiro_inicio"] or fin != actual["retiro_fin"]:
            if reservadas > 0:
                raise HTTPException(
                    status_code=409,
                    detail="Ya hay reservas: el horario no se puede cambiar.",
                )
            revisar_horario(inicio, fin)

        publicacion = conexion.execute(
            """
            UPDATE publicacion
            SET cantidad_total = %s,
                cantidad_disponible = %s,
                retiro_inicio = %s,
                retiro_fin = %s
            WHERE id = %s
                RETURNING id, cantidad_total, cantidad_disponible, retiro_inicio, retiro_fin
            """,
            (cantidad, cantidad - reservadas, inicio, fin, publicacion_id),
        ).fetchone()
    return publicacion
