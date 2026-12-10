"""Proveedor Ollama con una API falsa: conversión, parseo, errores y el bucle completo."""

from __future__ import annotations

import io
import random
import urllib.error

import pytest

from app.agente import Agente
from app.costos import TablaCostos
from app.datos import asegurar_base
from app.fallas import Fallas
from app.herramientas import CATALOGO, Herramientas
from app.proveedores import ErrorProveedor, LlamadaHerramienta, Mensaje
from app.proveedores.ollama import SISTEMA_OLLAMA, ProveedorOllama, herramientas_ollama, mensajes_ollama

TIEMPOS = {"prompt_eval_duration": 2_000_000_000, "eval_duration": 1_000_000_000, "load_duration": 500_000_000}


def respuesta(contenido="", llamadas=None, entrada=900, salida=20, **extra) -> dict:
    mensaje = {"role": "assistant", "content": contenido}
    if llamadas:
        mensaje["tool_calls"] = llamadas
    return {
        "model": "qwen2.5:1.5b",
        "message": mensaje,
        "done_reason": "stop",
        "prompt_eval_count": entrada,
        "eval_count": salida,
        **TIEMPOS,
        **extra,
    }


class OllamaFalso:
    """Devuelve respuestas en orden y guarda lo que recibió."""

    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.pedidos: list[dict] = []

    def __call__(self, url: str, cuerpo: dict, timeout: float) -> dict:
        self.pedidos.append({"url": url, **cuerpo})
        siguiente = self.respuestas.pop(0)
        if isinstance(siguiente, Exception):
            raise siguiente
        return siguiente


def test_herramientas_en_formato_ollama():
    convertidas = herramientas_ollama(CATALOGO)
    assert len(convertidas) == len(CATALOGO)
    primera = convertidas[0]
    assert primera["type"] == "function"
    assert primera["function"]["name"] == "buscar_producto"
    assert primera["function"]["parameters"]["required"] == ["consulta"]


def test_mensajes_con_herramientas():
    llamada = LlamadaHerramienta(id="ll1", nombre="buscar_producto", argumentos={"consulta": "tubo"})
    mensajes = [
        Mensaje("usuario", "¿Cuánto cuesta el tubo?"),
        Mensaje("asistente", "", llamadas=[llamada]),
        Mensaje("herramienta", '{"productos": []}', id_llamada="ll1"),
    ]
    convertidos = mensajes_ollama("Eres el asistente.", mensajes)
    assert [m["role"] for m in convertidos] == ["system", "user", "assistant", "tool"]
    pedida = {"function": {"name": "buscar_producto", "arguments": {"consulta": "tubo"}}}
    assert convertidos[2]["tool_calls"] == [pedida]
    assert convertidos[3]["tool_name"] == "buscar_producto"


@pytest.mark.parametrize("argumentos", [{"consulta": "tubo"}, '{"consulta": "tubo"}'])
async def test_parsea_llamadas_a_herramientas(argumentos):
    falso = OllamaFalso(respuesta(llamadas=[{"function": {"name": "buscar_producto", "arguments": argumentos}}]))
    r = await ProveedorOllama("http://ollama:11434", "qwen2.5:1.5b", enviar=falso).generar("s", [], CATALOGO)
    assert [(ll.nombre, ll.argumentos) for ll in r.llamadas] == [("buscar_producto", {"consulta": "tubo"})]
    assert r.motivo_fin == "tool_use"
    pedido = falso.pedidos[0]
    assert pedido["url"] == "http://ollama:11434/api/chat"
    assert pedido["stream"] is False
    assert pedido["model"] == "qwen2.5:1.5b"


async def test_tokens_motivo_y_velocidad():
    falso = OllamaFalso(respuesta("Hola. (fuente: catálogo)", entrada=900, salida=20))
    r = await ProveedorOllama("http://ollama:11434", "qwen2.5:1.5b", enviar=falso).generar("s", [], CATALOGO)
    assert (r.texto, r.tokens_entrada, r.tokens_salida, r.motivo_fin) == ("Hola. (fuente: catálogo)", 900, 20, "stop")
    assert r.atributos == {
        "ollama.prefill_tokens_por_s": 450.0,
        "ollama.generacion_tokens_por_s": 20.0,
        "ollama.carga_s": 0.5,
    }


@pytest.mark.parametrize(
    ("error", "texto"),
    [
        (urllib.error.URLError("connection refused"), "no responde"),
        (TimeoutError("timed out"), "no responde"),
        (
            urllib.error.HTTPError("u", 404, "Not Found", {}, io.BytesIO(b'{"error":"model not found"}')),
            "make ollama",
        ),
        (urllib.error.HTTPError("u", 500, "Error", {}, io.BytesIO(b"boom")), "HTTP 500"),
    ],
)
async def test_errores_son_error_de_proveedor(error, texto):
    proveedor = ProveedorOllama("http://ollama:11434", "qwen2.5:1.5b", enviar=OllamaFalso(error))
    with pytest.raises(ErrorProveedor, match=texto):
        await proveedor.generar("s", [], CATALOGO)


async def test_bucle_completo_con_ollama(config, spans):
    falso = OllamaFalso(
        respuesta(llamadas=[{"function": {"name": "buscar_producto", "arguments": {"consulta": "tubo pvc"}}}]),
        respuesta("El tubo PVC 1/2 cuesta $14.500. (fuente: catálogo)"),
    )
    asegurar_base(config.db_ruta)
    agente = Agente(
        config=config,
        proveedor=ProveedorOllama("http://ollama:11434", "qwen2.5:1.5b", enviar=falso),
        herramientas=Herramientas(config.db_ruta),
        costos=TablaCostos.desde_archivo(config.costos_ruta),
        fallas=Fallas(0, 0, random.Random(1)),
    )
    r = await agente.responder("¿Cuánto cuesta el tubo PVC?")

    assert r.resultado == "ok"
    assert r.herramientas == ["buscar_producto"]
    assert r.costo_usd == 0  # modelo local: costos.toml lo tiene a 0 USD
    # La 2.ª llamada lleva el resultado real de la herramienta para que el modelo responda.
    herramienta = falso.pedidos[1]["messages"][-1]
    assert herramienta["role"] == "tool"
    assert "14500" in herramienta["content"]

    # Usa su propio prompt, no el del agente.
    assert falso.pedidos[0]["messages"][0] == {"role": "system", "content": SISTEMA_OLLAMA}

    chats = [s for s in spans.get_finished_spans() if s.name == "chat qwen2.5:1.5b"]
    assert len(chats) == 2
    assert chats[0].attributes["gen_ai.provider.name"] == "ollama"
    assert chats[0].attributes["ollama.generacion_tokens_por_s"] == 20.0
