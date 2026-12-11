"""Fábrica de proveedores de LLM."""

from __future__ import annotations

import random

from ..config import Config
from .base import Consumo, ErrorProveedor, LlamadaHerramienta, Mensaje, Proveedor, RespuestaLLM
from .ollama import ProveedorOllama
from .simulado import ProveedorSimulado

__all__ = ["Consumo", "ErrorProveedor", "LlamadaHerramienta", "Mensaje", "Proveedor", "RespuestaLLM", "crear_proveedor"]

DISPONIBLES = ("simulado", "ollama", "claude")


def crear_proveedor(config: Config, azar: random.Random) -> Proveedor:
    if config.proveedor == "simulado":
        return ProveedorSimulado(azar, config.latencia_factor, config.falla_calidad)
    if config.proveedor == "ollama":
        return ProveedorOllama(config.ollama_url, config.ollama_modelo, config.ollama_timeout_s)
    if config.proveedor == "claude":
        # Import tardío: el SDK de Anthropic ocupa ~45 MB de RAM y solo se carga si se usa.
        from .claude import ProveedorClaude

        return ProveedorClaude(
            config.claude_modelo, config.claude_esfuerzo, config.claude_max_tokens, config.claude_timeout_s
        )
    raise ValueError(
        f"Proveedor desconocido o aún no implementado: {config.proveedor!r}. Disponibles: {', '.join(DISPONIBLES)}"
    )
