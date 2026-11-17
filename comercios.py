from fastapi import APIRouter, HTTPException
from pydantic import BaseModel


class Comercio(BaseModel):
    id: int
    nombre: str
    categoria: str
    precio_original: int
    precio_rescate: int
    retiro: str
    bolsas_disponibles: int


comercios = [
    Comercio(id=1, nombre="Soda Marie", categoria="Sodas", precio_original=9000,
             precio_rescate=2900, retiro="5:00 – 6:30 p.m.", bolsas_disponibles=3),
    Comercio(id=2, nombre="Panadería La Espiga", categoria="Panadería", precio_original=6000,
             precio_rescate=2000, retiro="6:00 – 7:00 p.m.", bolsas_disponibles=0),
    Comercio(id=3, nombre="Pizza Don Tito", categoria="Pizza", precio_original=12000,
             precio_rescate=4500, retiro="9:00 – 10:00 p.m.", bolsas_disponibles=5),
]

router = APIRouter(prefix="/comercios", tags=["Comercios"])


@router.get("/", response_model=list[Comercio])
def listar_comercios(categoria: str | None = None, solo_disponibles: bool = False):
    resultado = comercios
    if categoria:
        resultado = [c for c in resultado if c.categoria.lower() == categoria.lower()]
    if solo_disponibles:
        resultado = [c for c in resultado if c.bolsas_disponibles > 0]
    return resultado


@router.get("/{comercio_id}", response_model=Comercio)
def obtener_comercio(comercio_id: int):
    for comercio in comercios:
        if comercio.id == comercio_id:
            return comercio
    raise HTTPException(status_code=404, detail="Comercio no encontrado")


