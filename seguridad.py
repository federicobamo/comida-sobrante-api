import os
import re
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from dotenv import load_dotenv

load_dotenv()

SECRET_KEY = os.environ["SECRET_KEY"]
ALGORITMO = "HS256"
DIAS_DEL_TOKEN = 7

def revisar_contrasena(contrasena: str) -> list[str]:
    faltan = []
    if len(contrasena) < 8:
        faltan.append("Mínimo 8 caracteres")
    if not re.search("[0-9]", contrasena):
        faltan.append("Al menos un número")
    if not re.search("[A-Z]", contrasena):
        faltan.append("Una letra mayúscula")
    if len(contrasena.encode()) > 72:
        faltan.append("Máximo 72 caracteres")
    return faltan

def hashear_contrasena(contrasena: str) -> str:
    sal = bcrypt.gensalt()
    return bcrypt.hashpw(contrasena.encode(), sal).decode()

def verificar_contrasena(contrasena: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(contrasena.encode(), password_hash.encode())
    except ValueError:
        return False

# crear_token
# Arma los datos (sub, ver y exp) y los firma. ver = la versión de sesión del usuario.

def crear_token(usuario_id: int, version: int = 0) -> str:
    vence = datetime.now(timezone.utc) + timedelta(days=DIAS_DEL_TOKEN)
    datos = {"sub": str(usuario_id), "ver": version, "exp": vence}
    return jwt.encode(datos, SECRET_KEY, algorithm=ALGORITMO)

# leer_token
# Revisa firma y vencimiento. Si algo falla, devuelve None.
# Si está bien, devuelve el usuario y la versión (0 en los tokens viejos, que no la traen).

def leer_token(token: str) -> dict | None:
    try:
        datos = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITMO])
    except jwt.InvalidTokenError:
        return None
    return {"usuario_id": int(datos["sub"]), "version": datos.get("ver", 0)}


