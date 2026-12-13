"""API HTTP del agente (FastAPI)."""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Path, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field

from . import __version__, telemetria
from .acceso import Acceso
from .agente import Agente
from .config import Config
from .costos import TablaCostos
from .datos import asegurar_base, verificar_base
from .fallas import Fallas
from .guardian import Guardian, crear_guardian
from .herramientas import Herramientas
from .proveedores import ErrorProveedor
from .resumen import ErrorFuente, Resumen

log = logging.getLogger(__name__)

# Antes de crear la app: así la instrumentación de FastAPI usa estos proveedores.
telemetria.configurar()


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI) -> AsyncIterator[None]:
    config = Config.desde_entorno()
    azar = random.Random(config.semilla)
    if config.db_solo_lectura:
        verificar_base(config.db_ruta)  # la base real: se revisa, nunca se crea ni se siembra
    else:
        asegurar_base(config.db_ruta)
    app.state.config = config
    guardian = crear_guardian(config, azar)
    app.state.acceso = Acceso(config.llaves, config.limite_por_minuto)
    if config.proveedor == "claude" and not config.llaves:
        log.warning("PROVEEDOR=claude sin AGENTE_LLAVES: quien llegue a este puerto puede gastar tus créditos.")
    app.state.agente = Agente(
        config=config,
        proveedor=guardian.principal,
        herramientas=Herramientas(config.db_ruta, config.db_solo_lectura),
        costos=TablaCostos.desde_archivo(config.costos_ruta),
        fallas=Fallas(config.falla_herramienta, config.falla_llm, azar),
        guardian=guardian,
    )
    app.state.resumen = Resumen(config.prometheus_url, config.tempo_url)
    anunciar_arranque(config, guardian)
    yield
    telemetria.cerrar()


def anunciar_arranque(config: Config, guardian: Guardian) -> None:
    """Deja en Loki con qué fallas arrancó el agente.

    make caos, lento, degradar y calma reinician el agente, así que este log marca cada
    paso de un game day. Los dashboards lo muestran como una anotación vertical.
    """
    fallas = {
        "herramientas": config.falla_herramienta,
        "modelo": config.falla_llm,
        "calidad": config.falla_calidad,
    }
    partes = [f"{nombre} {valor:.0%}" for nombre, valor in fallas.items() if valor]
    if config.latencia_factor > 1:
        partes.append(f"latencia x{config.latencia_factor:g}")
    detalle = "fallas: " + ", ".join(partes) if partes else "sin fallas inyectadas"
    modelo = guardian.principal.modelo
    quien = config.proveedor if modelo == config.proveedor else f"{config.proveedor} ({modelo})"
    if config.db_solo_lectura:
        detalle += "; inventario real en solo lectura"
    log.info(
        "Agente arrancó con %s; %s.",
        quien,
        detalle,
        extra={
            "evento": "arranque",
            "datos": "real" if config.db_solo_lectura else "ejemplo",
            "proveedor": config.proveedor,
            "modelo": modelo,
            "game_day": bool(partes),
            "falla_herramienta": config.falla_herramienta,
            "falla_llm": config.falla_llm,
            "falla_calidad": config.falla_calidad,
            "latencia_factor": config.latencia_factor,
        },
    )


app = FastAPI(
    title="Torre de Control IA: agente de ferretería",
    version=__version__,
    lifespan=ciclo_de_vida,
)
FastAPIInstrumentor.instrument_app(app, excluded_urls="salud,metrics,resumen,trazas")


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
    if guardian.vigila:
        actual = guardian.proveedor()
        salud_["guardian"] = {
            "escalones": [e.proveedor.modelo for e in guardian.escalones],
            "responde": actual.modelo,
            "motivo": guardian.motivo if actual is not guardian.principal else "",
        }
    if guardian.activo:
        salud_["tope"] = {
            "gasto_hoy_usd": round(guardian.gastado_hoy(), 6),
            "limite_usd": guardian.tope_usd,
            "superado": guardian.superado(),
        }
    return salud_


# auto_error=False: la decisión la toma Acceso (que la llave sea opcional si no hay llaves).
# Además, /docs muestra el botón "Authorize" para probar con la llave.
_bearer = HTTPBearer(auto_error=False, description="La llave de AGENTE_LLAVES (solo si está configurada)")


def verificar_acceso(
    request: Request, credenciales: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
) -> None:
    """Corre antes de validar el cuerpo: una petición rechazada nunca llega al modelo."""
    acceso: Acceso = request.app.state.acceso
    ip = request.client.host if request.client else "desconocida"
    rechazo = acceso.revisar(credenciales.credentials if credenciales else None, ip)
    if rechazo is None:
        return
    telemetria.instrumentos().rechazos.add(1, {"motivo": rechazo.motivo})
    encabezados = {"WWW-Authenticate": "Bearer"} if rechazo.estado == 401 else {}
    if rechazo.reintentar_en:
        encabezados["Retry-After"] = str(rechazo.reintentar_en)
    raise HTTPException(status_code=rechazo.estado, detail=rechazo.detalle, headers=encabezados)


@app.post("/chat", response_model=RespuestaChat, dependencies=[Depends(verificar_acceso)])
async def chat(peticion: PeticionChat, request: Request) -> dict[str, Any]:
    agente: Agente = request.app.state.agente
    try:
        resultado = await agente.responder(peticion.mensaje, peticion.conversacion_id)
    except ErrorProveedor as error:
        raise HTTPException(status_code=503, detail="El modelo no está disponible. Intenta de nuevo.") from error
    return resultado.como_dict()


# Para la consola web. Sin llave, como /salud: solo devuelven agregados y trazas, no
# llaman al modelo, y las consultas a Prometheus y Tempo son fijas.
@app.get("/resumen")
async def resumen(request: Request) -> dict[str, Any]:
    """Señales doradas de los últimos 30 min, SLO de disponibilidad y gasto, desde Prometheus."""
    fuente: Resumen = request.app.state.resumen
    return await asyncio.to_thread(fuente.resumen)


@app.get("/trazas/{trace_id}")
async def traza(request: Request, trace_id: Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]) -> dict[str, Any]:
    """Los spans de una conversación, listos para dibujar la cascada."""
    fuente: Resumen = request.app.state.resumen
    try:
        datos = await asyncio.to_thread(fuente.traza, trace_id)
    except ErrorFuente as error:
        raise HTTPException(status_code=503, detail=f"Tempo no está disponible: {error}") from error
    if datos is None:
        raise HTTPException(status_code=404, detail="La traza aún no llega a Tempo (tarda unos 10 s).")
    return datos
