from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from auth import router as auth_router
from comercios import router as comercios_router
from db import get_conexion
from reservas import router as reservas_router
from mi_negocio import router as mi_negocio_router


app = FastAPI(title="Comida Sobrante API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8081", "http://127.0.0.1:8081"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

app.include_router(comercios_router)
app.include_router(auth_router)
app.include_router(reservas_router)
app.include_router(mi_negocio_router)



@app.get("/")
def inicio():
    return {"mensaje": "¡La API de comida sobrante está funcionando!"}


@app.get("/publicaciones/hoy")
def publicaciones_de_hoy():
    with get_conexion() as conexion:
        filas = conexion.execute("""
                                 SELECT p.id, n.nombre AS negocio, n.direccion,
                                        b.nombre AS bolsa, b.descripcion,
                                        b.valor_original, b.precio,
                                        p.cantidad_disponible, p.retiro_inicio, p.retiro_fin
                                 FROM publicacion p
                                          JOIN bolsa b   ON b.id = p.bolsa_id
                                          JOIN negocio n ON n.id = b.negocio_id
                                 WHERE p.fecha = CURRENT_DATE
                                   AND p.cantidad_disponible > 0
                                   AND b.activa AND n.activo
                                 ORDER BY p.retiro_inicio
                                 """).fetchall()
    return filas


@app.get("/publicaciones/{publicacion_id}")
def publicacion_por_id(publicacion_id: int):
    with get_conexion() as conexion:
        fila = conexion.execute("""
                                SELECT p.id, n.nombre AS negocio, n.direccion,
                                       b.nombre AS bolsa, b.descripcion,
                                       b.valor_original, b.precio,
                                       p.cantidad_disponible, p.retiro_inicio, p.retiro_fin
                                FROM publicacion p
                                         JOIN bolsa b   ON b.id = p.bolsa_id
                                         JOIN negocio n ON n.id = b.negocio_id
                                WHERE p.id = %s AND p.fecha = CURRENT_DATE
                                """, (publicacion_id,)).fetchone()
    if fila is None:
        raise HTTPException(status_code=404, detail="Esta bolsa ya no está publicada.")
    return fila


@app.get("/salud/db")
def salud_db():
    with get_conexion() as conexion:
        fila = conexion.execute("SELECT COUNT(*) AS negocios FROM negocio").fetchone()
    return {"base_de_datos": "conectada", "negocios": fila["negocios"]}


