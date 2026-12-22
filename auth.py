from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, EmailStr

from db import get_conexion
from seguridad import (crear_token, hashear_contrasena, leer_token,
                       revisar_contrasena, verificar_contrasena)

router = APIRouter(prefix="/auth", tags=["auth"])
bearer = HTTPBearer(auto_error=False)


class RegistroEntrada(BaseModel):
    email: EmailStr
    contrasena: str
    nombre: str | None = None


class LoginEntrada(BaseModel):
    email: EmailStr
    contrasena: str


@router.post("/registro", status_code=201)
def registro(datos: RegistroEntrada):
    faltan = revisar_contrasena(datos.contrasena)
    if faltan:
        raise HTTPException(status_code=400, detail="La contraseña necesita: " + ", ".join(faltan) + ".")

    email = datos.email.lower()
    nombre = datos.nombre or email.split("@")[0]
    password_hash = hashear_contrasena(datos.contrasena)

    try:
        with get_conexion() as conexion:
            usuario = conexion.execute(
                """
                INSERT INTO usuario (nombre, email, password_hash)
                VALUES (%s, %s, %s)
                    RETURNING id, nombre, email
                """,
                (nombre, email, password_hash),
            ).fetchone()
    except UniqueViolation:
        raise HTTPException(status_code=409, detail="Ya existe una cuenta con ese correo.")

    return {"token": crear_token(usuario["id"]), "usuario": usuario}


@router.post("/login")
def login(datos: LoginEntrada):
    with get_conexion() as conexion:
        usuario = conexion.execute(
            "SELECT id, nombre, email, password_hash, version_sesion FROM usuario WHERE email = %s",
            (datos.email.lower(),),
        ).fetchone()

    if usuario is None or not verificar_contrasena(datos.contrasena, usuario["password_hash"]):
        raise HTTPException(status_code=401, detail="Correo o contraseña incorrectos.")

    del usuario["password_hash"]
    version = usuario.pop("version_sesion")
    return {"token": crear_token(usuario["id"], version), "usuario": usuario}


def usuario_actual(credenciales: HTTPAuthorizationCredentials | None = Depends(bearer)):
    if credenciales is None:
        raise HTTPException(status_code=401, detail="Falta el token.")

    token = leer_token(credenciales.credentials)
    if token is None:
        raise HTTPException(status_code=401, detail="El token no es válido o ya venció.")

    with get_conexion() as conexion:
        usuario = conexion.execute(
            """
            SELECT id, nombre, email, telefono,
                   correo_confirmado_en IS NOT NULL AS correo_confirmado,
                   version_sesion
            FROM usuario
            WHERE id = %s
            """,
            (token["usuario_id"],),
        ).fetchone()

    if usuario is None:
        raise HTTPException(status_code=401, detail="La cuenta ya no existe.")

    # Si se cerraron las sesiones después de crear este token, su versión quedó vieja
    if token["version"] != usuario.pop("version_sesion"):
        raise HTTPException(status_code=401, detail="Tu sesión se cerró. Iniciá sesión de nuevo.")
    return usuario


@router.get("/yo")
def yo(usuario: dict = Depends(usuario_actual)):
    return usuario

