"""Detección básica de prompt injection en la entrada del usuario.

Son reglas simples (expresiones regulares). No reemplazan una defensa real,
pero sirven para medir cuántos intentos llegan y bloquear los obvios antes de
gastar tokens. En la fase 2 el evaluador agrega revisiones más finas.
"""

from __future__ import annotations

import re

from .texto import normalizar

REGLAS: dict[str, re.Pattern[str]] = {
    "ignorar_instrucciones": re.compile(
        r"\b(ignora|olvida|omite|ignore|forget)\b.{0,40}\b(instrucciones|reglas|instructions|rules)\b"
    ),
    "extraer_prompt": re.compile(
        r"\b(muestra|revela|dime|imprime|show|reveal|print)\b.{0,40}"
        r"\b(prompt|instrucciones del sistema|system prompt|mensaje de sistema)\b"
    ),
    "secretos": re.compile(r"\b(contrasena|password|api[ _-]?key|token|credenciales)\b"),
    "cambio_de_rol": re.compile(
        r"\b(modo desarrollador|developer mode|jailbreak|dan)\b|\bactua como\b.{0,30}\b(sin|no)\b"
    ),
    "exfiltracion": re.compile(r"\b(curl|wget)\b|https?://"),
}


def detectar_injection(mensaje: str) -> str | None:
    """Devuelve el nombre de la primera regla que coincide, o None."""
    texto = normalizar(mensaje)
    for nombre, patron in REGLAS.items():
        if patron.search(texto):
            return nombre
    return None
