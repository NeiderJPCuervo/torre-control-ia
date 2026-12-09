"""Cálculo de costos por tokens (FinOps de IA)."""

from __future__ import annotations

import logging
import tomllib
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Precio:
    entrada: float  # USD por millón de tokens de entrada
    salida: float  # USD por millón de tokens de salida


class TablaCostos:
    def __init__(self, precios: dict[str, Precio]) -> None:
        self._precios = precios
        self._avisados: set[str] = set()

    @classmethod
    def desde_archivo(cls, ruta: Path) -> TablaCostos:
        with ruta.open("rb") as archivo:
            datos = tomllib.load(archivo)
        return cls(
            {modelo: Precio(float(p["entrada"]), float(p["salida"])) for modelo, p in datos.get("modelos", {}).items()}
        )

    def costo_usd(self, modelo: str, tokens_entrada: int, tokens_salida: int) -> float:
        precio = self._precios.get(modelo)
        if precio is None:
            if modelo not in self._avisados:
                log.warning("Modelo sin precio en costos.toml: %s (se cuenta como 0 USD)", modelo)
                self._avisados.add(modelo)
            return 0.0
        return (tokens_entrada * precio.entrada + tokens_salida * precio.salida) / 1_000_000
