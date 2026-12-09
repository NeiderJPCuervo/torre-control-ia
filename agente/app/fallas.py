"""Inyección de fallas controlada (chaos engineering a pequeña escala).

Con FALLA_HERRAMIENTA=0.3 el 30 % de las llamadas a herramientas falla; con
FALLA_LLM=0.1 el 10 % de las llamadas al modelo falla. Sirve para ver cómo
reaccionan los dashboards, las alertas y el SLO sin romper nada de verdad.
"""

from __future__ import annotations

import random


class FallaInyectada(Exception):
    """Falla provocada a propósito por la configuración."""


class Fallas:
    def __init__(self, herramienta: float, llm: float, azar: random.Random) -> None:
        self.herramienta = herramienta
        self.llm = llm
        self._azar = azar

    def tal_vez_fallar_herramienta(self, nombre: str) -> None:
        if self.herramienta and self._azar.random() < self.herramienta:
            raise FallaInyectada(f"falla inyectada en la herramienta {nombre}")

    def tal_vez_fallar_llm(self) -> None:
        if self.llm and self._azar.random() < self.llm:
            raise FallaInyectada("falla inyectada en el modelo (simula un 529 Overloaded)")
