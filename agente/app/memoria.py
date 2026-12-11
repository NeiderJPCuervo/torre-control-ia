"""Memoria de conversación: el historial de cada conversacion_id.

Sin memoria, cada mensaje empieza de cero y "¿y cuánto cuesta?" no tiene sentido.
Con memoria, el agente le pasa al modelo los últimos turnos de la conversación.

Qué se guarda: solo el texto de cada turno (lo que preguntó el usuario y lo que
respondió el agente). Las llamadas a herramientas de turnos anteriores no: el modelo
vuelve a consultar si necesita un dato fresco (el stock pudo cambiar) y el contexto
no crece con JSON viejo.

Tres límites, para que la memoria no se vuelva un problema de costo ni de RAM
(OWASP LLM10, consumo sin límites):

- max_mensajes: solo los últimos N mensajes van al modelo. Cada turno extra son
  tokens de entrada que se pagan en cada paso.
- ttl_s: una conversación sin actividad durante ese tiempo se olvida.
- max_conversaciones: si hay más, se olvida la que lleva más tiempo quieta.

Vive en la RAM del proceso: si el agente se reinicia, las conversaciones se pierden,
y con varias réplicas (Kubernetes) cada una tiene su propia memoria. Para eso se
usaría Redis; aquí basta con una réplica y es más fácil de entender.
"""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field

from .proveedores import Mensaje


@dataclass
class _Conversacion:
    mensajes: list[Mensaje] = field(default_factory=list)
    ultima_vez: float = 0.0


class Memoria:
    def __init__(
        self,
        max_mensajes: int = 10,
        ttl_s: float = 1800.0,
        max_conversaciones: int = 1000,
        reloj: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_mensajes = max_mensajes
        self.ttl_s = ttl_s
        self.max_conversaciones = max_conversaciones
        self._reloj = reloj
        # Ordenadas de la menos a la más reciente: la primera es la que se olvida.
        self._conversaciones: OrderedDict[str, _Conversacion] = OrderedDict()

    @property
    def activa(self) -> bool:
        # Un turno son dos mensajes (pregunta y respuesta): con menos no hay nada que recordar.
        return self.max_mensajes >= 2

    def __len__(self) -> int:
        self._olvidar_vencidas()
        return len(self._conversaciones)

    def historial(self, conversacion_id: str) -> list[Mensaje]:
        """Los últimos mensajes de la conversación (copia), o una lista vacía."""
        self._olvidar_vencidas()
        conversacion = self._conversaciones.get(conversacion_id)
        return list(conversacion.mensajes) if conversacion else []

    def guardar(self, conversacion_id: str, pregunta: str, respuesta: str) -> None:
        if not self.activa:
            return
        self._olvidar_vencidas()
        conversacion = self._conversaciones.pop(conversacion_id, None) or _Conversacion()
        conversacion.mensajes += [Mensaje("usuario", pregunta), Mensaje("asistente", respuesta)]
        # Se recorta por turnos completos: la conversación que va al modelo siempre empieza
        # con una pregunta del usuario (la API de Claude lo exige).
        sobran = len(conversacion.mensajes) - (self.max_mensajes - self.max_mensajes % 2)
        del conversacion.mensajes[: max(0, sobran)]
        conversacion.ultima_vez = self._reloj()
        self._conversaciones[conversacion_id] = conversacion  # al final: la más reciente
        while len(self._conversaciones) > self.max_conversaciones:
            self._conversaciones.popitem(last=False)

    def _olvidar_vencidas(self) -> None:
        limite = self._reloj() - self.ttl_s
        while self._conversaciones:
            conversacion = next(iter(self._conversaciones.values()))
            if conversacion.ultima_vez > limite:
                break
            self._conversaciones.popitem(last=False)
