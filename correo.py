import json
import os
import urllib.request

REMITENTE = os.environ.get("CORREO_REMITENTE", "Filo <onboarding@resend.dev>")


def mandar_correo(email: str, asunto: str, texto: str, en_la_terminal: str):
    clave = os.environ.get("RESEND_API_KEY")

    if not clave:
        # Modo de prueba: sin clave, lo importante sale en la terminal de la API.
        print(f"\n[CORREO DE PRUEBA] Para: {email} · {en_la_terminal}\n", flush=True)
        return

    datos = {"from": REMITENTE, "to": [email], "subject": asunto, "text": texto}
    pedido = urllib.request.Request(
        "https://api.resend.com/emails",
        data=json.dumps(datos).encode("utf-8"),
        headers={"Authorization": f"Bearer {clave}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        urllib.request.urlopen(pedido, timeout=10)
    except Exception as error:
        # Nunca le contamos al cliente si falló: solo queda en la terminal.
        print(f"[CORREO] No se pudo enviar a {email}: {error}", flush=True)


def enviar_codigo(email: str, codigo: str):
    mandar_correo(
        email,
        f"Tu código de Filo: {codigo}",
        f"Tu código para cambiar la contraseña es {codigo}.\n"
        "Vence en 10 minutos. Si no lo pediste, ignorá este correo.",
        f"Código: {codigo}",
    )


def enviar_enlace_confirmacion(email: str, enlace: str):
    mandar_correo(
        email,
        "Confirmá tu correo en Filo",
        f"Tocá este enlace para confirmar tu correo:\n{enlace}\n\n"
        "Vence en 24 horas. Si no creaste una cuenta en Filo, ignorá este correo.",
        f"Enlace: {enlace}",
    )
