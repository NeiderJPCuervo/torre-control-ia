"""Fábrica de proveedores de LLM."""

from __future__ import annotations

import random

from ..config import Config
from .base import ErrorProveedor, LlamadaHerramienta, Mensaje, Proveedor, RespuestaLLM
from .ollama import ProveedorOllama
from .simulado import ProveedorSimulado

__all__ = ["ErrorProveedor", "LlamadaHerramienta", "Mensaje", "Proveedor", "RespuestaLLM", "crear_proveedor"]

# Siguiente: "claude" (API de Anthropic).
DISPONIBLES = ("simulado", "ollama")


def crear_proveedor(config: Config, azar: random.Random) -> Proveedor:
    if config.proveedor == "simulado":
        return ProveedorSimulado(azar, config.latencia_factor, config.falla_calidad)
    if config.proveedor == "ollama":
        return ProveedorOllama(config.ollama_url, config.ollama_modelo, config.ollama_timeout_s)
    raise ValueError(
        f"Proveedor desconocido o aún no implementado: {config.proveedor!r}. Disponibles: {', '.join(DISPONIBLES)}"
    )
