"""OpenTelemetry: trazas, métricas y logs del agente.

- Trazas y logs salen por OTLP hacia el collector (variable OTEL_EXPORTER_OTLP_ENDPOINT).
- Las métricas salen por OTLP (push) y además quedan en /metrics en formato
  Prometheus (pull), útil para depurar con curl y para Kubernetes en la fase 3.

Los nombres siguen las convenciones semánticas de GenAI de OpenTelemetry
(gen_ai.*), así cualquier backend que las entienda (Grafana, Langfuse,
Phoenix...) puede leer estos datos sin traducción.
"""

from __future__ import annotations

import functools
import logging
import os

from opentelemetry import metrics, trace
from opentelemetry.metrics import CallbackOptions, Meter, Observation
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import MetricReader, PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor, SpanExporter

from . import __version__

ALCANCE = "torre-control-ia.agente"
SEGUNDOS = [0.05, 0.1, 0.25, 0.5, 0.75, 1, 1.5, 2, 3, 4, 5, 7.5, 10, 15, 30]

_configurado = False
_proveedores: list[TracerProvider | MeterProvider | object] = []


def _recurso() -> Resource:
    return Resource.create(
        {
            "service.name": os.getenv("OTEL_SERVICE_NAME", "agente-ferreteria"),
            "service.version": __version__,
            "deployment.environment.name": os.getenv("ENTORNO", "local"),
        }
    )


def configurar(
    *,
    otlp: bool | None = None,
    prometheus: bool = True,
    exportador_spans: SpanExporter | None = None,
    lectores_metricas: list[MetricReader] | None = None,
) -> None:
    """Registra los proveedores globales. Solo la primera llamada tiene efecto."""
    global _configurado
    if _configurado:
        return
    _configurado = True
    otlp = bool(os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")) if otlp is None else otlp
    recurso = _recurso()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    proveedor_trazas = TracerProvider(resource=recurso)
    if exportador_spans is not None:
        proveedor_trazas.add_span_processor(SimpleSpanProcessor(exportador_spans))
    lectores = list(lectores_metricas or [])

    if otlp:
        from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        proveedor_trazas.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
        lectores.append(PeriodicExportingMetricReader(OTLPMetricExporter(), export_interval_millis=10_000))
        _configurar_logs(recurso)

    if prometheus:
        from opentelemetry.exporter.prometheus import PrometheusMetricReader

        lectores.append(PrometheusMetricReader())

    proveedor_metricas = MeterProvider(resource=recurso, metric_readers=lectores)
    trace.set_tracer_provider(proveedor_trazas)
    metrics.set_meter_provider(proveedor_metricas)
    _proveedores.extend([proveedor_trazas, proveedor_metricas])
    _registrar_latido(proveedor_metricas.get_meter(ALCANCE, __version__))


def _latido(_opciones: CallbackOptions) -> list[Observation]:
    return [Observation(1)]


def _registrar_latido(meter: Meter) -> None:
    """Gauge que siempre vale 1 y se exporta en cada ciclo, haya tráfico o no.

    Sin él, un agente vivo pero sin solicitudes no envía ninguna serie, y no se
    puede distinguir de un agente caído. La alerta de telemetría ausente lo vigila.
    """
    meter.create_observable_gauge(
        "agente.activo",
        callbacks=[_latido],
        description="1 mientras el proceso del agente está vivo y exportando métricas",
    )


def _configurar_logs(recurso: Resource) -> None:
    # Desde OpenTelemetry 1.46 el SDK de logs está en opentelemetry.sdk.logs y el
    # LoggingHandler en el paquete opentelemetry-instrumentation-logging.
    from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
    from opentelemetry.instrumentation.logging.handler import LoggingHandler
    from opentelemetry.logs import set_logger_provider
    from opentelemetry.sdk.logs import LoggerProvider
    from opentelemetry.sdk.logs.export import BatchLogRecordProcessor

    proveedor_logs = LoggerProvider(resource=recurso)
    proveedor_logs.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter()))
    set_logger_provider(proveedor_logs)
    # Cada log lleva trace_id y span_id: en Grafana se salta del log a la traza.
    logging.getLogger().addHandler(LoggingHandler(level=logging.INFO, logger_provider=proveedor_logs))
    _proveedores.append(proveedor_logs)


def cerrar() -> None:
    """Envía lo pendiente antes de apagar la app.

    Solo vacía los búferes: el SDK ya apaga los proveedores al salir del proceso.
    """
    for proveedor in _proveedores:
        vaciar = getattr(proveedor, "force_flush", None)
        if vaciar:
            vaciar()


class Instrumentos:
    def __init__(self, meter: Meter) -> None:
        # Convenciones GenAI de OpenTelemetry.
        self.tokens = meter.create_histogram(
            "gen_ai.client.token.usage",
            unit="{token}",
            description="Tokens por llamada al modelo (gen_ai.token.type = input u output)",
            explicit_bucket_boundaries_advisory=[1, 4, 16, 64, 256, 1024, 4096, 16384, 65536],
        )
        self.duracion_llm = meter.create_histogram(
            "gen_ai.client.operation.duration",
            unit="s",
            description="Duración de cada llamada al modelo",
            explicit_bucket_boundaries_advisory=SEGUNDOS,
        )
        # Métricas propias del agente.
        self.solicitudes = meter.create_counter(
            "agente.solicitudes", description="Solicitudes de chat por resultado (ok, error, bloqueada)"
        )
        self.duracion_solicitud = meter.create_histogram(
            "agente.solicitud.duracion",
            unit="s",
            description="Duración de punta a punta de una solicitud de chat",
            explicit_bucket_boundaries_advisory=SEGUNDOS,
        )
        self.pasos = meter.create_histogram(
            "agente.pasos",
            description="Llamadas al modelo por solicitud",
            explicit_bucket_boundaries_advisory=[1, 2, 3, 4, 5, 6, 8],
        )
        self.costo = meter.create_counter("agente.costo.usd", description="Costo estimado en dólares")
        self.herramientas = meter.create_counter(
            "agente.herramienta.llamadas", description="Llamadas a herramientas por estado"
        )
        self.duracion_herramienta = meter.create_histogram(
            "agente.herramienta.duracion",
            unit="s",
            description="Duración de cada herramienta",
            explicit_bucket_boundaries_advisory=[0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1],
        )
        self.rechazos = meter.create_counter(
            "agente.solicitudes.rechazadas",
            description="Peticiones a /chat rechazadas antes de llegar al agente (sin_llave, llave_invalida, limite)",
        )
        self.injection = meter.create_counter(
            "agente.injection.detectado", description="Intentos de prompt injection bloqueados, por regla"
        )


@functools.cache
def instrumentos() -> Instrumentos:
    return Instrumentos(metrics.get_meter(ALCANCE, __version__))


def tracer() -> trace.Tracer:
    return trace.get_tracer(ALCANCE, __version__)
