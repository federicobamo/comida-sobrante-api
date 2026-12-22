from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from auth import router as auth_router
from comercios import router as comercios_router
from cuenta import router as cuenta_router
from db import get_conexion
from favoritos import router as favoritos_router
from mi_negocio import router as mi_negocio_router
from publicaciones import router as publicaciones_router
from recuperacion import router as recuperacion_router
from reservas import router as reservas_router

app = FastAPI(title="Comida Sobrante API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8081", "http://127.0.0.1:8081"],
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["*"],
)

app.include_router(comercios_router)
app.include_router(auth_router)
app.include_router(reservas_router)
app.include_router(mi_negocio_router)
app.include_router(favoritos_router)
app.include_router(recuperacion_router)
app.include_router(publicaciones_router)
app.include_router(cuenta_router)


@app.get("/")
def inicio():
    return {"mensaje": "¡La API de comida sobrante está funcionando!"}


@app.get("/salud/db")
def salud_db():
    with get_conexion() as conexion:
        fila = conexion.execute("SELECT COUNT(*) AS negocios FROM negocio").fetchone()
    return {"base_de_datos": "conectada", "negocios": fila["negocios"]}
