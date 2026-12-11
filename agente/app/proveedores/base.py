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
    # Respuesta original del proveedor, para reenviarla tal cual en el siguiente paso.
    # Claude la necesita: sus bloques de razonamiento deben volver sin cambios.
    crudo: Any = None


@dataclass
class Consumo:
    """Tokens que factura una pasada del modelo, separados por tarifa.

    `entrada` son los tokens de entrada que no salieron de la caché del proveedor.
    Los que se leyeron de la caché (`cache_lectura`) y los que se escribieron en ella
    (`cache_escritura`) se cobran a otra tarifa (ver costos.toml).
    """

    modelo: str
    entrada: int
    salida: int
    cache_lectura: int = 0
    cache_escritura: int = 0


@dataclass
class RespuestaLLM:
    texto: str
    llamadas: list[LlamadaHerramienta]
    # Entrada total, con la caché incluida (como pide gen_ai.usage.input_tokens).
    tokens_entrada: int
    tokens_salida: int
    modelo: str
    # Igual que la API de Claude: "end_turn", "tool_use", "max_tokens" o "refusal".
    motivo_fin: str
    # Datos propios del proveedor que van al span "chat" (p. ej. tokens/s de Ollama).
    atributos: dict[str, Any] = field(default_factory=dict)
    # Detalle de lo que se factura, si el proveedor lo da (Claude: caché y fallback).
    # Vacío = una sola pasada de `modelo` con tokens_entrada y tokens_salida sin caché.
    consumos: list[Consumo] = field(default_factory=list)
    # Ver Mensaje.crudo.
    crudo: Any = None


class ErrorProveedor(Exception):
    """El modelo no respondió (sobrecarga, red, cuota, falla inyectada...)."""


class Proveedor(Protocol):
    # Los atributos van como propiedades de solo lectura: así un proveedor puede declarar
    # `sistema = None` o `sistema: str` y mypy lo acepta (un atributo mutable del protocolo
    # exigiría exactamente `str | None`).

    @property
    def nombre(self) -> str:
        """Valor de gen_ai.provider.name según las convenciones de OpenTelemetry."""

    @property
    def modelo(self) -> str: ...

    @property
    def sistema(self) -> str | None:
        """Prompt del sistema propio del proveedor, o None para usar el del agente.

        Cada modelo responde distinto a las mismas instrucciones.
        """

    async def generar(
        self, sistema: str, mensajes: list[Mensaje], herramientas: list[dict[str, Any]]
    ) -> RespuestaLLM: ...
