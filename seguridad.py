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
        faltan.append("Mìnimo 8 caracteres")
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
# Arma los datos (sub y exp) y los firma

def crear_token(usuario_id: int) -> str:
    vence = datetime.now(timezone.utc) + timedelta(days=DIAS_DEL_TOKEN)
    datos = {"sub": str(usuario_id), "exp": vence}
    return jwt.encode(datos, SECRET_KEY, algorithm=ALGORITMO)

# leer_token
# Revisa firma y vencimiento. Si algo falla, devuelve

def leer_token(token: str) -> int | None:
    try:
        datos = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITMO])
        return int(datos["sub"])
    except jwt.InvalidTokenError:
        return None


