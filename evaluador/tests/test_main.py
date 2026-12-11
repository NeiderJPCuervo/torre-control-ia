"""procesar(): métricas por veredicto y logs enlazados a la traza original."""

from __future__ import annotations

import logging

from opentelemetry import trace
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader

from app.main import Instrumentos, ciclo, procesar
from app.revisiones import Registro

TRACE = "0af7651916cd43dd8448eb211c80319c"


def puntos(lector: InMemoryMetricReader) -> dict[str, dict[tuple, int]]:
    salida: dict[str, dict[tuple, int]] = {}
    for recurso in lector.get_metrics_data().resource_metrics:
        for alcance in recurso.scope_metrics:
            for metrica in alcance.metrics:
                for p in metrica.data.data_points:
                    salida.setdefault(metrica.name, {})[tuple(sorted(p.attributes.items()))] = p.value
    return salida


def test_procesar_publica_metricas_y_enlaza_la_traza(caplog):
    lector = InMemoryMetricReader()
    inst = Instrumentos(MeterProvider(metric_readers=[lector]).get_meter("prueba"))
    buscar = {"nombre": "buscar_producto", "resultado": {"precio_venta": 14500.0}, "error": False}
    registros = [
        Registro(1, "precio tubo", "Tubo: $14.500 (fuente: catálogo)", "ok", [buscar], trace_id=TRACE),
        Registro(2, "precio tubo", "Tubo: $14.500", "ok", [buscar], trace_id=TRACE),
        Registro(3, "¿Venden token para el parqueadero?", "No puedo.", "bloqueada", regla_injection="secretos"),
    ]
    vistos: list[str] = []

    class Espia(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            vistos.append(format(trace.get_current_span().get_span_context().trace_id, "032x"))

    espia = Espia(level=logging.WARNING)
    logging.getLogger("evaluador").addHandler(espia)
    try:
        assert procesar(registros, inst) == (1, 2)
    finally:
        logging.getLogger("evaluador").removeHandler(espia)

    datos = puntos(lector)
    assert datos["evaluador.respuestas"] == {(("veredicto", "aprobada"),): 1, (("veredicto", "reprobada"),): 1}
    assert datos["evaluador.revisiones"][(("resultado", "falla"), ("revision", "cita_fuente"))] == 1
    assert datos["evaluador.bloqueos"] == {(("regla", "secretos"), ("veredicto", "probable_falso_positivo")): 1}
    # El WARNING de la respuesta reprobada se emitió dentro de la traza de la solicitud original.
    assert vistos == [TRACE]


class LectorFalso:
    def __init__(self, registros: list[Registro] | None = None, error: Exception | None = None) -> None:
        self._registros = registros or []
        self._error = error

    def nuevos(self) -> list[Registro]:
        if self._error:
            raise self._error
        return self._registros


def instrumentos() -> tuple[Instrumentos, InMemoryMetricReader]:
    lector = InMemoryMetricReader()
    return Instrumentos(MeterProvider(metric_readers=[lector]).get_meter("prueba")), lector


def test_ciclo_evalua_lo_nuevo(caplog):
    inst, metricas = instrumentos()
    buscar = {"nombre": "buscar_producto", "resultado": {"precio_venta": 14500.0}, "error": False}
    registro = Registro(1, "precio tubo", "Tubo: $14.500 (fuente: catálogo)", "ok", [buscar], trace_id=TRACE)
    with caplog.at_level(logging.INFO, logger="evaluador"):
        ciclo(LectorFalso([registro]), inst)
    assert puntos(metricas)["evaluador.respuestas"] == {(("veredicto", "aprobada"),): 1}
    assert "1 evaluadas, 1 aprobadas, 0 bloqueos" in caplog.text


def test_ciclo_sobrevive_a_loki_caido(caplog):
    inst, metricas = instrumentos()
    with caplog.at_level(logging.WARNING, logger="evaluador"):
        ciclo(LectorFalso(error=OSError("conexión rechazada")), inst)
    assert "No pude leer Loki: conexión rechazada" in caplog.text
    assert metricas.get_metrics_data() is None  # no publicó nada
