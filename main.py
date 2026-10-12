from fastapi import FastAPI

from db import get_conexion

app = FastAPI(title="Comida Sobrante API")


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