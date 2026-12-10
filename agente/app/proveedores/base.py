"""Contrato común de los proveedores de LLM.

El agente habla con cualquier modelo a través de esta interfaz. Así se puede
cambiar entre simulado, Ollama o Claude con una variable de entorno, y los
dashboards no cambian.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

Rol = Literal["usuario", "asistente", "herramienta"]


@dataclass
class LlamadaHerramienta:
    id: str
    nombre: str
    argumentos: dict[str, Any]


@dataclass
class Mensaje:
    rol: Rol
    contenido: str = ""
    # Solo en mensajes del asistente que piden herramientas.
    llamadas: list[LlamadaHerramienta] = field(default_factory=list)
    # Solo en mensajes de resultado de herramienta.
    id_llamada: str | None = None
    es_error: bool = False


@dataclass
class RespuestaLLM:
    texto: str
    llamadas: list[LlamadaHerramienta]
    tokens_entrada: int
    tokens_salida: int
    modelo: str
    # Igual que la API de Claude: "end_turn", "tool_use", "max_tokens" o "refusal".
    motivo_fin: str
    # Datos propios del proveedor que van al span "chat" (p. ej. tokens/s de Ollama).
    atributos: dict[str, Any] = field(default_factory=dict)


class ErrorProveedor(Exception):
    """El modelo no respondió (sobrecarga, red, cuota, falla inyectada...)."""


class Proveedor(Protocol):
    # Valor de gen_ai.provider.name según las convenciones de OpenTelemetry.
    nombre: str
    modelo: str
    # Prompt del sistema propio del proveedor, o None para usar el del agente.
    # Cada modelo responde distinto a las mismas instrucciones.
    sistema: str | None

    async def generar(
        self, sistema: str, mensajes: list[Mensaje], herramientas: list[dict[str, Any]]
    ) -> RespuestaLLM: ...
