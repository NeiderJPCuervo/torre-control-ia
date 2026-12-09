"""Fixtures comunes: telemetría en memoria y un agente con base de datos temporal."""

from __future__ import annotations

import random
from pathlib import Path

import pytest
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app import telemetria
from app.agente import Agente
from app.config import Config
from app.costos import TablaCostos
from app.datos import asegurar_base
from app.fallas import Fallas
from app.herramientas import Herramientas
from app.proveedores import crear_proveedor

# Los proveedores globales de OpenTelemetry solo se pueden registrar una vez por proceso.
SPANS = InMemorySpanExporter()
METRICAS = InMemoryMetricReader()
telemetria.configurar(otlp=False, prometheus=False, exportador_spans=SPANS, lectores_metricas=[METRICAS])


@pytest.fixture
def spans() -> InMemorySpanExporter:
    SPANS.clear()
    return SPANS


@pytest.fixture
def metricas():
    """Devuelve una función que lee {nombre_metrica: [puntos]} acumulados hasta ahora."""

    def leer() -> dict[str, list]:
        datos = METRICAS.get_metrics_data()
        resultado: dict[str, list] = {}
        for recurso in datos.resource_metrics if datos else []:
            for alcance in recurso.scope_metrics:
                for metrica in alcance.metrics:
                    resultado.setdefault(metrica.name, []).extend(metrica.data.data_points)
        return resultado

    return leer


@pytest.fixture
def config(tmp_path: Path) -> Config:
    return Config(db_ruta=tmp_path / "ferreteria.db", latencia_factor=0, semilla=7)


def construir_agente(config: Config) -> Agente:
    azar = random.Random(config.semilla)
    asegurar_base(config.db_ruta)
    return Agente(
        config=config,
        proveedor=crear_proveedor(config, azar),
        herramientas=Herramientas(config.db_ruta),
        costos=TablaCostos.desde_archivo(config.costos_ruta),
        fallas=Fallas(config.falla_herramienta, config.falla_llm, azar),
    )


@pytest.fixture
def agente(config: Config) -> Agente:
    return construir_agente(config)
