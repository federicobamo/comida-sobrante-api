import hashlib
import os
import secrets

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field

from auth import usuario_actual
from correo import enviar_enlace_confirmacion
from db import get_conexion
from seguridad import crear_token, hashear_contrasena, revisar_contrasena, verificar_contrasena

router = APIRouter(prefix="/cuenta", tags=["cuenta"])

# Dirección de la API que va en el enlace del correo. En producción será la del servidor.
API_PUBLICA = os.environ.get("API_PUBLICA", "http://localhost:8000")
HORAS_DEL_ENLACE = 24

# Sube la versión de sesión: todos los tokens con la versión anterior dejan de servir
CERRAR_SESIONES = """
                  UPDATE usuario SET version_sesion = version_sesion + 1
                  WHERE id = %s
                      RETURNING version_sesion \
                  """


class DatosEntrada(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    nombre: str = Field(min_length=2, max_length=100)
    telefono: str | None = Field(default=None, pattern=r"^\d{8}$")


class CambioContrasena(BaseModel):
    actual: str
    nueva: str


def hash_del_enlace(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@router.put("/datos")
def guardar_datos(datos: DatosEntrada, usuario: dict = Depends(usuario_actual)):
    with get_conexion() as conexion:
        actualizado = conexion.execute(
            """
            UPDATE usuario SET nombre = %s, telefono = %s
            WHERE id = %s
                RETURNING id, nombre, email, telefono
            """,
            (datos.nombre, datos.telefono, usuario["id"]),
        ).fetchone()
    return actualizado


@router.post("/contrasena")
def cambiar_contrasena(datos: CambioContrasena, usuario: dict = Depends(usuario_actual)):
    faltan = revisar_contrasena(datos.nueva)
    if faltan:
        raise HTTPException(status_code=400, detail="La contraseña nueva necesita: " + ", ".join(faltan) + ".")

    with get_conexion() as conexion:
        fila = conexion.execute(
            "SELECT password_hash FROM usuario WHERE id = %s",
            (usuario["id"],),
        ).fetchone()
        if not verificar_contrasena(datos.actual, fila["password_hash"]):
            raise HTTPException(status_code=400, detail="La contraseña actual no es correcta.")
        if verificar_contrasena(datos.nueva, fila["password_hash"]):
            raise HTTPException(status_code=400, detail="La nueva tiene que ser distinta a la actual.")

        conexion.execute(
            "UPDATE usuario SET password_hash = %s WHERE id = %s",
            (hashear_contrasena(datos.nueva), usuario["id"]),
        )
        fila = conexion.execute(CERRAR_SESIONES, (usuario["id"],)).fetchone()

    # Un token nuevo, con la versión nueva, para este teléfono: los demás quedan afuera
    return {"token": crear_token(usuario["id"], fila["version_sesion"])}


@router.post("/cerrar-sesiones")
def cerrar_sesiones(usuario: dict = Depends(usuario_actual)):
    with get_conexion() as conexion:
        fila = conexion.execute(CERRAR_SESIONES, (usuario["id"],)).fetchone()
    return {"token": crear_token(usuario["id"], fila["version_sesion"])}


@router.post("/confirmar-correo", status_code=202)
def pedir_confirmacion(usuario: dict = Depends(usuario_actual)):
    if usuario["correo_confirmado"]:
        raise HTTPException(status_code=409, detail="Tu correo ya está confirmado.")

    token = secrets.token_urlsafe(32)
    with get_conexion() as conexion:
        reciente = conexion.execute(
            """
            SELECT 1 FROM confirmacion_correo
            WHERE usuario_id = %s AND creado_en > now() - interval '60 seconds'
            """,
            (usuario["id"],),
        ).fetchone()
        if reciente is not None:
            raise HTTPException(status_code=429, detail="Ya te mandamos un enlace. Esperá un minuto para pedir otro.")

        conexion.execute(
            """
            INSERT INTO confirmacion_correo (usuario_id, token_hash, expira_en)
            VALUES (%s, %s, now() + make_interval(hours => %s))
                ON CONFLICT (usuario_id) DO UPDATE
                                                SET token_hash = EXCLUDED.token_hash,
                                                expira_en = EXCLUDED.expira_en,
                                                creado_en = now()
            """,
            (usuario["id"], hash_del_enlace(token), HORAS_DEL_ENLACE),
        )

    enviar_enlace_confirmacion(usuario["email"], f"{API_PUBLICA}/cuenta/confirmar-correo?token={token}")
    return {"mensaje": "Te mandamos un enlace a " + usuario["email"] + "."}


PAGINA = """<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Filo</title>
<style>
body {{ margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center;
       font-family: system-ui, sans-serif; background: #FBFAF7; color: #141414; padding: 24px; }}
main {{ max-width: 420px; text-align: center; }}
h1 {{ color: #C8201A; }}
</style></head>
<body><main><h1>{titulo}</h1><p>{texto}</p></main></body></html>"""


# Esta la abre el navegador desde el correo: no lleva token de sesión, y responde una página
@router.get("/confirmar-correo", response_class=HTMLResponse)
def confirmar_correo(token: str = Query(min_length=20, max_length=100)):
    with get_conexion() as conexion:
        fila = conexion.execute(
            """
            DELETE FROM confirmacion_correo
            WHERE token_hash = %s AND expira_en > now()
                RETURNING usuario_id
            """,
            (hash_del_enlace(token),),
        ).fetchone()
        if fila is not None:
            conexion.execute(
                "UPDATE usuario SET correo_confirmado_en = now() WHERE id = %s",
                (fila["usuario_id"],),
            )

    if fila is None:
        pagina = PAGINA.format(titulo="Este enlace ya no sirve", texto="Venció o ya lo usaste. Pedí otro desde Perfil, en la app.")
        return HTMLResponse(pagina, status_code=400)
    return PAGINA.format(titulo="¡Correo confirmado!", texto="Listo. Ya podés volver a la app de Filo.")
