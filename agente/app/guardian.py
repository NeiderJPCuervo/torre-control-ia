"""Guardián del gasto: el tope diario, el freno de mano de FinOps.

Cada llamada al modelo de pago suma su costo al gasto del día. Si el gasto del día
llega a TOPE_DIARIO_USD, el agente deja de usar el proveedor de pago y responde con
el de respaldo (el simulado) hasta la medianoche, hora de Colombia. Al día siguiente
vuelve solo al proveedor de pago.

El gasto se guarda en SQLite (GASTO_RUTA), así reiniciar el agente no borra la cuenta
ni salta el tope. El tope se revisa antes de cada solicitud: una solicitud que ya
empezó termina con el mismo modelo, así que el gasto puede pasar el tope por lo que
cuesten las solicitudes en curso.

Para la alerta, el agente publica tres gauges: el gasto de hoy, el tope y si está
superado (0 o 1). La regla torre-tope-diario avisa por Telegram cuando pasa a 1.
"""

from __future__ import annotations

import functools
import logging
import sqlite3
from collections.abc import Callable, Iterable, Iterator
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from opentelemetry import metrics
from opentelemetry.metrics import CallbackOptions, Observation

from .proveedores import Proveedor

log = logging.getLogger(__name__)

# Colombia no tiene horario de verano: UTC-5 todo el año. Así no hace falta tzdata en la imagen.
ZONA = timezone(timedelta(hours=-5), "COT")


class GastoDiario:
    """Gasto acumulado por día (USD), en SQLite."""

    def __init__(self, ruta: Path) -> None:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        self._ruta = ruta
        with self._conexion() as db:
            db.execute("CREATE TABLE IF NOT EXISTS gasto (dia TEXT PRIMARY KEY, usd REAL NOT NULL)")

    @contextmanager
    def _conexion(self) -> Iterator[sqlite3.Connection]:
        """Abre la base, hace commit (o rollback si algo falla) y la cierra.

        El `with` de una conexión sqlite3 solo hace commit: no la cierra. Sin closing(),
        Python 3.13 avisa con ResourceWarning y pytest (filterwarnings = error) falla.
        """
        with closing(sqlite3.connect(self._ruta)) as db, db:
            yield db

    def total(self, dia: str) -> float:
        with self._conexion() as db:
            fila = db.execute("SELECT usd FROM gasto WHERE dia = ?", (dia,)).fetchone()
        return fila[0] if fila else 0.0

    def sumar(self, dia: str, usd: float) -> float:
        with self._conexion() as db:
            db.execute(
                "INSERT INTO gasto (dia, usd) VALUES (?, ?) ON CONFLICT(dia) DO UPDATE SET usd = usd + excluded.usd",
                (dia, usd),
            )
            return float(db.execute("SELECT usd FROM gasto WHERE dia = ?", (dia,)).fetchone()[0])


class Guardian:
    """Decide qué proveedor atiende cada solicitud y lleva la cuenta del gasto."""

    def __init__(
        self,
        principal: Proveedor,
        respaldo: Proveedor | None = None,
        tope_diario_usd: float = 0.0,
        gasto: GastoDiario | None = None,
        reloj: Callable[[], datetime] = lambda: datetime.now(ZONA),
    ) -> None:
        self.principal = principal
        self.respaldo = respaldo
        # Sin respaldo, sin tope o sin dónde guardar el gasto, no hay nada que vigilar.
        self.tope_usd = tope_diario_usd if respaldo is not None and gasto is not None else 0.0
        self._gasto = gasto
        self._reloj = reloj
        self._dia = ""
        self._gastado = 0.0
        self._avisado = False
        self._al_dia()
        _registrar_metricas()
        global _activo
        _activo = self

    @property
    def activo(self) -> bool:
        return self.tope_usd > 0

    def gastado_hoy(self) -> float:
        self._al_dia()
        return self._gastado

    def superado(self) -> bool:
        return self.activo and self.gastado_hoy() >= self.tope_usd

    def proveedor(self) -> Proveedor:
        """El proveedor para la próxima solicitud."""
        if self.superado():
            assert self.respaldo is not None
            return self.respaldo
        return self.principal

    def registrar(self, proveedor: Proveedor, costo_usd: float) -> None:
        """Suma el costo de una llamada. Solo cuenta el gasto real del proveedor principal."""
        if not self.activo or proveedor is not self.principal or costo_usd <= 0:
            return
        assert self._gasto is not None
        self._al_dia()
        self._gastado = self._gasto.sumar(self._dia, costo_usd)
        if self._gastado >= self.tope_usd and not self._avisado:
            self._avisado = True
            log.warning(
                "Tope diario superado: %.4f de %.2f USD. Hasta la medianoche responde %s en lugar de %s.",
                self._gastado,
                self.tope_usd,
                self.respaldo.nombre if self.respaldo else "?",
                self.principal.modelo,
                extra={"evento": "tope_superado", "gasto_usd": self._gastado, "tope_usd": self.tope_usd},
            )

    def _al_dia(self) -> None:
        """Al cambiar de día, el gasto vuelve a 0 y el proveedor principal vuelve a atender."""
        if not self.activo:
            return
        assert self._gasto is not None
        hoy = self._reloj().astimezone(ZONA).date().isoformat()
        if hoy == self._dia:
            return
        if self._avisado:
            log.info("Nuevo día (%s): vuelve %s.", hoy, self.principal.modelo, extra={"evento": "tope_reiniciado"})
        self._dia = hoy
        self._gastado = self._gasto.total(hoy)
        self._avisado = self._gastado >= self.tope_usd


# --- métricas para la alerta ------------------------------------------------------

# El guardián que reportan los gauges. En el agente hay uno solo; en las pruebas, el último creado.
_activo: Guardian | None = None


def _observar(valor: Callable[[Guardian], float]) -> Callable[[CallbackOptions], Iterable[Observation]]:
    def callback(_opciones: CallbackOptions) -> Iterable[Observation]:
        guardian = _activo
        if guardian is None or not guardian.activo:
            return []
        return [Observation(valor(guardian), {"gen_ai.provider.name": guardian.principal.nombre})]

    return callback


@functools.cache
def _registrar_metricas() -> None:
    # Se registran una sola vez por proceso, como el latido (telemetria.py).
    from .telemetria import ALCANCE

    meter = metrics.get_meter(ALCANCE)
    meter.create_observable_gauge(
        "agente.tope.gasto_hoy.usd",
        callbacks=[_observar(lambda g: g.gastado_hoy())],
        description="Gasto real del día en el proveedor de pago (USD, hora de Colombia)",
    )
    meter.create_observable_gauge(
        "agente.tope.limite.usd",
        callbacks=[_observar(lambda g: g.tope_usd)],
        description="Tope de gasto diario configurado (TOPE_DIARIO_USD)",
    )
    meter.create_observable_gauge(
        "agente.tope.superado",
        callbacks=[_observar(lambda g: 1.0 if g.superado() else 0.0)],
        description="1 si se superó el tope y el agente responde con el respaldo",
    )
