import hashlib
import hmac
import re
import secrets

import bcrypt
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from correo import enviar_codigo
from db import get_conexion

router = APIRouter(prefix="/auth/recuperar", tags=["recuperar contraseña"])

MINUTOS_DE_VIDA = 10
MAX_INTENTOS = 5
ESPERA_SEGUNDOS = 60

MENSAJE_ENVIADO = "Si ese correo tiene una cuenta, te enviamos un código. Revisá tu correo."


class PedidoCodigo(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    email: str = Field(min_length=3, max_length=250)


class RevisionCodigo(PedidoCodigo):
    codigo: str = Field(pattern=r"^\d{6}$")


class NuevaContrasena(RevisionCodigo):
    contrasena: str = Field(min_length=8, max_length=100)


def cifrar_codigo(usuario_id: int, codigo: str) -> str:
    return hashlib.sha256(f"{usuario_id}:{codigo}".encode("utf-8")).hexdigest()


@router.post("")
def pedir_codigo(datos: PedidoCodigo):
    email = datos.email.lower()
    codigo = None

    with get_conexion() as conexion:
        usuario = conexion.execute(
            "SELECT id FROM usuario WHERE lower(email) = %s",
            (email,),
        ).fetchone()

        if usuario is not None:
            reciente = conexion.execute(
                """
                SELECT 1 FROM codigo_recuperacion
                WHERE usuario_id = %s
                  AND usado_en IS NULL
                  AND creado_en > now() - make_interval(secs => %s)
                """,
                (usuario["id"], ESPERA_SEGUNDOS),
            ).fetchone()

            if reciente is None:
                conexion.execute(
                    """
                    UPDATE codigo_recuperacion SET usado_en = now()
                    WHERE usuario_id = %s AND usado_en IS NULL
                    """,
                    (usuario["id"],),
                )
                codigo = f"{secrets.randbelow(1_000_000):06d}"
                conexion.execute(
                    """
                    INSERT INTO codigo_recuperacion (usuario_id, codigo_hash, expira_en)
                    VALUES (%s, %s, now() + make_interval(mins => %s))
                    """,
                    (usuario["id"], cifrar_codigo(usuario["id"], codigo), MINUTOS_DE_VIDA),
                )

    if codigo is not None:
        enviar_codigo(email, codigo)

    # Misma respuesta siempre: nadie puede averiguar qué correos tienen cuenta.
    return {"mensaje": MENSAJE_ENVIADO}


def revisar_codigo(conexion, datos: RevisionCodigo):
    """Devuelve (fila, problema). Si el código está mal, suma un intento."""
    fila = conexion.execute(
        """
        SELECT c.id, c.usuario_id, c.codigo_hash, c.intentos
        FROM codigo_recuperacion c
                 JOIN usuario u ON u.id = c.usuario_id
        WHERE lower(u.email) = %s
          AND c.usado_en IS NULL
          AND c.expira_en > now()
        ORDER BY c.creado_en DESC
            LIMIT 1
        FOR UPDATE OF c
        """,
        (datos.email.lower(),),
    ).fetchone()

    if fila is None or fila["intentos"] >= MAX_INTENTOS:
        return None, "El código venció o ya no sirve. Pedí uno nuevo."

    esperado = cifrar_codigo(fila["usuario_id"], datos.codigo)
    if not hmac.compare_digest(esperado, fila["codigo_hash"]):
        conexion.execute(
            "UPDATE codigo_recuperacion SET intentos = intentos + 1 WHERE id = %s",
            (fila["id"],),
        )
        quedan = MAX_INTENTOS - fila["intentos"] - 1
        if quedan == 0:
            return None, "Te equivocaste demasiadas veces. Pedí un código nuevo."
        palabra = "intento" if quedan == 1 else "intentos"
        return None, f"El código no es correcto. Te quedan {quedan} {palabra}."

    return fila, None


@router.post("/verificar")
def verificar_codigo(datos: RevisionCodigo):
    with get_conexion() as conexion:
        fila, problema = revisar_codigo(conexion, datos)

    # El raise va afuera del with: así el intento sumado sí se guarda.
    if problema is not None:
        raise HTTPException(status_code=400, detail=problema)
    return {"valido": True}


def revisar_reglas(contrasena: str):
    # Las mismas reglas de utils/contrasena.ts en la app
    if not re.search(r"[0-9]", contrasena):
        raise HTTPException(status_code=400, detail="La contraseña necesita al menos un número.")
    if not re.search(r"[A-Z]", contrasena):
        raise HTTPException(status_code=400, detail="La contraseña necesita una letra mayúscula.")


def es_la_misma(contrasena: str, hash_guardado: str) -> bool:
    try:
        return bcrypt.checkpw(contrasena.encode("utf-8"), hash_guardado.encode("utf-8"))
    except ValueError:
        # Un hash que no es de bcrypt (por ejemplo, uno escrito a mano en psql)
        return False


@router.post("/cambiar")
def cambiar_contrasena(datos: NuevaContrasena):
    revisar_reglas(datos.contrasena)

    with get_conexion() as conexion:
        fila, problema = revisar_codigo(conexion, datos)

        if problema is None:
            actual = conexion.execute(
                "SELECT password_hash FROM usuario WHERE id = %s",
                (fila["usuario_id"],),
            ).fetchone()
            if es_la_misma(datos.contrasena, actual["password_hash"]):
                problema = "Tiene que ser distinta a la anterior."

        if problema is None:
            nuevo_hash = bcrypt.hashpw(datos.contrasena.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
            conexion.execute(
                "UPDATE usuario SET password_hash = %s WHERE id = %s",
                (nuevo_hash, fila["usuario_id"]),
            )
            conexion.execute(
                "UPDATE codigo_recuperacion SET usado_en = now() WHERE id = %s",
                (fila["id"],),
            )

    if problema is not None:
        raise HTTPException(status_code=400, detail=problema)
    return {"mensaje": "Listo. Ya podés iniciar sesión con tu contraseña nueva."}
