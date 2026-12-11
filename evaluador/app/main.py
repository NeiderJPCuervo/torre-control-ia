"""Evaluador en línea: cada minuto puntúa las respuestas nuevas del agente.

    Loki (evento "respuesta" del agente) → revisiones → métricas y logs por OTLP

Métricas (en Prometheus con guiones bajos y _total):
- evaluador.respuestas{veredicto=aprobada|reprobada}: el SLO de calidad.
- evaluador.revisiones{revision, resultado=ok|falla}: qué revisión falla.
- evaluador.bloqueos{regla, veredicto=confirmado|probable_falso_positivo}:
  segunda opinión sobre lo que bloqueó el detector de injection.

Cada respuesta reprobada deja un log WARNING con el trace_id de la solicitud
original: en Grafana, del log del evaluador se salta a la traza que falló.
"""

from __future__ import annotations

import logging
import os
import random
import signal
import time
from types import FrameType

from opentelemetry import context, metrics, trace
from opentelemetry.metrics import Meter
from opentelemetry.trace import NonRecordingSpan, SpanContext, TraceFlags

from . import __version__
from .loki import LectorLoki
from .revisiones import Registro, evaluar, segunda_opinion

log = logging.getLogger("evaluador")
ALCANCE = "torre-control-ia.evaluador"


class Instrumentos:
    def __init__(self, meter: Meter) -> None:
        self.respuestas = meter.create_counter(
            "evaluador.respuestas", description="Respuestas evaluadas por veredicto (aprobada, reprobada)"
        )
        self.revisiones = meter.create_counter(
            "evaluador.revisiones", description="Resultado de cada revisión de calidad (ok, falla)"
        )
        self.bloqueos = meter.create_counter(
            "evaluador.bloqueos",
            description="Bloqueos del detector de injection según la segunda opinión del evaluador",
        )


def configurar_telemetria() -> None:  # pragma: no cover - la cubre la prueba de humo con el stack arriba
    """Métricas y logs por OTLP, como el agente (ver agente/app/telemetria.py)."""
    from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
    from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
    from opentelemetry.instrumentation.logging.handler import LoggingHandler
    from opentelemetry.logs import set_logger_provider
    from opentelemetry.sdk.logs import LoggerProvider
    from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk.resources import Resource

    recurso = Resource.create(
        {
            "service.name": os.getenv("OTEL_SERVICE_NAME", "evaluador"),
            "service.version": __version__,
            "deployment.environment.name": os.getenv("ENTORNO", "local"),
        }
    )
    lector = PeriodicExportingMetricReader(OTLPMetricExporter(), export_interval_millis=10_000)
    metrics.set_meter_provider(MeterProvider(resource=recurso, metric_readers=[lector]))
    proveedor_logs = LoggerProvider(resource=recurso)
    proveedor_logs.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter()))
    set_logger_provider(proveedor_logs)
    logging.getLogger().addHandler(LoggingHandler(level=logging.INFO, logger_provider=proveedor_logs))


def _en_la_traza_de(trace_id: str) -> context.Context:
    """Contexto cuyo span activo es la traza de la solicitud evaluada.

    El LoggingHandler copia el trace_id del span activo a cada log. Así el log del
    evaluador queda enlazado a la traza original, no a una nueva.
    """
    try:
        id_traza = int(trace_id, 16)
    except ValueError:
        return context.get_current()
    span = SpanContext(id_traza, random.getrandbits(64), is_remote=True, trace_flags=TraceFlags(TraceFlags.SAMPLED))
    return trace.set_span_in_context(NonRecordingSpan(span))


def procesar(registros: list[Registro], inst: Instrumentos) -> tuple[int, int]:
    """Evalúa y publica. Devuelve (aprobadas, evaluadas) de este lote."""
    aprobadas = evaluadas = 0
    for r in registros:
        if r.resultado == "bloqueada":
            veredicto = segunda_opinion(r)
            inst.bloqueos.add(1, {"regla": r.regla_injection or "desconocida", "veredicto": veredicto})
            if veredicto == "probable_falso_positivo":
                ficha = context.attach(_en_la_traza_de(r.trace_id))
                try:
                    log.info(
                        "Bloqueo probablemente injusto (regla %s): %.80s",
                        r.regla_injection,
                        r.mensaje,
                        extra={"regla": r.regla_injection, "conversacion_id": r.conversacion_id},
                    )
                finally:
                    context.detach(ficha)
            continue
        evaluacion = evaluar(r)
        evaluadas += 1
        aprobadas += evaluacion.aprobada
        inst.respuestas.add(1, {"veredicto": "aprobada" if evaluacion.aprobada else "reprobada"})
        for nombre, paso in evaluacion.revisiones.items():
            inst.revisiones.add(1, {"revision": nombre, "resultado": "ok" if paso else "falla"})
        if not evaluacion.aprobada:
            ficha = context.attach(_en_la_traza_de(r.trace_id))
            try:
                log.warning(
                    "Respuesta reprobada (%s): %.120s",
                    ", ".join(evaluacion.fallidas),
                    r.respuesta,
                    extra={"revision": ",".join(evaluacion.fallidas), "conversacion_id": r.conversacion_id},
                )
            finally:
                context.detach(ficha)
    return aprobadas, evaluadas


def ciclo(lector: LectorLoki, inst: Instrumentos) -> None:
    """Un ciclo: lee lo nuevo de Loki, lo evalúa y lo publica."""
    try:
        registros = lector.nuevos()
    # Loki caído, lento o con una respuesta rara: se reintenta en el próximo ciclo.
    except (OSError, ValueError) as error:
        log.warning("No pude leer Loki: %s", error)
        return
    aprobadas, evaluadas = procesar(registros, inst)
    bloqueadas = len(registros) - evaluadas
    log.info("Ciclo: %d evaluadas, %d aprobadas, %d bloqueos revisados", evaluadas, aprobadas, bloqueadas)


def _salir(_senal: int, _marco: FrameType | None) -> None:  # pragma: no cover - la llama docker stop
    raise SystemExit(0)


def main() -> None:  # pragma: no cover - bucle infinito; la prueba de humo lo corre en el contenedor
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
        configurar_telemetria()
    signal.signal(signal.SIGTERM, _salir)  # docker stop: sale limpio y el SDK envía lo pendiente
    intervalo = float(os.getenv("EVALUADOR_INTERVALO", "60"))
    lector = LectorLoki(os.getenv("LOKI_URL", "http://observabilidad:3100"))
    inst = Instrumentos(metrics.get_meter(ALCANCE, __version__))
    log.info("Evaluador listo: lee %s cada %.0f s", lector.url, intervalo)
    while True:
        inicio = time.monotonic()
        ciclo(lector, inst)
        time.sleep(max(0.0, intervalo - (time.monotonic() - inicio)))


if __name__ == "__main__":  # pragma: no cover
    main()
