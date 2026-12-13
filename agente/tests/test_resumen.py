"""Resumen para la consola: consultas fijas a Prometheus y cascada de Tempo (sin red)."""

from __future__ import annotations

import base64
import io
import urllib.error
import urllib.parse
from typing import Any

import pytest

from app import resumen as modulo
from app.resumen import INSTANTES, SERIES, ErrorFuente, Resumen, cascada, obtener_json

AHORA = 1_800_000_030.0  # 30 s después de un minuto exacto
FIN = 1_800_000_000
INICIO = FIN - 30 * 60


def prometheus_falso(instantes: dict[str, str | None], series: dict[str, list[tuple[int, str]]]):
    """Responde según la expresión PromQL, como lo haría Prometheus."""
    por_expr_instante = {INSTANTES[k]: v for k, v in instantes.items()}
    por_expr_serie = {SERIES[k]: v for k, v in series.items()}
    llamadas: list[str] = []

    def obtener(url: str) -> Any:
        llamadas.append(url)
        consulta = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        expr = consulta["query"][0]
        if "/query_range" in url:
            valores = por_expr_serie.get(expr, [])
            resultado = [{"metric": {}, "values": [[t, v] for t, v in valores]}] if valores else []
        else:
            valor = por_expr_instante.get(expr)
            resultado = [{"metric": {}, "value": [AHORA, valor]}] if valor is not None else []
        return {"status": "success", "data": {"resultType": "vector", "result": resultado}}

    obtener.llamadas = llamadas  # type: ignore[attr-defined]
    return obtener


def test_resumen_completo():
    obtener = prometheus_falso(
        instantes={
            "disponibilidad": "0.995",
            "burn_rate_1h": "0.5",
            "injection_rango": "7",
            "solicitudes_rango": "200",
            "costo_rango_usd": "0.5",
            "proyeccion_mes_usd": "12.3",
        },
        series={"solicitudes_min": [(INICIO, "90"), (FIN - 60, "100.8"), (FIN, "NaN")]},
    )
    datos = Resumen("http://prom:9090/", "", obtener=obtener, reloj=lambda: AHORA).resumen()

    assert datos["disponible"] is True
    assert datos["inicio"] == INICIO and datos["paso_s"] == 60
    serie = datos["series"]["solicitudes_min"]
    assert len(serie) == 31 and serie[0] == 90 and serie[-2] == 100.8 and serie[-1] is None
    assert datos["actual"]["solicitudes_min"] == 100.8  # el último valor que no es None
    assert datos["actual"]["calidad"] is None  # sin evaluador: sin datos, no un error
    assert datos["slo"]["presupuesto_restante"] == pytest.approx(0.5)  # 0,5 % de error de un 1 % permitido
    assert datos["slo"]["burn_rate_1h"] == 0.5
    assert datos["gasto"] == {"rango_usd": 0.5, "por_solicitud_usd": 0.0025, "proyeccion_mes_usd": 12.3}
    assert datos["injection_rango"] == 7
    assert all(url.startswith("http://prom:9090/api/v1/") for url in obtener.llamadas)


def test_sin_trafico_no_divide_por_cero():
    obtener = prometheus_falso(instantes={"solicitudes_rango": "0", "costo_rango_usd": "0"}, series={})
    datos = Resumen("http://prom", "", obtener=obtener, reloj=lambda: AHORA).resumen()
    assert datos["slo"]["presupuesto_restante"] is None
    assert datos["gasto"]["por_solicitud_usd"] is None


def test_cache_de_unos_segundos():
    obtener = prometheus_falso({}, {})
    ahora = [AHORA]
    fuente = Resumen("http://prom", "", obtener=obtener, reloj=lambda: ahora[0], cache_s=5)
    fuente.resumen()
    consultas = len(obtener.llamadas)
    ahora[0] += 4
    fuente.resumen()
    assert len(obtener.llamadas) == consultas  # salió de la caché
    ahora[0] += 2
    fuente.resumen()
    assert len(obtener.llamadas) == 2 * consultas


def test_sin_prometheus_configurado():
    assert Resumen("", "").resumen() == {"disponible": False, "motivo": "PROMETHEUS_URL está vacía."}


def test_prometheus_caido():
    def falla(url: str) -> Any:
        raise ErrorFuente("http://prom/api/v1/query_range no responde")

    datos = Resumen("http://prom", "", obtener=falla).resumen()
    assert datos == {"disponible": False, "motivo": "http://prom/api/v1/query_range no responde"}


def test_prometheus_responde_error():
    datos = Resumen("http://prom", "", obtener=lambda url: {"status": "error"}).resumen()
    assert datos["disponible"] is False
    assert "no pudo responder" in datos["motivo"]


def _b64(hexa: str) -> str:
    return base64.b64encode(bytes.fromhex(hexa)).decode()


def _span(nombre: str, span_id: str, padre: str, inicio_ms: float, fin_ms: float, error: bool = False) -> dict:
    base = 1_797_110_766_000_000_000
    return {
        "name": nombre,
        "spanId": _b64(span_id),
        "parentSpanId": _b64(padre) if padre else "",
        "startTimeUnixNano": str(base + int(inicio_ms * 1e6)),
        "endTimeUnixNano": str(base + int(fin_ms * 1e6)),
        "status": {"code": "STATUS_CODE_ERROR"} if error else {},
    }


SPANS = [
    _span("POST /chat", "01" * 8, "", 0, 1210),
    _span("POST /chat http receive", "09" * 8, "01" * 8, 0.1, 0.2),
    _span("invoke_agent asistente-ferreteria", "02" * 8, "01" * 8, 5, 1200),
    _span("chat simulado", "03" * 8, "02" * 8, 10, 420),
    _span("execute_tool consultar_stock", "04" * 8, "02" * 8, 430, 514, error=True),
    _span("POST /chat http send", "0a" * 8, "01" * 8, 1209, 1210),
]


def test_cascada_ordena_anida_y_quita_ruido():
    datos = cascada("ab" * 16, SPANS)
    assert datos is not None
    assert datos["duracion_ms"] == 1210
    assert [(s["nombre"], s["tipo"], s["profundidad"]) for s in datos["spans"]] == [
        ("POST /chat", "http", 0),
        ("invoke_agent asistente-ferreteria", "agente", 1),
        ("chat simulado", "modelo", 2),
        ("execute_tool consultar_stock", "herramienta", 2),
    ]
    herramienta = datos["spans"][3]
    assert herramienta["inicio_ms"] == 430 and herramienta["duracion_ms"] == 84 and herramienta["error"] is True


@pytest.mark.parametrize("formato", ["batches", "v2"])
def test_traza_desde_tempo(formato):
    lote = {"resource": {}, "scopeSpans": [{"spans": SPANS}]}
    cuerpo = {"batches": [lote]} if formato == "batches" else {"trace": {"resourceSpans": [lote]}}
    urls: list[str] = []
    fuente = Resumen("", "http://tempo:3200/", obtener=lambda url: urls.append(url) or cuerpo)
    datos = fuente.traza("ab" * 16)
    assert datos is not None and len(datos["spans"]) == 4
    assert urls == ["http://tempo:3200/api/traces/" + "ab" * 16]


@pytest.mark.parametrize(
    "llegados",
    [
        [SPANS[1], SPANS[5]],  # solo los de ASGI: antes daba un 500 (min() de una lista vacía)
        SPANS[2:5],  # el agente y sus hijos, pero todavía no el span raíz
    ],
)
def test_traza_a_medias_es_como_si_no_hubiera_llegado(llegados):
    assert cascada("ab" * 16, llegados) is None


def test_traza_que_aun_no_llega():
    assert Resumen("", "http://tempo", obtener=lambda url: None).traza("ab" * 16) is None
    assert Resumen("", "http://tempo", obtener=lambda url: {"batches": []}).traza("ab" * 16) is None


def test_traza_sin_tempo_configurado():
    with pytest.raises(ErrorFuente):
        Resumen("", "").traza("ab" * 16)


class _Respuesta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_obtener_json(monkeypatch):
    monkeypatch.setattr(modulo.urllib.request, "urlopen", lambda url, timeout: _Respuesta(b'{"ok": 1}'))
    assert obtener_json("http://x") == {"ok": 1}


@pytest.mark.parametrize(
    ("error", "esperado"),
    [
        (urllib.error.HTTPError("http://x", 404, "no", {}, None), None),  # type: ignore[arg-type]
        (urllib.error.HTTPError("http://x", 500, "mal", {}, None), ErrorFuente),  # type: ignore[arg-type]
        (urllib.error.URLError("sin red"), ErrorFuente),
        (TimeoutError(), ErrorFuente),
    ],
)
def test_obtener_json_errores(monkeypatch, error, esperado):
    def lanzar(url, timeout):
        raise error

    monkeypatch.setattr(modulo.urllib.request, "urlopen", lanzar)
    if esperado is None:
        assert obtener_json("http://x/api/traces/1?a=b") is None
    else:
        with pytest.raises(esperado, match="http://x"):
            obtener_json("http://x?a=b")


def test_obtener_json_cuerpo_invalido(monkeypatch):
    monkeypatch.setattr(modulo.urllib.request, "urlopen", lambda url, timeout: _Respuesta(b"<html>"))
    with pytest.raises(ErrorFuente):
        obtener_json("http://x")
