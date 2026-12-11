"""Proveedor Claude con un cliente falso: petición, tokens, costo real, rechazos y errores.

Ninguna prueba llama a la API de Anthropic: no se gasta dinero ni hace falta credencial.
Las respuestas falsas se construyen con los tipos del propio SDK (BetaMessage), así una
prueba falla si cambia la forma de la respuesta.
"""

from __future__ import annotations

import random
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from anthropic.types.beta import BetaMessage

from app.agente import SISTEMA, Agente
from app.config import Config
from app.costos import TablaCostos
from app.datos import asegurar_base
from app.fallas import Fallas
from app.herramientas import CATALOGO, Herramientas
from app.proveedores import ErrorProveedor, LlamadaHerramienta, Mensaje, crear_proveedor
from app.proveedores.claude import RESPUESTA_RECHAZO, ProveedorClaude, mensajes_claude

MODELO = "claude-opus-5-5"
PENSAMIENTO = {"type": "thinking", "thinking": "", "signature": "firma"}


def mensaje(contenido, motivo="end_turn", modelo=MODELO, **uso) -> BetaMessage:
    usage = {
        "input_tokens": 50,
        "output_tokens": 30,
        "cache_read_input_tokens": 0,
        "cache_creation_input_tokens": 0,
        "output_tokens_details": {"thinking_tokens": 12},
        **uso,
    }
    return BetaMessage.model_validate(
        {
            "id": "msg_01",
            "type": "message",
            "role": "assistant",
            "model": modelo,
            "content": contenido,
            "stop_reason": motivo,
            "stop_sequence": None,
            "stop_details": None,
            "usage": usage,
        }
    )


def texto(t: str) -> dict:
    return {"type": "text", "text": t}


def herramienta(nombre: str, argumentos: dict, id_: str = "toolu_01") -> dict:
    return {"type": "tool_use", "id": id_, "name": nombre, "input": argumentos}


class ClaudeFalso:
    """Imita client.beta.messages.create: devuelve respuestas en orden y guarda lo que recibió."""

    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.pedidos: list[dict] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    async def _create(self, **kwargs):
        self.pedidos.append(kwargs)
        siguiente = self.respuestas.pop(0)
        if isinstance(siguiente, BaseException):
            raise siguiente
        return siguiente


def proveedor(*respuestas, **opciones) -> tuple[ProveedorClaude, ClaudeFalso]:
    falso = ClaudeFalso(*respuestas)
    return ProveedorClaude(MODELO, cliente=falso, **opciones), falso


# --- conversión de mensajes ---------------------------------------------------


def test_resultados_de_un_turno_van_juntos_y_marcan_errores():
    llamadas = [
        LlamadaHerramienta(id="t1", nombre="buscar_producto", argumentos={"consulta": "tubo"}),
        LlamadaHerramienta(id="t2", nombre="consultar_stock", argumentos={"codigo": "X"}),
    ]
    mensajes = [
        Mensaje("usuario", "¿Hay tubo?"),
        Mensaje("asistente", "", llamadas=llamadas),
        Mensaje("herramienta", '{"productos": []}', id_llamada="t1", es_error=False),
        Mensaje("herramienta", '{"error": "no existe"}', id_llamada="t2", es_error=True),
    ]
    convertidos = mensajes_claude(mensajes)

    assert [m["role"] for m in convertidos] == ["user", "assistant", "user"]
    assert convertidos[1]["content"][0] == herramienta("buscar_producto", {"consulta": "tubo"}, "t1")
    resultados = convertidos[2]["content"]
    assert [r["tool_use_id"] for r in resultados] == ["t1", "t2"]
    assert "is_error" not in resultados[0]
    assert resultados[1]["is_error"] is True


def test_el_turno_del_asistente_se_reenvia_tal_cual():
    crudo = mensaje([PENSAMIENTO, herramienta("buscar_producto", {"consulta": "tubo"})]).content
    convertidos = mensajes_claude([Mensaje("usuario", "hola"), Mensaje("asistente", "", crudo=crudo)])
    # El razonamiento firmado vuelve sin cambios: la API no acepta un historial editado.
    assert convertidos[1]["content"] is crudo


# --- la petición -------------------------------------------------------------


async def test_peticion_con_cache_esfuerzo_y_fallback():
    p, falso = proveedor(mensaje([texto("Hola")]))
    await p.generar("Eres el asistente.", [Mensaje("usuario", "hola")], CATALOGO)
    pedido = falso.pedidos[0]

    assert pedido["model"] == MODELO
    assert pedido["tools"] == CATALOGO
    # Punto de caché en el sistema (cubre herramientas + sistema) y otro automático al final.
    assert pedido["system"] == [{"type": "text", "text": "Eres el asistente.", "cache_control": {"type": "ephemeral"}}]
    assert pedido["cache_control"] == {"type": "ephemeral"}
    assert pedido["output_config"] == {"effort": "low"}
    assert pedido["fallbacks"] == "default"
    assert pedido["betas"] == ["server-side-fallback-2026-07-01"]
    assert "thinking" not in pedido  # Opus 5.5 razona siempre; se regula con effort


def test_esfuerzo_invalido_falla_al_arrancar():
    with pytest.raises(ValueError, match="CLAUDE_ESFUERZO"):
        ProveedorClaude(MODELO, esfuerzo="altisimo", cliente=ClaudeFalso())


def test_la_fabrica_crea_el_proveedor_claude(tmp_path, monkeypatch):
    # Sin credencial: el cliente se crea igual; la falta se nota en la primera llamada.
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    config = Config(proveedor="claude", claude_modelo="claude-haiku-5-5", claude_esfuerzo="medium")
    p = crear_proveedor(config, random.Random(1))
    assert (p.nombre, p.modelo, p.esfuerzo, p.sistema) == ("anthropic", "claude-haiku-5-5", "medium", None)


# --- la respuesta: tokens, caché y razonamiento ---------------------------------


async def test_tokens_reales_con_cache_y_razonamiento():
    respuesta = mensaje(
        [PENSAMIENTO, herramienta("buscar_producto", {"consulta": "tubo pvc"})],
        motivo="tool_use",
        input_tokens=40,
        output_tokens=60,
        cache_read_input_tokens=1000,
        cache_creation_input_tokens=200,
        output_tokens_details={"thinking_tokens": 25},
    )
    p, _ = proveedor(respuesta)
    r = await p.generar("s", [Mensaje("usuario", "hola")], CATALOGO)

    assert [(ll.id, ll.nombre, ll.argumentos) for ll in r.llamadas] == [
        ("toolu_01", "buscar_producto", {"consulta": "tubo pvc"})
    ]
    assert r.motivo_fin == "tool_use"
    # La entrada total incluye la caché; el costo las separa.
    assert (r.tokens_entrada, r.tokens_salida) == (1240, 60)
    assert [(c.modelo, c.entrada, c.salida, c.cache_lectura, c.cache_escritura) for c in r.consumos] == [
        (MODELO, 40, 60, 1000, 200)
    ]
    assert r.atributos["gen_ai.usage.cache_read.input_tokens"] == 1000
    assert r.atributos["gen_ai.usage.cache_creation.input_tokens"] == 200
    assert r.atributos["claude.razonamiento_tokens"] == 25
    assert r.atributos["gen_ai.response.id"] == "msg_01"
    assert r.crudo == respuesta.content


def test_costo_de_cada_tarifa_con_los_precios_reales(config):
    tabla = TablaCostos.desde_archivo(config.costos_ruta)
    millon = 1_000_000
    assert tabla.costo_usd(MODELO, millon, 0) == pytest.approx(4.00)
    assert tabla.costo_usd(MODELO, 0, millon) == pytest.approx(20.00)
    assert tabla.costo_usd(MODELO, 0, 0, cache_lectura=millon) == pytest.approx(0.20)
    assert tabla.costo_usd(MODELO, 0, 0, cache_escritura=millon) == pytest.approx(5.00)
    # Sin tarifa de caché en costos.toml se usan 0,1x y 1,25x la entrada.
    assert tabla.costo_usd("claude-opus-5", 0, 0, millon, millon) == pytest.approx(0.50 + 6.25)


# --- rechazos y fallback -------------------------------------------------------


async def test_fallback_cobra_cada_intento_a_su_precio():
    iteraciones = [
        # Opus 5.5 rechazó después de leer el prompt...
        {
            "type": "message",
            "model": MODELO,
            "input_tokens": 100,
            "output_tokens": 0,
            "cache_read_input_tokens": 0,
            "cache_creation_input_tokens": 0,
        },
        # ...y Opus 5 respondió.
        {
            "type": "fallback_message",
            "model": "claude-opus-5",
            "input_tokens": 100,
            "output_tokens": 20,
            "cache_read_input_tokens": 0,
            "cache_creation_input_tokens": 0,
        },
    ]
    respuesta = mensaje(
        [
            {
                "type": "fallback",
                "from": {"model": MODELO},
                "to": {"model": "claude-opus-5"},
                "trigger": {"type": "refusal", "category": "cyber"},
            },
            texto("Hola"),
        ],
        modelo="claude-opus-5",
        input_tokens=100,
        output_tokens=20,
        iterations=iteraciones,
    )
    p, _ = proveedor(respuesta)
    r = await p.generar("s", [Mensaje("usuario", "hola")], CATALOGO)

    assert r.texto == "Hola"
    assert r.modelo == "claude-opus-5"
    assert r.atributos["claude.fallback_modelo"] == "claude-opus-5"
    assert [(c.modelo, c.entrada, c.salida) for c in r.consumos] == [(MODELO, 100, 0), ("claude-opus-5", 100, 20)]
    assert (r.tokens_entrada, r.tokens_salida) == (200, 20)


async def test_rechazo_da_respuesta_fija_y_no_ejecuta_herramientas():
    respuesta = mensaje([texto("Empiezo a resp"), herramienta("crear_pedido", {"codigo": "X"})], motivo="refusal")
    respuesta.stop_details = SimpleNamespace(category="cyber")
    p, _ = proveedor(respuesta)
    r = await p.generar("s", [Mensaje("usuario", "hola")], CATALOGO)

    assert (r.texto, r.llamadas, r.motivo_fin) == (RESPUESTA_RECHAZO, [], "refusal")
    assert r.atributos["claude.rechazo_categoria"] == "cyber"


async def test_llamada_cortada_por_max_tokens_no_se_ejecuta():
    p, _ = proveedor(mensaje([herramienta("crear_pedido", {"codigo": "X"})], motivo="max_tokens"))
    with pytest.raises(ErrorProveedor, match="max_tokens"):
        await p.generar("s", [Mensaje("usuario", "hola")], CATALOGO)


# --- errores -----------------------------------------------------------------

PETICION = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


def error_http(clase, codigo: int, texto_error: str = "error"):
    return clase(texto_error, response=httpx2.Response(codigo, request=PETICION), body=None)


@pytest.mark.parametrize(
    ("error", "esperado"),
    [
        (error_http(anthropic.AuthenticationError, 401), "ANTHROPIC_API_KEY"),
        (error_http(anthropic.PermissionDeniedError, 403), "permiso"),
        (error_http(anthropic.NotFoundError, 404), "CLAUDE_MODELO"),
        (error_http(anthropic.RateLimitError, 429), "429"),
        (error_http(anthropic.BadRequestError, 400, "credit balance is too low"), "credit balance"),
        (error_http(anthropic.InternalServerError, 529, "Overloaded"), "HTTP 529"),
        (anthropic.APIConnectionError(request=PETICION), "conexión"),
        (anthropic.APITimeoutError(request=PETICION), "conexión"),
        (TypeError("Could not resolve authentication method."), "ant auth login"),
    ],
)
async def test_errores_son_error_de_proveedor(error, esperado):
    p, _ = proveedor(error)
    with pytest.raises(ErrorProveedor, match=esperado):
        await p.generar("s", [Mensaje("usuario", "hola")], CATALOGO)


async def test_un_typeerror_que_no_es_de_credenciales_no_se_esconde():
    p, _ = proveedor(TypeError("unsupported operand"))
    with pytest.raises(TypeError):
        await p.generar("s", [Mensaje("usuario", "hola")], CATALOGO)


# --- el bucle completo -------------------------------------------------------


async def test_bucle_completo_con_claude(config, spans, metricas):
    primera = mensaje(
        [PENSAMIENTO, herramienta("buscar_producto", {"consulta": "tubo pvc"})],
        motivo="tool_use",
        input_tokens=30,
        output_tokens=80,
        cache_creation_input_tokens=1100,  # 1.ª vez: escribe en la caché
    )
    segunda = mensaje(
        [texto("El tubo PVC 1/2 cuesta $14.500. (fuente: catálogo)")],
        input_tokens=250,
        output_tokens=40,
        cache_read_input_tokens=1130,  # 2.ª: lee lo que ya se envió
    )
    falso = ClaudeFalso(primera, segunda)
    asegurar_base(config.db_ruta)
    agente = Agente(
        config=config,
        proveedor=ProveedorClaude(MODELO, cliente=falso),
        herramientas=Herramientas(config.db_ruta),
        costos=TablaCostos.desde_archivo(config.costos_ruta),
        fallas=Fallas(0, 0, random.Random(1)),
    )
    r = await agente.responder("¿Cuánto cuesta el tubo PVC?")

    assert r.resultado == "ok"
    assert r.herramientas == ["buscar_producto"]
    assert r.respuesta.endswith("(fuente: catálogo)")
    assert (r.tokens_entrada, r.tokens_salida) == (30 + 1100 + 250 + 1130, 80 + 40)
    # Cada tarifa a su precio (USD por millón): entrada 4, salida 20, escritura 5, lectura 0,20.
    esperado = (30 * 4 + 80 * 20 + 1100 * 5.00 + 250 * 4 + 40 * 20 + 1130 * 0.20) / 1_000_000
    assert r.costo_usd == pytest.approx(esperado)

    # Usa el prompt del agente y reenvía el turno anterior con su razonamiento.
    assert falso.pedidos[0]["system"][0]["text"] == SISTEMA
    historial = falso.pedidos[1]["messages"]
    assert historial[1] == {"role": "assistant", "content": primera.content}
    resultado = historial[2]["content"][0]
    assert resultado["type"] == "tool_result" and "14500" in resultado["content"]

    chats = [s for s in spans.get_finished_spans() if s.name == f"chat {MODELO}"]
    assert len(chats) == 2
    assert chats[0].attributes["gen_ai.provider.name"] == "anthropic"
    assert chats[0].attributes["gen_ai.usage.cache_creation.input_tokens"] == 1100
    assert chats[1].attributes["gen_ai.usage.cache_read.input_tokens"] == 1130
    assert chats[1].attributes["agente.costo_usd"] == pytest.approx((250 * 4 + 40 * 20 + 1130 * 0.20) / 1_000_000)

    costo_metrica = sum(
        p.value for p in metricas()["agente.costo.usd"] if p.attributes.get("gen_ai.provider.name") == "anthropic"
    )
    assert costo_metrica == pytest.approx(esperado)
