"""Datos para la consola web: señales doradas, SLO y gasto (Prometheus) y trazas (Tempo).

El navegador nunca habla con Prometheus ni con Tempo. La consola pide /resumen y
/trazas/{id} al agente, que hace solo estas consultas fijas: nadie puede mandar PromQL
propio. El resumen se guarda unos segundos en caché para que varias pestañas abiertas
no multipliquen la carga sobre Prometheus.

Las consultas son las mismas de los dashboards (observabilidad/grafana/generar.py) y de
las alertas (observabilidad/grafana/alertas/reglas.yaml), para que la consola y Grafana
nunca muestren cifras distintas.
"""

from __future__ import annotations

import base64
import json
import math
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

SERVICIO = 'service_name="agente-ferreteria"'
EVALUADOR = 'service_name="evaluador"'
OBJETIVO_DISPONIBILIDAD = 0.99
VENTANA_MIN = 30
PASO_S = 60

_TOTAL = f"agente_solicitudes_total{{{SERVICIO}}}"
_ERRORES = f'agente_solicitudes_total{{{SERVICIO},resultado="error"}}'
_COSTO = f"agente_costo_usd_total{{{SERVICIO}}}"
_INJECTION = f"agente_injection_detectado_total{{{SERVICIO}}}"
_RANGO = f"{VENTANA_MIN}m"

# Series de los últimos 30 minutos, un punto por minuto (las minigráficas).
SERIES = {
    "solicitudes_min": f"sum(rate({_TOTAL}[1m])) * 60",
    "tasa_error": f"(sum(rate({_ERRORES}[1m])) or vector(0)) / sum(rate({_TOTAL}[1m]))",
    "latencia_p95_s": (
        f"histogram_quantile(0.95, sum by (le) (rate(agente_solicitud_duracion_seconds_bucket{{{SERVICIO}}}[1m])))"
    ),
    # El evaluador publica cada minuto: con 5 min la serie no salta entre 0 y 100 %.
    "calidad": (
        f'sum(rate(evaluador_respuestas_total{{{EVALUADOR},veredicto="aprobada"}}[5m]))'
        f" / sum(rate(evaluador_respuestas_total{{{EVALUADOR}}}[5m]))"
    ),
    "injection_min": f"(sum(rate({_INJECTION}[1m])) or vector(0)) * 60",
}

# Un solo número cada una.
INSTANTES = {
    # SLO de disponibilidad sobre 30 días (o los datos que haya, si el stack es más nuevo).
    "disponibilidad": f"1 - (sum(increase({_ERRORES}[30d])) or vector(0)) / sum(increase({_TOTAL}[30d]))",
    # Igual que la alerta rápida de burn rate: 1 = se gasta el presupuesto justo en 30 días.
    "burn_rate_1h": (
        f"(sum(rate({_ERRORES}[1h])) or vector(0)) / sum(rate({_TOTAL}[1h])) / {1 - OBJETIVO_DISPONIBILIDAD:g}"
    ),
    "injection_rango": f"sum(increase({_INJECTION}[{_RANGO}])) or vector(0)",
    "solicitudes_rango": f"sum(increase({_TOTAL}[{_RANGO}]))",
    "costo_rango_usd": f"sum(increase({_COSTO}[{_RANGO}])) or vector(0)",
    "proyeccion_mes_usd": f"(sum(rate({_COSTO}[1h])) or vector(0)) * 3600 * 24 * 30",
}

Obtener = Callable[[str], Any]


class ErrorFuente(Exception):
    """Prometheus o Tempo no respondieron."""


def obtener_json(url: str, timeout: float = 3.0) -> Any:
    """GET que devuelve JSON. Un 404 devuelve None (la traza aún no llega a Tempo)."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as respuesta:
            return json.load(respuesta)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise ErrorFuente(f"{url.split('?')[0]} respondió {error.code}") from error
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
        raise ErrorFuente(f"{url.split('?')[0]} no responde: {error}") from error


def _numero(valor: str) -> float | None:
    numero = float(valor)
    return None if math.isnan(numero) or math.isinf(numero) else numero


class Resumen:
    def __init__(
        self,
        prometheus_url: str,
        tempo_url: str,
        obtener: Obtener = obtener_json,
        reloj: Callable[[], float] = time.time,
        cache_s: float = 5.0,
    ) -> None:
        self.prometheus_url = prometheus_url.rstrip("/")
        self.tempo_url = tempo_url.rstrip("/")
        self._obtener = obtener
        self._reloj = reloj
        self._cache_s = cache_s
        self._cache: tuple[float, dict[str, Any]] | None = None
        self._candado = threading.Lock()

    # Prometheus -------------------------------------------------------------------

    def resumen(self) -> dict[str, Any]:
        if not self.prometheus_url:
            return {"disponible": False, "motivo": "PROMETHEUS_URL está vacía."}
        with self._candado:
            ahora = self._reloj()
            if self._cache and ahora - self._cache[0] < self._cache_s:
                return self._cache[1]
            try:
                datos = self._calcular(ahora)
            except ErrorFuente as error:
                return {"disponible": False, "motivo": str(error)}
            self._cache = (ahora, datos)
            return datos

    def _calcular(self, ahora: float) -> dict[str, Any]:
        fin = math.floor(ahora / PASO_S) * PASO_S
        inicio = fin - VENTANA_MIN * PASO_S
        series = {nombre: self._serie(expr, inicio, fin) for nombre, expr in SERIES.items()}
        instantes = {nombre: self._instante(expr) for nombre, expr in INSTANTES.items()}

        disponibilidad = instantes["disponibilidad"]
        presupuesto = None
        if disponibilidad is not None:
            presupuesto = 1 - (1 - disponibilidad) / (1 - OBJETIVO_DISPONIBILIDAD)
        solicitudes = instantes["solicitudes_rango"]
        costo = instantes["costo_rango_usd"]
        return {
            "disponible": True,
            "ventana_min": VENTANA_MIN,
            "inicio": inicio,
            "paso_s": PASO_S,
            "series": series,
            "actual": {nombre: _ultimo(valores) for nombre, valores in series.items()},
            "slo": {
                "objetivo": OBJETIVO_DISPONIBILIDAD,
                "disponibilidad": disponibilidad,
                "presupuesto_restante": presupuesto,
                "burn_rate_1h": instantes["burn_rate_1h"],
            },
            "injection_rango": instantes["injection_rango"],
            "gasto": {
                "rango_usd": costo,
                "por_solicitud_usd": costo / solicitudes if costo is not None and solicitudes else None,
                "proyeccion_mes_usd": instantes["proyeccion_mes_usd"],
            },
        }

    def _consultar(self, ruta: str, parametros: dict[str, str]) -> list[Any]:
        url = f"{self.prometheus_url}{ruta}?{urllib.parse.urlencode(parametros)}"
        cuerpo = self._obtener(url)
        if not cuerpo or cuerpo.get("status") != "success":
            raise ErrorFuente(f"Prometheus no pudo responder la consulta: {parametros['query'][:60]}")
        resultado: list[Any] = cuerpo["data"]["result"]
        return resultado

    def _instante(self, expr: str) -> float | None:
        resultado = self._consultar("/api/v1/query", {"query": expr})
        return _numero(resultado[0]["value"][1]) if resultado else None

    def _serie(self, expr: str, inicio: int, fin: int) -> list[float | None]:
        parametros = {"query": expr, "start": str(inicio), "end": str(fin), "step": str(PASO_S)}
        resultado = self._consultar("/api/v1/query_range", parametros)
        puntos = {int(float(t)): _numero(v) for t, v in resultado[0]["values"]} if resultado else {}
        return [puntos.get(t) for t in range(inicio, fin + 1, PASO_S)]

    # Tempo ------------------------------------------------------------------------

    def traza(self, trace_id: str) -> dict[str, Any] | None:
        """Los spans de una traza en forma de cascada, o None si Tempo aún no la tiene."""
        if not self.tempo_url:
            raise ErrorFuente("TEMPO_URL está vacía.")
        cuerpo = self._obtener(f"{self.tempo_url}/api/traces/{trace_id}")
        if not cuerpo:
            return None
        lotes = cuerpo.get("batches") or cuerpo.get("trace", {}).get("resourceSpans") or []
        crudos = [s for lote in lotes for alcance in lote.get("scopeSpans", []) for s in alcance.get("spans", [])]
        return cascada(trace_id, crudos)


def _ultimo(valores: list[float | None]) -> float | None:
    return next((v for v in reversed(valores) if v is not None), None)


def _id(valor: str) -> str:
    """Tempo entrega los ids en base64; los pasamos a hex como el trace_id de /chat."""
    return base64.b64decode(valor).hex() if valor else ""


def _tipo(nombre: str) -> str:
    for prefijo, tipo in (("invoke_agent", "agente"), ("chat ", "modelo"), ("execute_tool", "herramienta")):
        if nombre.startswith(prefijo):
            return tipo
    return "http"


def cascada(trace_id: str, crudos: list[dict[str, Any]]) -> dict[str, Any] | None:
    """La traza como cascada, o None si todavía está incompleta en Tempo.

    Los spans llegan por lotes: justo después de la respuesta, Tempo puede tener solo
    algunos (por ejemplo, los de ASGI). Sin el span raíz la cascada saldría a medias,
    así que se responde como si la traza no hubiera llegado y la consola reintenta.
    """
    # Los spans internos de ASGI ("http receive", "http send") solo agregan ruido.
    spans = [s for s in crudos if not s["name"].endswith((" http receive", " http send"))]
    if not any(not s.get("parentSpanId") for s in spans):
        return None
    padres = {_id(s["spanId"]): _id(s.get("parentSpanId", "")) for s in spans}

    def profundidad(span_id: str) -> int:
        nivel, actual = 0, padres.get(span_id, "")
        while actual in padres and nivel < 50:
            nivel, actual = nivel + 1, padres[actual]
        return nivel

    inicio = min(int(s["startTimeUnixNano"]) for s in spans)
    fin = max(int(s["endTimeUnixNano"]) for s in spans)
    filas = [
        {
            "nombre": s["name"],
            "tipo": _tipo(s["name"]),
            "profundidad": profundidad(_id(s["spanId"])),
            "inicio_ms": round((int(s["startTimeUnixNano"]) - inicio) / 1e6, 2),
            "duracion_ms": round((int(s["endTimeUnixNano"]) - int(s["startTimeUnixNano"])) / 1e6, 2),
            "error": s.get("status", {}).get("code") == "STATUS_CODE_ERROR",
        }
        for s in spans
    ]
    filas.sort(key=lambda f: (f["inicio_ms"], f["profundidad"]))
    return {"trace_id": trace_id, "duracion_ms": round((fin - inicio) / 1e6, 2), "spans": filas}
