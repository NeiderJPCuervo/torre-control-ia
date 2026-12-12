"""Guardián: elige qué modelo atiende cada solicitud y baja de escalón cuando hace falta.

Los proveedores forman una escalera, del mejor al más barato. Por ejemplo:

    claude-opus-5-5  →  claude-haiku-5-5  →  ollama  →  simulado

El guardián baja de escalón por dos motivos, y vuelve a subir solo:

1. **Presupuesto.** Cada llamada a un modelo de pago suma su costo al gasto del día
   (SQLite, hora de Colombia). Al pasar el 80 % de TOPE_DIARIO_USD baja un escalón
   (de Opus a Haiku, que cuesta 40 veces menos); al llegar al 100 %, salta al primer
   escalón gratis (Ollama o el simulado). A medianoche el gasto vuelve a 0.
2. **SLO.** Mira las últimas solicitudes del escalón actual. Si fallan demasiadas o el
   p95 de latencia pasa el objetivo, baja un escalón: es mejor responder con un modelo
   más simple que con un error. Tras un enfriamiento vuelve a probar el de arriba.

El escalón se decide antes de cada solicitud: una solicitud que ya empezó termina con
el mismo modelo. Por eso el gasto puede pasar el tope por lo que cuesten las que están
en curso, y una solicitud lenta cuenta para el escalón que la atendió.

Cada cambio queda en un log (evento=guardian_cambio) y en los gauges agente.guardian.*
y agente.tope.*, que vigilan las alertas torre-guardian-degradado y torre-tope-diario.
"""

from __future__ import annotations

import contextlib
import functools
import logging
import math
import random
import sqlite3
import threading
from collections import deque
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

from opentelemetry import metrics
from opentelemetry.metrics import CallbackOptions, Observation

from .config import Config
from .proveedores import Proveedor, crear_proveedor

log = logging.getLogger(__name__)

# Colombia no tiene horario de verano: UTC-5 todo el año. Así no hace falta tzdata en la imagen.
ZONA = timezone(timedelta(hours=-5), "COT")
# Fracción del tope a partir de la cual se ahorra bajando un escalón.
AHORRO = 0.8
# Proveedores sin factura por token: no cuentan para el tope.
GRATIS = {"simulado", "ollama"}
HAIKU = "claude-haiku-5-5"


class GastoDiario:
    """Gasto acumulado por día (USD), en SQLite."""

    def __init__(self, ruta: Path) -> None:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        self._ruta = ruta
        with self._conexion() as db:
            db.execute("CREATE TABLE IF NOT EXISTS gasto (dia TEXT PRIMARY KEY, usd REAL NOT NULL)")

    @contextlib.contextmanager
    def _conexion(self) -> Iterator[sqlite3.Connection]:
        """Una conexión por operación: confirma la transacción y la cierra (sqlite3 no la cierra solo)."""
        with contextlib.closing(sqlite3.connect(self._ruta)) as db, db:
            yield db

    def total(self, dia: str) -> float:
        with self._conexion() as db:
            fila = db.execute("SELECT usd FROM gasto WHERE dia = ?", (dia,)).fetchone()
        return float(fila[0]) if fila else 0.0

    def sumar(self, dia: str, usd: float) -> float:
        with self._conexion() as db:
            db.execute(
                "INSERT INTO gasto (dia, usd) VALUES (?, ?) ON CONFLICT(dia) DO UPDATE SET usd = usd + excluded.usd",
                (dia, usd),
            )
            return float(db.execute("SELECT usd FROM gasto WHERE dia = ?", (dia,)).fetchone()[0])


@dataclass(frozen=True)
class Escalon:
    proveedor: Proveedor
    de_pago: bool  # cuenta para el tope de gasto


@dataclass(frozen=True)
class PoliticaSLO:
    """Cuándo bajar de escalón por la salud de las respuestas."""

    ventana: int = 20  # últimas solicitudes que mira
    minimo: int = 10  # no decide con menos muestras
    max_errores: float = 0.25  # fracción de errores que hace bajar (el SLO pide < 1 %, esto es una emergencia)
    latencia_p95_s: float = 3.0  # objetivo de latencia del SLO; 0 = no mira la latencia
    enfriamiento_s: float = 300.0  # tiempo en el escalón de abajo antes de volver a probar


class Guardian:
    def __init__(
        self,
        escalones: Sequence[Escalon] | Proveedor,
        tope_diario_usd: float = 0.0,
        gasto: GastoDiario | None = None,
        reloj: Callable[[], datetime] = lambda: datetime.now(ZONA),
        slo: PoliticaSLO | None = None,
    ) -> None:
        if not isinstance(escalones, Sequence):
            escalones = [Escalon(escalones, de_pago=False)]
        if not escalones:
            raise ValueError("El guardián necesita al menos un proveedor")
        self.escalones = list(escalones)
        hay_gratis = any(not e.de_pago for e in self.escalones[1:])
        # Sin un escalón gratis al que saltar o sin dónde guardar el gasto, no hay tope.
        self.tope_usd = tope_diario_usd if hay_gratis and gasto is not None else 0.0
        self._gasto = gasto
        self._reloj = reloj
        self.slo = slo if len(self.escalones) > 1 else None
        self._dia = ""
        self._gastado = 0.0
        self._avisado = False
        self._nivel_slo = 0
        self._desde = 0.0  # cuándo bajó por SLO (segundos)
        self._muestras: deque[tuple[bool, float]] = deque(maxlen=self.slo.ventana if self.slo else 1)
        self._nivel = 0
        self._recuperando = False
        self.motivo = ""
        # Las solicitudes corren en el bucle de asyncio, pero los gauges se leen desde el hilo
        # del exportador de métricas: el candado evita que los dos cambien el estado a la vez.
        self._candado = threading.RLock()
        self._al_dia()
        _registrar_metricas()
        global _activo
        _activo = self

    # --- consultas ------------------------------------------------------------------

    @property
    def principal(self) -> Proveedor:
        return self.escalones[0].proveedor

    @property
    def respaldo(self) -> Proveedor:
        return self.escalones[-1].proveedor

    @property
    def activo(self) -> bool:
        """True si hay tope de gasto."""
        return self.tope_usd > 0

    @property
    def vigila(self) -> bool:
        """True si hay más de un escalón: el guardián puede cambiar de modelo."""
        return len(self.escalones) > 1

    def gastado_hoy(self) -> float:
        with self._candado:
            self._al_dia()
            return self._gastado

    def superado(self) -> bool:
        return self.activo and self.gastado_hoy() >= self.tope_usd

    def nivel(self) -> int:
        """Escalón que atiende ahora (0 = el principal)."""
        with self._candado:
            self._recuperar()
            nivel = min(max(self._nivel_presupuesto(), self._nivel_slo), len(self.escalones) - 1)
            if nivel != self._nivel:
                self._anunciar(nivel)
            return nivel

    def proveedor(self) -> Proveedor:
        """El proveedor para la próxima solicitud."""
        return self.escalones[self.nivel()].proveedor

    # --- registro -------------------------------------------------------------------

    def registrar(self, proveedor: Proveedor, costo_usd: float) -> None:
        """Suma el costo de una llamada al modelo. Solo cuenta el gasto de los escalones de pago."""
        if not self.activo or costo_usd <= 0 or not self._de_pago(proveedor):
            return
        assert self._gasto is not None
        with self._candado:
            self._al_dia()
            self._gastado = self._gasto.sumar(self._dia, costo_usd)
            if self._gastado < self.tope_usd or self._avisado:
                return
            self._avisado = True
        log.warning(
            "Tope diario superado: %.4f de %.2f USD. Hasta la medianoche no se usan modelos de pago.",
            self._gastado,
            self.tope_usd,
            extra={"evento": "tope_superado", "gasto_usd": self._gastado, "tope_usd": self.tope_usd},
        )

    def resultado(self, proveedor: Proveedor, ok: bool, latencia_s: float) -> None:
        """Anota cómo le fue a una solicitud. Con suficientes muestras, decide si bajar."""
        if self.slo is None:
            return
        with self._candado:
            if proveedor is self.escalones[self._nivel].proveedor:  # si no, ya no es el actual
                self._evaluar(ok, latencia_s)

    def _evaluar(self, ok: bool, latencia_s: float) -> None:
        assert self.slo is not None
        self._muestras.append((ok, latencia_s))
        if len(self._muestras) < self.slo.minimo or self._nivel >= len(self.escalones) - 1:
            return
        errores = sum(not ok for ok, _ in self._muestras) / len(self._muestras)
        latencias = sorted(latencia for _, latencia in self._muestras)
        p95 = latencias[math.ceil(0.95 * len(latencias)) - 1]
        if errores > self.slo.max_errores:
            self._bajar_por_slo(f"errores: {errores:.0%} de las últimas {len(self._muestras)} solicitudes")
        elif self.slo.latencia_p95_s and p95 > self.slo.latencia_p95_s:
            self._bajar_por_slo(f"latencia p95: {p95:.1f} s (objetivo {self.slo.latencia_p95_s:g} s)")

    # --- internos -------------------------------------------------------------------

    def _de_pago(self, proveedor: Proveedor) -> bool:
        return any(e.proveedor is proveedor and e.de_pago for e in self.escalones)

    def _ahora_s(self) -> float:
        return self._reloj().timestamp()

    def _nivel_presupuesto(self) -> int:
        if not self.activo:
            return 0
        gastado = self.gastado_hoy()
        if gastado >= self.tope_usd:
            return next(i for i, e in enumerate(self.escalones) if i > 0 and not e.de_pago)
        if gastado >= AHORRO * self.tope_usd and self.escalones[1].de_pago:
            return 1  # ahorrar con el modelo barato; si el siguiente es gratis, se espera al 100 %
        return 0

    def _bajar_por_slo(self, motivo: str) -> None:
        self._nivel_slo = self._nivel + 1
        self._desde = self._ahora_s()
        self.motivo = motivo
        self.nivel()  # anuncia el cambio ya, sin esperar a la próxima solicitud

    def _recuperar(self) -> None:
        """Tras el enfriamiento, vuelve a probar el escalón de arriba."""
        if self.slo is None or self._nivel_slo == 0:
            return
        if self._ahora_s() - self._desde >= self.slo.enfriamiento_s:
            self._nivel_slo -= 1
            self._desde = self._ahora_s()
            self.motivo = "recuperación: se vuelve a probar el escalón de arriba"
            self._recuperando = True

    def _anunciar(self, nivel: int) -> None:
        anterior, nuevo = self.escalones[self._nivel].proveedor, self.escalones[nivel].proveedor
        por_presupuesto = self._nivel_presupuesto() >= nivel
        if nivel > self._nivel and por_presupuesto:
            self.motivo = f"presupuesto: {self._gastado:.4f} de {self.tope_usd:.2f} USD hoy"
        elif nivel < self._nivel and not self._recuperando:
            self.motivo = "nuevo día: hay presupuesto otra vez"
        # Si no, el motivo ya lo dejó el SLO (_bajar_por_slo o _recuperar).
        self._recuperando = False
        self._nivel = nivel
        self._muestras.clear()  # el escalón nuevo empieza con la ventana limpia
        log.log(
            logging.WARNING if nivel > 0 else logging.INFO,
            "Guardián: %s → %s (%s)",
            anterior.modelo,
            nuevo.modelo,
            self.motivo,
            extra={"evento": "guardian_cambio", "nivel": nivel, "modelo": nuevo.modelo, "motivo": self.motivo},
        )

    def _al_dia(self) -> None:
        """Al cambiar de día, el gasto vuelve a 0."""
        if not self.activo:
            return
        assert self._gasto is not None
        hoy = self._reloj().astimezone(ZONA).date().isoformat()
        if hoy == self._dia:
            return
        self._dia = hoy
        self._gastado = self._gasto.total(hoy)
        self._avisado = self._gastado >= self.tope_usd


# --- construcción desde la configuración ---------------------------------------------


def escalera(config: Config) -> list[str]:
    """Los escalones como texto: "claude:<modelo>", "ollama[:<modelo>]" o "simulado"."""
    if config.guardian_cadena:
        return [paso.strip() for paso in config.guardian_cadena.split(",") if paso.strip()]
    if config.proveedor == "claude":
        pasos = [f"claude:{config.claude_modelo}"]
        if config.claude_modelo != HAIKU:
            pasos.append(f"claude:{HAIKU}")
        return [*pasos, "simulado"]
    # Simulado u Ollama solos: Ollama no cumple el SLO de latencia en CPU (ADR 0003) y el
    # guardián lo cambiaría enseguida. Para usarlo en una escalera, ponlo en GUARDIAN_CADENA.
    return [config.proveedor]


def _proveedor(paso: str, config: Config, azar: random.Random) -> Proveedor:
    nombre, _, modelo = paso.partition(":")
    if nombre == "claude":
        return crear_proveedor(replace(config, proveedor="claude", claude_modelo=modelo or config.claude_modelo), azar)
    if nombre == "ollama":
        return crear_proveedor(replace(config, proveedor="ollama", ollama_modelo=modelo or config.ollama_modelo), azar)
    if nombre == "simulado" and not modelo:
        return crear_proveedor(replace(config, proveedor="simulado"), azar)
    raise ValueError(
        f"Escalón inválido en GUARDIAN_CADENA: {paso!r}. Usa claude:<modelo>, ollama[:<modelo>] o simulado"
    )


def crear_guardian(config: Config, azar: random.Random) -> Guardian:
    escalones = [
        Escalon(p, de_pago=p.nombre not in GRATIS) for p in (_proveedor(x, config, azar) for x in escalera(config))
    ]
    if len(escalones) == 1:
        return Guardian(escalones)
    slo = PoliticaSLO(
        max_errores=config.guardian_max_errores,
        latencia_p95_s=config.guardian_latencia_s,
        enfriamiento_s=config.guardian_enfriamiento_s,
    )
    tope = config.tope_diario_usd if any(e.de_pago for e in escalones) else 0.0
    gasto = GastoDiario(config.gasto_ruta) if tope > 0 else None
    return Guardian(escalones, tope, gasto, slo=slo)


# --- métricas para las alertas ------------------------------------------------------

# El guardián que reportan los gauges. En el agente hay uno solo; en las pruebas, el último creado.
_activo: Guardian | None = None


def _observar(
    valor: Callable[[Guardian], float], condicion: Callable[[Guardian], bool]
) -> Callable[[CallbackOptions], Iterable[Observation]]:
    def callback(_opciones: CallbackOptions) -> Iterable[Observation]:
        guardian = _activo
        if guardian is None or not condicion(guardian):
            return []
        actual = guardian.escalones[guardian.nivel()].proveedor
        etiquetas = {"gen_ai.provider.name": actual.nombre, "gen_ai.request.model": actual.modelo}
        return [Observation(valor(guardian), etiquetas)]

    return callback


@functools.cache
def _registrar_metricas() -> None:
    # Se registran una sola vez por proceso, como el latido (telemetria.py).
    from .telemetria import ALCANCE

    meter = metrics.get_meter(ALCANCE)
    con_tope: Callable[[Guardian], bool] = lambda g: g.activo  # noqa: E731
    con_escalones: Callable[[Guardian], bool] = lambda g: g.vigila  # noqa: E731
    meter.create_observable_gauge(
        "agente.tope.gasto_hoy.usd",
        callbacks=[_observar(lambda g: g.gastado_hoy(), con_tope)],
        description="Gasto real del día en los modelos de pago (USD, hora de Colombia)",
    )
    meter.create_observable_gauge(
        "agente.tope.limite.usd",
        callbacks=[_observar(lambda g: g.tope_usd, con_tope)],
        description="Tope de gasto diario configurado (TOPE_DIARIO_USD)",
    )
    meter.create_observable_gauge(
        "agente.tope.superado",
        callbacks=[_observar(lambda g: 1.0 if g.superado() else 0.0, con_tope)],
        description="1 si se superó el tope y no se usan modelos de pago",
    )
    meter.create_observable_gauge(
        "agente.guardian.nivel",
        callbacks=[_observar(lambda g: float(g.nivel()), con_escalones)],
        description="Escalón que atiende (0 = el modelo principal); la etiqueta dice cuál",
    )
