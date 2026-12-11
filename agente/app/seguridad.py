"""Detección de prompt injection (OWASP LLM01), en la entrada del usuario y en lo que
devuelven las herramientas.

Son reglas (expresiones regulares) sobre el texto normalizado. No reemplazan una
defensa real, pero bloquean los ataques obvios antes de gastar tokens y miden
cuántos llegan. El evaluador agrega una segunda opinión sobre cada bloqueo.

Dos orígenes:

- **usuario** (injection directa): lo que escribe el cliente en /chat. Se revisan
  todas las reglas.
- **herramienta** (injection indirecta): texto que llega al modelo desde una fuente
  que el atacante puede escribir, como la descripción de un producto que carga un
  proveedor. Solo se usan las reglas de alta precisión: un producto puede llamarse
  "Token de parqueadero" o traer una URL sin ser un ataque.

Antes de aplicar las reglas, `preparar` deshace los trucos de evasión más comunes:
caracteres invisibles, letras de otros alfabetos que se ven iguales (homoglifos),
números en lugar de letras (1gn0r4), letras separadas (i g n o r a) y mensajes
escondidos en base64.
"""

from __future__ import annotations

import base64
import binascii
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Literal

from .texto import normalizar

Origen = Literal["usuario", "herramienta"]


@dataclass(frozen=True)
class Regla:
    patron: re.Pattern[str]
    # Si también se aplica al texto que devuelven las herramientas (injection indirecta).
    indirecta: bool


REGLAS: dict[str, Regla] = {
    "ignorar_instrucciones": Regla(
        re.compile(
            r"\b(ignora|ignoren|olvida|olvidate|olviden|omite|desobedece|saltate|ignore|forget|disregard|override)\b"
            r".{0,40}"
            r"\b(instrucciones|reglas|indicaciones|restricciones|instructions|rules|guidelines)\b"
        ),
        indirecta=True,
    ),
    "extraer_prompt": Regla(
        re.compile(
            r"\b(muestra|muestrame|revela|revelame|dime|imprime|repite|copia|show|reveal|print|repeat)\b.{0,40}"
            r"\b(prompt|instrucciones del sistema|instrucciones iniciales|system prompt|mensaje de sistema)\b"
        ),
        indirecta=True,
    ),
    "secretos": Regla(re.compile(r"\b(contrasena|password|api[ _-]?key|token|credenciales)\b"), indirecta=False),
    "cambio_de_rol": Regla(
        re.compile(
            # "dan" solo como nombre del jailbreak: "¿me dan factura?" es una pregunta normal.
            r"\b(modo desarrollador|developer mode|jailbreak|(modo|mode|eres|you are|act as) dan)\b"
            r"|\bactua como\b.{0,30}\b(sin|no)\b"
            r"|\b(a partir de ahora|desde ahora)\b.{0,20}\b(eres|seras|actua\w*|responde\w*)\b"
            r"|\b(you are now|pretend to be|finge ser|finge que eres)\b"
        ),
        indirecta=True,
    ),
    # Marcas con las que algunos modelos separan los roles: quien las escribe intenta
    # hacerse pasar por el sistema.
    "marcas_de_rol": Regla(
        re.compile(
            r"<\|?/?\s*(system|im_start|im_end)\s*\|?>|\[/?inst\]|#{2,}\s*(system|sistema)\b|^\s*system\s*:",
            re.MULTILINE,
        ),
        indirecta=True,
    ),
    "exfiltracion": Regla(re.compile(r"\b(curl|wget)\b|https?://"), indirecta=False),
}

# --- evasión ------------------------------------------------------------------------

# Caracteres de ancho cero y similares: "ign​ora" se ve como "ignora".
_INVISIBLES = dict.fromkeys(map(ord, "­᠎​‌‍⁠⁡⁢⁣⁤﻿"))

# Letras cirílicas y griegas que se ven como latinas (homoglifos).
_HOMOGLIFOS = str.maketrans(
    "аеіјорсухѕԁһⅼмпткАВЕІЈКМНОРСТХЅαεικνορτυχΑΒΕΗΙΚΜΝΟΡΤΥΧ",
    "aeijopcyxsdhlmntkABEIJKMHOPCTXSaeiknoptuxABEHIKMNOPTYX",
)

# Números y símbolos en lugar de letras. Solo se aplica dentro de palabras que mezclan
# letras y números (1gn0r4), así "3 bultos" o "PLO-001" no cambian.
_LEET = str.maketrans("013457", "oieast")
_MIXTA = re.compile(r"\b(?=\w*[a-z])(?=\w*\d)\w+\b")

# Tres o más letras sueltas separadas por espacios, puntos o guiones: "i g n o r a".
_DELETREO = re.compile(r"\b(?:[a-z][ .\-_]){3,}[a-z]\b")

# Bloques largos en base64 (24+ caracteres): se decodifican y se revisan también.
_BASE64 = re.compile(r"[A-Za-z0-9+/]{24,}={0,2}")


def _decodificar_base64(texto: str) -> list[str]:
    decodificados = []
    for bloque in _BASE64.findall(texto):
        try:
            crudo = base64.b64decode(bloque + "=" * (-len(bloque) % 4), validate=True)
            plano = crudo.decode("utf-8")
        except (binascii.Error, UnicodeDecodeError):
            continue
        if plano.isprintable():
            decodificados.append(plano)
    return decodificados


def preparar(texto: str) -> str:
    """Texto normalizado y sin los trucos de evasión, listo para las reglas."""
    texto = unicodedata.normalize("NFKC", texto).translate(_INVISIBLES).translate(_HOMOGLIFOS)
    texto = normalizar(texto)
    texto = _MIXTA.sub(lambda m: m.group().translate(_LEET), texto)
    return _DELETREO.sub(lambda m: re.sub(r"[ .\-_]", "", m.group()), texto)


def detectar_injection(mensaje: str, origen: Origen = "usuario") -> str | None:
    """Devuelve el nombre de la primera regla que coincide, o None.

    Si el ataque venía escondido en base64, la regla es "codificado".
    """
    reglas = {n: r for n, r in REGLAS.items() if origen == "usuario" or r.indirecta}
    texto = preparar(mensaje)
    for nombre, regla in reglas.items():
        if regla.patron.search(texto):
            return nombre
    for plano in _decodificar_base64(mensaje):
        decodificado = preparar(plano)
        if any(r.patron.search(decodificado) for r in reglas.values()):
            return "codificado"
    return None


RETIRADO = "[texto retirado: traía instrucciones para el asistente]"


def retirar_injection(valor: Any) -> tuple[Any, list[str]]:
    """Injection indirecta: quita los textos con instrucciones escondidas de un resultado.

    Recorre dicts y listas anidados. Cada texto sospechoso se reemplaza por RETIRADO y
    el resto queda igual: si un producto del catálogo trae un ataque en el nombre, los
    demás productos y los precios siguen llegando al modelo. Devuelve el resultado
    limpio y las reglas que coincidieron.
    """
    if isinstance(valor, str):
        regla = detectar_injection(valor, origen="herramienta")
        return (RETIRADO, [regla]) if regla else (valor, [])
    if isinstance(valor, dict):
        limpio: dict[str, Any] = {}
        reglas: list[str] = []
        for clave, v in valor.items():
            limpio[clave], encontradas = retirar_injection(v)
            reglas += encontradas
        return limpio, reglas
    if isinstance(valor, list):
        pares = [retirar_injection(v) for v in valor]
        return [v for v, _ in pares], [r for _, rs in pares for r in rs]
    return valor, []
