"""Proveedor de LLM con la API de Claude (Anthropic), usando el SDK oficial `anthropic`.

Credenciales: el SDK las busca solo. En Docker se usa la variable ANTHROPIC_API_KEY, que
vive en .env (fuera del repo); en tu equipo también sirve `ant auth login`. Nunca van en
el código.

Tokens y costo reales. Los tokens los cuenta la API (usage), no una estimación. Claude
cobra cuatro tarifas: entrada normal, lectura de la caché, escritura en la caché y salida
(que incluye el razonamiento). Cada llamada devuelve esas cuentas separadas en `consumos`
y el agente cobra cada una a su precio de costos.toml.

Caché del prompt. El catálogo de herramientas y el prompt del sistema son iguales en todas
las llamadas (unos 1.000 tokens), así que llevan un punto de caché propio: una solicitud
puede leerlos de la caché de la anterior si llega antes de 5 minutos. Un segundo punto,
automático, va al final de la conversación: en el bucle del agente cada paso lee de la
caché lo que el paso anterior ya envió. Leer de la caché cuesta 0,05x la entrada normal en
Claude Opus 5.5; escribir en ella, 1,25x.

Razonamiento. Claude Opus 5.5 siempre razona antes de responder (adaptive thinking) y su
profundidad se regula con `effort`. Para un asistente de tienda basta "low", que además
cuida el SLO de latencia. Los bloques de razonamiento vuelven sin cambios en el siguiente
paso del bucle (Mensaje.crudo): la API no acepta un historial editado.

Rechazos. Si los filtros de seguridad de Claude declinan una solicitud, la API la reintenta
sola en el modelo que Anthropic recomienda para ese caso (fallbacks="default"). Si aun así
se rechaza, el usuario recibe una respuesta fija y el span lo registra.

Trazas. El SDK emite su propio span por cada llamada a la API, con el proveedor de
OpenTelemetry que ya registra el agente, y queda dentro del span "chat". Las métricas de
tokens y costo salen solo del agente, así que no se cuentan dos veces.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import anthropic

from .base import Consumo, ErrorProveedor, LlamadaHerramienta, Mensaje, RespuestaLLM

# Reintento en otro modelo cuando Claude rechaza por seguridad (beta de la API).
BETAS = ["server-side-fallback-2026-07-01"]
RESPUESTA_RECHAZO = "No puedo ayudarte con eso. Puedo darte precios, disponibilidad, pedidos y políticas de la tienda."
CACHE = {"type": "ephemeral"}  # TTL de 5 minutos
ESFUERZOS = ("low", "medium", "high", "xhigh", "max")


def mensajes_claude(mensajes: list[Mensaje]) -> list[dict[str, Any]]:
    """Conversación propia → mensajes de la API de Claude (user, assistant, tool_result)."""
    salida: list[dict[str, Any]] = []
    for m in mensajes:
        if m.rol == "usuario":
            salida.append({"role": "user", "content": m.contenido})
        elif m.rol == "asistente":
            # Lo que devolvió Claude va tal cual: incluye sus bloques de razonamiento.
            contenido = m.crudo if m.crudo is not None else _bloques_asistente(m)
            salida.append({"role": "assistant", "content": contenido})
        else:  # resultado de una herramienta
            bloque: dict[str, Any] = {"type": "tool_result", "tool_use_id": m.id_llamada or "", "content": m.contenido}
            if m.es_error:
                bloque["is_error"] = True
            # Todos los resultados de un mismo turno van juntos en un solo mensaje.
            anterior = salida[-1] if salida else None
            if anterior and anterior["role"] == "user" and isinstance(anterior["content"], list):
                anterior["content"].append(bloque)
            else:
                salida.append({"role": "user", "content": [bloque]})
    return salida


def _bloques_asistente(m: Mensaje) -> list[dict[str, Any]]:
    bloques: list[dict[str, Any]] = [{"type": "text", "text": m.contenido}] if m.contenido else []
    bloques += [{"type": "tool_use", "id": ll.id, "name": ll.nombre, "input": ll.argumentos} for ll in m.llamadas]
    return bloques


def consumos(uso: Any, modelo_pedido: str, modelo_respuesta: str) -> list[Consumo]:
    """Lo que factura una llamada, por modelo y por tarifa.

    Si hubo reintento en otro modelo, usage.iterations trae una entrada por intento y el
    usage de arriba solo cubre el último. Se cobran todos los intentos, cada uno con el
    precio de su modelo. Es una cota superior: un rechazo antes de generar nada puede no
    facturarse, según su categoría.
    """
    intentos = [i for i in (uso.iterations or []) if i.type in ("message", "fallback_message")]
    if not intentos:
        return [
            Consumo(
                modelo=modelo_respuesta,
                entrada=uso.input_tokens,
                salida=uso.output_tokens,
                cache_lectura=uso.cache_read_input_tokens or 0,
                cache_escritura=uso.cache_creation_input_tokens or 0,
            )
        ]
    return [
        Consumo(
            modelo=i.model or modelo_pedido,
            entrada=i.input_tokens,
            salida=i.output_tokens,
            cache_lectura=i.cache_read_input_tokens,
            cache_escritura=i.cache_creation_input_tokens,
        )
        for i in intentos
    ]


class ProveedorClaude:
    # Valor de gen_ai.provider.name para Anthropic en las convenciones de OpenTelemetry.
    nombre = "anthropic"
    # Usa el prompt del agente: Claude sigue bien las instrucciones en español.
    sistema = None

    def __init__(
        self,
        modelo: str,
        esfuerzo: str = "low",
        max_tokens: int = 4096,
        timeout_s: float = 60.0,
        cliente: Any = None,
    ) -> None:
        if esfuerzo not in ESFUERZOS:
            raise ValueError(f"CLAUDE_ESFUERZO={esfuerzo!r} no es válido. Usa uno de: {', '.join(ESFUERZOS)}")
        self.modelo = modelo
        self.esfuerzo = esfuerzo
        self.max_tokens = max_tokens
        # El SDK reintenta solo (2 veces) los errores pasajeros: 429, 5xx y cortes de red.
        self._cliente = cliente or anthropic.AsyncAnthropic(timeout=timeout_s, max_retries=2)

    async def generar(self, sistema: str, mensajes: list[Mensaje], herramientas: list[dict[str, Any]]) -> RespuestaLLM:
        try:
            # Los parámetros van como dicts simples, no como los TypedDict del SDK: mypy no los
            # puede emparejar con las sobrecargas de create(). El SDK los valida al enviar y
            # las pruebas de test_claude.py cubren la forma de la petición.
            mensaje = await self._cliente.beta.messages.create(  # type: ignore[call-overload]
                model=self.modelo,
                max_tokens=self.max_tokens,
                # El orden de la caché es herramientas → sistema → mensajes: este punto cubre los dos primeros.
                system=[{"type": "text", "text": sistema, "cache_control": CACHE}],
                tools=herramientas,
                messages=mensajes_claude(mensajes),
                cache_control=CACHE,  # punto automático al final de la conversación
                output_config={"effort": self.esfuerzo},
                betas=BETAS,
                fallbacks="default",
            )
        except anthropic.AuthenticationError as error:
            raise ErrorProveedor("Anthropic rechazó la credencial: revisa ANTHROPIC_API_KEY en .env.") from error
        except anthropic.PermissionDeniedError as error:
            raise ErrorProveedor(f"La credencial no tiene permiso para usar {self.modelo}.") from error
        except anthropic.NotFoundError as error:
            raise ErrorProveedor(f"Anthropic no encuentra el modelo {self.modelo}: revisa CLAUDE_MODELO.") from error
        except anthropic.RateLimitError as error:
            raise ErrorProveedor("Anthropic limitó las solicitudes (HTTP 429) aun después de reintentar.") from error
        except anthropic.APIStatusError as error:
            # 400 (p. ej. sin saldo), 500, 529 (sobrecarga)... El mensaje de la API dice qué pasó.
            raise ErrorProveedor(f"Anthropic respondió HTTP {error.status_code}: {error.message}"[:300]) from error
        except anthropic.APIConnectionError as error:  # incluye el timeout
            raise ErrorProveedor(f"No hay conexión con la API de Anthropic: {error}") from error
        except TypeError as error:
            # Así avisa el SDK cuando no encuentra ninguna credencial.
            if "authentication" not in str(error):
                raise
            raise ErrorProveedor(
                "Falta la credencial de Anthropic: define ANTHROPIC_API_KEY en .env o corre `ant auth login`."
            ) from error
        return self._respuesta(mensaje)

    def _respuesta(self, mensaje: Any) -> RespuestaLLM:
        texto = "".join(b.text for b in mensaje.content if b.type == "text")
        llamadas = [
            LlamadaHerramienta(id=b.id, nombre=b.name, argumentos=b.input if isinstance(b.input, dict) else {})
            for b in mensaje.content
            if b.type == "tool_use"
        ]
        motivo = mensaje.stop_reason or "end_turn"
        atributos = self._atributos(mensaje)
        if motivo == "refusal":
            # Un rechazo puede cortar el texto o una llamada a mitad: no se usa nada de eso.
            texto, llamadas = RESPUESTA_RECHAZO, []
            if mensaje.stop_details and mensaje.stop_details.category:
                atributos["claude.rechazo_categoria"] = mensaje.stop_details.category
        elif motivo == "max_tokens" and llamadas:
            # Los argumentos de la última llamada pueden estar incompletos: no se ejecutan.
            raise ErrorProveedor(f"Claude llegó a max_tokens ({self.max_tokens}) a mitad de una llamada a herramienta")

        detalle = consumos(mensaje.usage, self.modelo, mensaje.model)
        return RespuestaLLM(
            texto=texto,
            llamadas=llamadas,
            tokens_entrada=sum(c.entrada + c.cache_lectura + c.cache_escritura for c in detalle),
            tokens_salida=sum(c.salida for c in detalle),
            modelo=mensaje.model,
            motivo_fin=motivo,
            atributos=atributos,
            consumos=detalle,
            crudo=mensaje.content,
        )

    def _atributos(self, mensaje: Any) -> dict[str, Any]:
        uso = mensaje.usage
        atributos: dict[str, Any] = {
            "gen_ai.response.id": mensaje.id,
            # Nombres de las convenciones GenAI para los tokens de la caché.
            "gen_ai.usage.cache_read.input_tokens": uso.cache_read_input_tokens or 0,
            "gen_ai.usage.cache_creation.input_tokens": uso.cache_creation_input_tokens or 0,
            "claude.esfuerzo": self.esfuerzo,
        }
        if uso.output_tokens_details is not None:
            # Parte de la salida que fue razonamiento: se cobra, aunque no se vea.
            atributos["claude.razonamiento_tokens"] = uso.output_tokens_details.thinking_tokens
        if servido := _modelo_de_respaldo(uso.iterations or []):
            atributos["claude.fallback_modelo"] = servido
        # Identificador de la solicitud: es lo que pide el soporte de Anthropic.
        if request_id := getattr(mensaje, "_request_id", None):
            atributos["claude.request_id"] = request_id
        return atributos


def _modelo_de_respaldo(intentos: Iterable[Any]) -> str | None:
    return next((i.model for i in intentos if i.type == "fallback_message"), None)
