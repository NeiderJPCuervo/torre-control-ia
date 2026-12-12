"""Control de acceso a /chat: llave de API y límite de peticiones por cliente.

Con un proveedor de pago (Claude), cada /chat cuesta dinero: quien llegue al puerto
del agente puede gastar tus créditos. Dos defensas independientes:

- Llave de API (AGENTE_LLAVES): sin una llave válida, 401 y el modelo nunca se llama.
  Admite varias, separadas por comas, para rotarlas sin cortar el servicio: agregas
  la nueva, cambias los clientes y luego quitas la vieja.
- Límite por cliente (LIMITE_POR_MINUTO): un "token bucket" por llave (o por IP si no
  hay llaves). Cada cliente tiene un balde con N fichas que se rellena a N por minuto;
  cada petición gasta una. Con el balde vacío, 429 y el header Retry-After.

Las dos vienen apagadas por defecto para que el entorno local y las pruebas de carga
funcionen igual que antes. Enciéndelas en cualquier despliegue que no sea 127.0.0.1.
"""

from __future__ import annotations

import hashlib
import hmac
import math
import time
from collections.abc import Callable
from dataclasses import dataclass

# Tope de clientes recordados, para que un atacante con muchas IP no llene la memoria.
MAX_CLIENTES = 10_000


@dataclass
class _Balde:
    fichas: float
    actualizado: float


class Limitador:
    """Token bucket por cliente, en memoria (una sola réplica del agente)."""

    def __init__(self, por_minuto: int, reloj: Callable[[], float] = time.monotonic) -> None:
        self.capacidad = float(por_minuto)  # ráfaga máxima permitida
        self.por_segundo = por_minuto / 60.0
        self._reloj = reloj
        self._baldes: dict[str, _Balde] = {}

    def espera(self, cliente: str) -> float:
        """Gasta una ficha del cliente. Devuelve 0 si puede pasar, o los segundos que debe esperar."""
        ahora = self._reloj()
        balde = self._baldes.get(cliente)
        if balde is None:
            self._hacer_espacio(ahora)
            balde = self._baldes[cliente] = _Balde(self.capacidad, ahora)
        else:
            transcurrido = ahora - balde.actualizado
            balde.fichas = min(self.capacidad, balde.fichas + transcurrido * self.por_segundo)
            balde.actualizado = ahora
        if balde.fichas >= 1:
            balde.fichas -= 1
            return 0.0
        return (1 - balde.fichas) / self.por_segundo

    def _hacer_espacio(self, ahora: float) -> None:
        if len(self._baldes) < MAX_CLIENTES:
            return
        # Primero los que ya se rellenaron del todo (no han pedido nada en un buen rato):
        # olvidarlos no cambia nada, porque volverían con el balde lleno.
        lleno = self.capacidad / self.por_segundo
        self._baldes = {c: b for c, b in self._baldes.items() if ahora - b.actualizado < lleno}
        while len(self._baldes) >= MAX_CLIENTES:
            self._baldes.pop(next(iter(self._baldes)))  # el más antiguo


class Acceso:
    """Decide si una petición a /chat pasa. Resultado: None (pasa) o un Rechazo."""

    def __init__(self, llaves: tuple[str, ...], limite_por_minuto: int, reloj: Callable[[], float] = time.monotonic):
        self._llaves = tuple(llave.encode() for llave in llaves if llave)
        self.limitador = Limitador(limite_por_minuto, reloj) if limite_por_minuto > 0 else None

    @property
    def exige_llave(self) -> bool:
        return bool(self._llaves)

    def revisar(self, llave: str | None, ip: str) -> Rechazo | None:
        cliente = f"ip:{ip}"
        if self._llaves:
            if not llave:
                return Rechazo(401, "sin_llave", "Falta la llave: envía el header Authorization: Bearer <llave>.")
            # compare_digest tarda lo mismo acierte o no en qué letra falla: así un atacante
            # no puede adivinar la llave midiendo el tiempo de respuesta.
            if not any(hmac.compare_digest(llave.encode(), valida) for valida in self._llaves):
                return Rechazo(401, "llave_invalida", "La llave no es válida.")
            # Por llave y no por IP: detrás de un proxy todas las IP se ven iguales.
            # Se guarda un resumen, nunca la llave en claro.
            cliente = "llave:" + hashlib.sha256(llave.encode()).hexdigest()[:16]
        if self.limitador:
            segundos = self.limitador.espera(cliente)
            if segundos > 0:
                return Rechazo(
                    429,
                    "limite",
                    "Demasiadas peticiones: espera un momento.",
                    reintentar_en=max(1, math.ceil(segundos)),
                )
        return None


@dataclass(frozen=True)
class Rechazo:
    estado: int
    motivo: str  # sin_llave, llave_invalida o limite (etiqueta de la métrica)
    detalle: str
    reintentar_en: int | None = None
