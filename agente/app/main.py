"""API HTTP del agente (FastAPI)."""

from __future__ import annotations

import random
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field

from . import __version__, telemetria
from .agente import Agente
from .config import Config
from .costos import TablaCostos
from .datos import asegurar_base
from .fallas import Fallas
from .guardian import GastoDiario, Guardian
from .herramientas import Herramientas
from .proveedores import ErrorProveedor, Proveedor, crear_proveedor
from .proveedores.simulado import ProveedorSimulado

# Antes de crear la app: así la instrumentación de FastAPI usa estos proveedores.
telemetria.configurar()


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI) -> AsyncIterator[None]:
    config = Config.desde_entorno()
    azar = random.Random(config.semilla)
    asegurar_base(config.db_ruta)
    app.state.config = config
    proveedor = crear_proveedor(config, azar)
    app.state.agente = Agente(
        config=config,
        proveedor=proveedor,
        herramientas=Herramientas(config.db_ruta),
        costos=TablaCostos.desde_archivo(config.costos_ruta),
        fallas=Fallas(config.falla_herramienta, config.falla_llm, azar),
        guardian=crear_guardian(config, proveedor, azar),
    )
    yield
    telemetria.cerrar()


def crear_guardian(config: Config, proveedor: Proveedor, azar: random.Random) -> Guardian:
    """Con un proveedor real, el simulado queda de respaldo por si se supera el tope diario."""
    if config.proveedor == "simulado" or config.tope_diario_usd <= 0:
        return Guardian(proveedor)
    respaldo = ProveedorSimulado(azar, config.latencia_factor, config.falla_calidad)
    return Guardian(proveedor, respaldo, config.tope_diario_usd, GastoDiario(config.gasto_ruta))


app = FastAPI(
    title="Torre de Control IA: agente de ferretería",
    version=__version__,
    lifespan=ciclo_de_vida,
)
FastAPIInstrumentor.instrument_app(app, excluded_urls="salud,metrics")


@app.get("/metrics", include_in_schema=False)
def metricas() -> Response:
    """Métricas en formato Prometheus (pull). Las mismas salen también por OTLP (push)."""
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


class PeticionChat(BaseModel):
    mensaje: str = Field(min_length=1, max_length=2000)
    conversacion_id: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class Tokens(BaseModel):
    entrada: int
    salida: int


class RespuestaChat(BaseModel):
    respuesta: str
    conversacion_id: str
    resultado: str
    herramientas: list[str]
    pasos: int
    tokens: Tokens
    costo_usd: float
    latencia_s: float
    trace_id: str


@app.get("/salud")
async def salud(request: Request) -> dict[str, object]:
    config: Config = request.app.state.config
    guardian: Guardian = request.app.state.agente.guardian
    salud_: dict[str, object] = {"estado": "ok", "version": __version__, "proveedor": config.proveedor}
    if guardian.activo:
        salud_["tope"] = {
            "gasto_hoy_usd": round(guardian.gastado_hoy(), 6),
            "limite_usd": guardian.tope_usd,
            "superado": guardian.superado(),
            "responde": guardian.proveedor().nombre,
        }
    return salud_


@app.post("/chat", response_model=RespuestaChat)
async def chat(peticion: PeticionChat, request: Request) -> dict[str, Any]:
    agente: Agente = request.app.state.agente
    try:
        resultado = await agente.responder(peticion.mensaje, peticion.conversacion_id)
    except ErrorProveedor as error:
        raise HTTPException(status_code=503, detail="El modelo no está disponible. Intenta de nuevo.") from error
    return resultado.como_dict()
