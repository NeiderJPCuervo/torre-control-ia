"""Opera las alertas desde la terminal. Solo usa la biblioteca estándar de Python.

    python3 scripts/alertas.py estado          estado de cada regla y últimas notificaciones
    python3 scripts/alertas.py probar          envía una notificación de prueba por el contact point
    python3 scripts/alertas.py telegram-chat   muestra el chat_id de quienes le escribieron a tu bot

Los atajos del Makefile son make alertas, make alerta-prueba y make telegram-chat.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

GRAFANA = os.environ.get("GRAFANA_URL", "http://127.0.0.1:3000")
RECEPTOR = f"http://127.0.0.1:{os.environ.get('RECEPTOR_PUERTO', '8020')}"
RECEPTORES_API = f"{GRAFANA}/apis/notifications.alerting.grafana.app/v1beta1/namespaces/default/receivers"
CONTACT_POINT = "torre-alertas"
RAIZ = Path(__file__).resolve().parent.parent


def pedir(url: str, cuerpo: dict | None = None) -> object:
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    solicitud = urllib.request.Request(url, data=datos, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(solicitud, timeout=15) as respuesta:
        return json.load(respuesta)


def estado(_: argparse.Namespace) -> int:
    reglas = pedir(f"{GRAFANA}/api/prometheus/grafana/api/v1/rules")
    print(f"{'REGLA':32} {'ESTADO':10} SALUD")
    for grupo in reglas["data"]["groups"]:
        for regla in grupo["rules"]:
            print(f"{regla['name']:32} {regla['state']:10} {regla['health']}")
            for alerta in regla.get("alerts") or []:
                if alerta.get("state", "").startswith(("Alerting", "Pending")):
                    # La descripción ya trae el valor medido (ver las anotaciones en reglas.yaml).
                    print(f"  ↳ {alerta.get('annotations', {}).get('description', '')}")
            if regla.get("lastError"):
                print(f"  error: {regla['lastError']}")
    print("\nEstados: inactive = todo bien; pending = se cumple la condición pero aún no pasa el 'for';")
    print("firing = notificada. 'make calma' quita las fallas y las alertas se resuelven solas.\n")
    try:
        recibidas = pedir(f"{RECEPTOR}/alertas")
    except urllib.error.URLError:
        print("El receptor local no responde (¿está arriba? docker compose up -d receptor-alertas).")
        return 0
    print(f"Últimas notificaciones en el receptor local ({len(recibidas)} en total):")
    for notificacion in recibidas[-5:]:
        print(f"  {notificacion.get('title', '')}")
    return 0


def probar(args: argparse.Namespace) -> int:
    receptores = pedir(RECEPTORES_API)["items"]
    contacto = next((r for r in receptores if r["spec"]["title"] == CONTACT_POINT), None)
    if contacto is None:
        print(f"No existe el contact point {CONTACT_POINT}: ¿Grafana cargó observabilidad/grafana/alertas/?")
        return 1
    alerta = {
        "labels": {"alertname": "Prueba de notificación", "severidad": "prueba"},
        "annotations": {
            "summary": "Esto es una prueba: el camino Grafana → contact point funciona.",
            "description": args.nota,
            "runbook_url": "https://github.com/NeiderJPCuervo/torre-control-ia/tree/main/docs/runbooks",
        },
    }
    fallas = 0
    for integracion in contacto["spec"]["integrations"]:
        # Grafana completa los campos secretos (como el token del bot) con lo que tiene guardado.
        url = f"{RECEPTORES_API}/{contacto['metadata']['name']}/test"
        resultado = pedir(url, {"integration": integracion, "alert": alerta})
        ok = resultado.get("status") == "success"
        fallas += not ok
        detalle = "" if ok else f": {resultado.get('error', resultado)}"
        print(f"{'✔' if ok else '✘'} {integracion['type']:9} ({integracion['uid']}){detalle}")
    return 1 if fallas else 0


def leer_token() -> str | None:
    """TELEGRAM_BOT_TOKEN del entorno o del .env del proyecto (nunca se imprime)."""
    if token := os.environ.get("TELEGRAM_BOT_TOKEN"):
        return token
    env = RAIZ / ".env"
    if env.exists():
        for linea in env.read_text().splitlines():
            clave, _, valor = linea.partition("=")
            if clave.strip() == "TELEGRAM_BOT_TOKEN" and valor.strip():
                return valor.strip().strip("'\"")
    return None


def telegram_chat(_: argparse.Namespace) -> int:
    token = leer_token()
    if not token:
        print("Falta TELEGRAM_BOT_TOKEN en .env (cópialo de .env.ejemplo y pega el token de @BotFather).")
        return 1
    try:
        respuesta = pedir(f"https://api.telegram.org/bot{token}/getUpdates")
    except urllib.error.HTTPError as error:
        print(f"Telegram respondió {error.code}: revisa que el token esté completo y vigente.")
        return 1
    chats = {}
    for actualizacion in respuesta.get("result", []):
        mensaje = actualizacion.get("message") or actualizacion.get("channel_post") or {}
        if chat := mensaje.get("chat"):
            chats[chat["id"]] = chat
    if not chats:
        print("No hay mensajes todavía. Abre tu bot en Telegram, envíale /start y vuelve a correr esto.")
        return 1
    print("Copia el id que corresponda a TELEGRAM_CHAT_ID en tu .env:")
    for chat in chats.values():
        nombre = chat.get("title") or " ".join(filter(None, [chat.get("first_name"), chat.get("last_name")]))
        print(f"  {chat['id']:>16}  {chat['type']:10} {nombre}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="comando", required=True)
    sub.add_parser("estado", help="estado de las reglas y últimas notificaciones").set_defaults(funcion=estado)
    prueba = sub.add_parser("probar", help="envía una notificación de prueba")
    prueba.add_argument("--nota", default="Enviada con make alerta-prueba.", help="texto de la descripción")
    prueba.set_defaults(funcion=probar)
    sub.add_parser("telegram-chat", help="muestra tu chat_id de Telegram").set_defaults(funcion=telegram_chat)
    args = parser.parse_args()
    try:
        return args.funcion(args)
    except urllib.error.URLError as error:
        print(f"No pude conectar: {error.reason}. ¿Está arriba el stack? (make arriba)")
        return 1


if __name__ == "__main__":
    sys.exit(main())
