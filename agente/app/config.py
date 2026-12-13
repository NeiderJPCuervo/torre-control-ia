"""Configuración leída de variables de entorno (estilo 12-factor).

Todo lo que cambia entre entornos (local, CI, Kubernetes, nube) entra por
variables de entorno; el código no cambia.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

RAIZ_AGENTE = Path(__file__).resolve().parent.parent


def _float(nombre: str, defecto: float) -> float:
    valor = os.getenv(nombre, "").strip()
    return defecto if not valor else float(valor)


def _int(nombre: str, defecto: int | None) -> int | None:
    valor = os.getenv(nombre, "").strip()
    return defecto if not valor else int(valor)


def _bool(nombre: str) -> bool:
    return os.getenv(nombre, "").strip().lower() in {"1", "true", "si", "sí", "yes"}


@dataclass(frozen=True)
class Config:
    proveedor: str = "simulado"
    db_ruta: Path = RAIZ_AGENTE / "datos" / "ferreteria.db"
    # true = db_ruta es la base real de la app de inventario: el agente solo la lee, no
    # la crea ni le agrega datos de ejemplo, y no ofrece crear pedidos.
    db_solo_lectura: bool = False
    costos_ruta: Path = RAIZ_AGENTE / "costos.toml"
    max_pasos: int = 5
    # Inyección de fallas (0.0 a 1.0): probabilidad de que falle cada llamada.
    falla_herramienta: float = 0.0
    falla_llm: float = 0.0
    # Probabilidad de que el simulador degrade una respuesta (sin fuente, cifra inventada
    # o fuga de instrucciones). Sirve para probar el evaluador de calidad.
    falla_calidad: float = 0.0
    # Multiplica las latencias simuladas. 0 = sin esperas (pruebas).
    latencia_factor: float = 1.0
    # Semilla del azar del simulador. None = distinto en cada arranque.
    semilla: int | None = None
    # Guardar el texto de las conversaciones en los logs (opt-in, como piden las
    # convenciones GenAI de OpenTelemetry). El evaluador de calidad lo necesita.
    capturar_contenido: bool = False
    # Proveedor "ollama": modelo local servido por Ollama (ver compose.yaml, perfil ollama).
    ollama_url: str = "http://ollama:11434"
    ollama_modelo: str = "qwen2.5:1.5b"
    # En CPU, una respuesta larga puede tardar decenas de segundos.
    ollama_timeout_s: float = 120.0
    # Proveedor "claude": API de Anthropic. La credencial (ANTHROPIC_API_KEY) la lee el SDK
    # directamente del entorno: no pasa por aquí ni por los logs.
    claude_modelo: str = "claude-opus-5-5"
    # Profundidad del razonamiento: low, medium, high, xhigh o max. Más alto = más lento y caro.
    claude_esfuerzo: str = "low"
    claude_max_tokens: int = 4096
    claude_timeout_s: float = 60.0
    # Tope de gasto diario en USD (hora de Colombia). Al superarlo, el agente responde con
    # el simulado hasta la medianoche. 0 = sin tope. Solo cuenta el gasto real (no el simulado).
    tope_diario_usd: float = 1.0
    # Dónde se guarda el gasto del día, para que un reinicio no lo borre.
    gasto_ruta: Path = RAIZ_AGENTE / "datos" / "gasto.db"
    # Guardián: escalera de modelos, del mejor al más barato, separados por comas. Vacío =
    # la de por defecto (con Claude: CLAUDE_MODELO, claude-haiku-5-5 y simulado).
    # Ejemplo con Ollama: claude:claude-opus-5-5,claude:claude-haiku-5-5,ollama,simulado
    guardian_cadena: str = ""
    # Baja un escalón si en las últimas 20 solicitudes fallan más de este porcentaje...
    guardian_max_errores: float = 0.25
    # ...o si su p95 de latencia pasa este objetivo en segundos (0 = no mira la latencia).
    guardian_latencia_s: float = 3.0
    # Segundos en el escalón de abajo antes de volver a probar el de arriba.
    guardian_enfriamiento_s: float = 300.0
    # Control de acceso a /chat (ver app/acceso.py). Apagado por defecto: el entorno local
    # solo escucha en 127.0.0.1. Enciéndelo en cualquier otro despliegue.
    llaves: tuple[str, ...] = ()
    limite_por_minuto: int = 0
    # Memoria de conversación (ver memoria.py): mensajes que van al modelo (0 = sin memoria),
    # segundos sin actividad antes de olvidar y máximo de conversaciones en RAM.
    historial_max_mensajes: int = 10
    historial_ttl_s: float = 1800.0
    historial_max_conversaciones: int = 1000
    # De dónde saca la consola web sus KPIs (/resumen) y sus cascadas (/trazas). Vacías =
    # la consola muestra el chat sin paneles.
    prometheus_url: str = ""
    tempo_url: str = ""

    @classmethod
    def desde_entorno(cls) -> Config:
        return cls(
            proveedor=os.getenv("PROVEEDOR", cls.proveedor).strip().lower(),
            # "or": compose pasa DB_RUTA vacía cuando no hay base real configurada.
            db_ruta=Path(os.getenv("DB_RUTA", "").strip() or cls.db_ruta),
            db_solo_lectura=_bool("DB_SOLO_LECTURA"),
            costos_ruta=Path(os.getenv("COSTOS_RUTA", str(cls.costos_ruta))),
            max_pasos=_int("MAX_PASOS", cls.max_pasos) or cls.max_pasos,
            falla_herramienta=_float("FALLA_HERRAMIENTA", cls.falla_herramienta),
            falla_llm=_float("FALLA_LLM", cls.falla_llm),
            falla_calidad=_float("FALLA_CALIDAD", cls.falla_calidad),
            latencia_factor=_float("LATENCIA_FACTOR", cls.latencia_factor),
            semilla=_int("SEMILLA", None),
            capturar_contenido=_bool("OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT"),
            ollama_url=os.getenv("OLLAMA_URL", cls.ollama_url).strip(),
            ollama_modelo=os.getenv("OLLAMA_MODELO", cls.ollama_modelo).strip(),
            ollama_timeout_s=_float("OLLAMA_TIMEOUT_S", cls.ollama_timeout_s),
            claude_modelo=os.getenv("CLAUDE_MODELO", cls.claude_modelo).strip(),
            claude_esfuerzo=os.getenv("CLAUDE_ESFUERZO", cls.claude_esfuerzo).strip().lower(),
            claude_max_tokens=_int("CLAUDE_MAX_TOKENS", cls.claude_max_tokens) or cls.claude_max_tokens,
            claude_timeout_s=_float("CLAUDE_TIMEOUT_S", cls.claude_timeout_s),
            tope_diario_usd=_float("TOPE_DIARIO_USD", cls.tope_diario_usd),
            gasto_ruta=Path(os.getenv("GASTO_RUTA", str(cls.gasto_ruta))),
            guardian_cadena=os.getenv("GUARDIAN_CADENA", cls.guardian_cadena).strip(),
            guardian_max_errores=_float("GUARDIAN_MAX_ERRORES", cls.guardian_max_errores),
            guardian_latencia_s=_float("GUARDIAN_LATENCIA_S", cls.guardian_latencia_s),
            guardian_enfriamiento_s=_float("GUARDIAN_ENFRIAMIENTO_S", cls.guardian_enfriamiento_s),
            llaves=tuple(llave.strip() for llave in os.getenv("AGENTE_LLAVES", "").split(",") if llave.strip()),
            limite_por_minuto=_int("LIMITE_POR_MINUTO", 0) or 0,
            historial_max_mensajes=_int("HISTORIAL_MAX_MENSAJES", cls.historial_max_mensajes) or 0,
            historial_ttl_s=_float("HISTORIAL_TTL_S", cls.historial_ttl_s),
            historial_max_conversaciones=_int("HISTORIAL_MAX_CONVERSACIONES", cls.historial_max_conversaciones)
            or cls.historial_max_conversaciones,
            prometheus_url=os.getenv("PROMETHEUS_URL", cls.prometheus_url).strip(),
            tempo_url=os.getenv("TEMPO_URL", cls.tempo_url).strip(),
        )
