"""Utilidades de texto en español."""

from __future__ import annotations

import math
import re
import unicodedata

_PALABRAS = re.compile(r"[a-z0-9]+")


def normalizar(texto: str) -> str:
    """Minúsculas y sin tildes: 'Pintura Blánca' -> 'pintura blanca'."""
    descompuesto = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in descompuesto if not unicodedata.combining(c))


def palabras(texto: str) -> list[str]:
    return _PALABRAS.findall(normalizar(texto))


def raiz(palabra: str) -> str:
    """Raíz muy simple para buscar en español: sin plural ni género.

    "blancas", "blanca" y "blanco" quedan en "blanc"; "brocas" y "broca" en "broc".
    Las palabras de 4 letras o menos no cambian ("tubo", "pvc").
    """
    for final in ("s", "a", "o", "e"):
        if len(palabra) > 4 and palabra.endswith(final):
            palabra = palabra[:-1]
            if final != "s":
                break
    return palabra


def estimar_tokens(texto: str) -> int:
    """Aproximación usada por el simulador: ~4 caracteres por token."""
    return max(1, math.ceil(len(texto) / 4))


def pesos(valor: float) -> str:
    """Formato de pesos colombianos: 14500 -> '$14.500'."""
    return "$" + f"{valor:,.0f}".replace(",", ".")
