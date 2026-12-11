"""Lectura incremental de los eventos de respuesta del agente en Loki.

Cada ciclo pide a Loki lo que llegó desde el ciclo anterior (un cursor de
tiempo), así ninguna respuesta se evalúa dos veces. Solo biblioteca estándar.
"""

from __future__ import annotations

import json
import logging
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

from .revisiones import Registro

log = logging.getLogger(__name__)

CONSULTA = '{service_name="agente-ferreteria"} | evento="respuesta"'
SEGUNDO = 1_000_000_000


def _abrir_json(url: str) -> dict[str, Any]:
    with urllib.request.urlopen(url, timeout=10) as respuesta:
        datos: dict[str, Any] = json.load(respuesta)
        return datos


def parsear(datos: dict[str, Any]) -> list[Registro]:
    """Convierte una respuesta de /loki/api/v1/query_range en registros, en orden de llegada."""
    registros = []
    for flujo in datos.get("data", {}).get("result", []):
        etiquetas = flujo.get("stream", {})
        for ts, linea in flujo.get("values", []):
            try:
                cuerpo = json.loads(linea)
                registros.append(
                    Registro(
                        timestamp_ns=int(ts),
                        mensaje=cuerpo["mensaje"],
                        respuesta=cuerpo["respuesta"],
                        resultado=etiquetas.get("resultado", ""),
                        herramientas=cuerpo.get("herramientas") or [],
                        regla_injection=cuerpo.get("regla_injection"),
                        trace_id=etiquetas.get("trace_id", ""),
                        conversacion_id=etiquetas.get("conversacion_id", ""),
                    )
                )
            except (ValueError, KeyError, TypeError):
                log.warning("Evento de respuesta ilegible, se omite: %.120s", linea)
    return sorted(registros, key=lambda r: r.timestamp_ns)


class LectorLoki:
    """Devuelve en cada llamada a nuevos() las respuestas que llegaron desde la anterior.

    - margen: Loki tarda unos segundos en tener disponible un log recién enviado.
      Por eso se lee hasta "ahora - margen" y no hasta "ahora".
    - inicial: en el primer ciclo se miran solo los últimos minutos, no todo el historial.
    """

    def __init__(
        self,
        url: str,
        consulta: str = CONSULTA,
        margen_s: float = 15,
        inicial_s: float = 120,
        lote: int = 1000,
        reloj: Callable[[], int] = time.time_ns,
        abrir: Callable[[str], dict[str, Any]] = _abrir_json,
    ) -> None:
        self.url = url.rstrip("/")
        self.consulta = consulta
        self.margen_ns = int(margen_s * SEGUNDO)
        self.inicial_ns = int(inicial_s * SEGUNDO)
        self.lote = lote
        self._reloj = reloj
        self._abrir = abrir
        self.cursor: int | None = None  # hasta dónde ya se leyó (exclusivo)

    def nuevos(self) -> list[Registro]:
        fin = self._reloj() - self.margen_ns
        inicio = self.cursor if self.cursor is not None else fin - self.inicial_ns
        if inicio >= fin:
            return []
        registros: list[Registro] = []
        desde = inicio
        while True:
            parametros = {
                "query": self.consulta,
                "start": desde,
                "end": fin,
                "limit": self.lote,
                "direction": "forward",
            }
            pagina = parsear(self._abrir(f"{self.url}/loki/api/v1/query_range?{urllib.parse.urlencode(parametros)}"))
            registros.extend(pagina)
            if len(pagina) < self.lote:
                break
            # Página llena: puede haber más. Se sigue justo después del último leído.
            desde = pagina[-1].timestamp_ns + 1
        # Si Loki falla, la excepción sube antes de mover el cursor: el próximo ciclo reintenta.
        self.cursor = fin
        return registros
