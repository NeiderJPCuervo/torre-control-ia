"""Cálculo de costos por tokens (FinOps de IA)."""

from __future__ import annotations

import logging
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)


# Tarifas de la caché de prompts relativas a la entrada, si costos.toml no da otras.
# Lectura: 0,1x en la mayoría de modelos de Anthropic. Escritura con TTL de 5 min: 1,25x.
LECTURA_CACHE = 0.1
ESCRITURA_CACHE = 1.25


@dataclass(frozen=True)
class Precio:
    entrada: float  # USD por millón de tokens de entrada
    salida: float  # USD por millón de tokens de salida
    cache_lectura: float | None = None  # USD por millón de tokens leídos de la caché
    cache_escritura: float | None = None  # USD por millón de tokens escritos en la caché

    def lectura(self) -> float:
        return self.entrada * LECTURA_CACHE if self.cache_lectura is None else self.cache_lectura

    def escritura(self) -> float:
        return self.entrada * ESCRITURA_CACHE if self.cache_escritura is None else self.cache_escritura


class TablaCostos:
    def __init__(self, precios: dict[str, Precio]) -> None:
        self._precios = precios
        self._avisados: set[str] = set()

    @classmethod
    def desde_archivo(cls, ruta: Path) -> TablaCostos:
        with ruta.open("rb") as archivo:
            datos = tomllib.load(archivo)
        return cls({modelo: _precio(p) for modelo, p in datos.get("modelos", {}).items()})

    def costo_usd(
        self,
        modelo: str,
        tokens_entrada: int,
        tokens_salida: int,
        cache_lectura: int = 0,
        cache_escritura: int = 0,
    ) -> float:
        """Costo de una pasada. tokens_entrada no incluye los tokens de la caché."""
        precio = self._precios.get(modelo)
        if precio is None:
            if modelo not in self._avisados:
                log.warning("Modelo sin precio en costos.toml: %s (se cuenta como 0 USD)", modelo)
                self._avisados.add(modelo)
            return 0.0
        return (
            tokens_entrada * precio.entrada
            + tokens_salida * precio.salida
            + cache_lectura * precio.lectura()
            + cache_escritura * precio.escritura()
        ) / 1_000_000


def _precio(datos: dict[str, Any]) -> Precio:
    def opcional(clave: str) -> float | None:
        return float(datos[clave]) if clave in datos else None

    return Precio(
        float(datos["entrada"]), float(datos["salida"]), opcional("cache_lectura"), opcional("cache_escritura")
    )
