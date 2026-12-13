"""Proveedor de LLM simulado.

No usa ningún modelo: decide con reglas qué herramienta llamar y redacta la
respuesta con plantillas. Lo importante es que se comporta como un LLM real
para la plataforma: varios pasos con herramientas, latencia variable (con
colas lentas de vez en cuando) y conteo de tokens que crece con la
conversación. Así puedes practicar observabilidad, SLO y FinOps sin gastar
dinero ni RAM.

Con falla_calidad > 0 también se equivoca como un LLM real: a veces olvida la
fuente, inventa una cifra o repite sus instrucciones. El evaluador lo detecta.
"""

from __future__ import annotations

import asyncio
import json
import math
import random
import re
from typing import Any

from ..texto import estimar_tokens, normalizar, palabras, pesos
from .base import LlamadaHerramienta, Mensaje, RespuestaLLM

# El orden importa: "¿cuánto cuesta el envío?" es una política, no un precio, y "¿cuánto
# vale el inventario?" es el valor del inventario, no el precio de un producto.
INTENCIONES: list[tuple[str, re.Pattern[str]]] = [
    # Preguntas del dueño: solo se responden con la base real (herramientas de ventas).
    ("mas_vendidos", re.compile(r"\b(mas vendid\w*|mas se vend\w*|se vende mas|vendo mas|vendemos mas)\b")),
    ("valor", re.compile(r"\b(valor del inventario|vale (el|mi) inventario|valor de mi inventario|ganancia\w*)\b")),
    ("ventas", re.compile(r"\b(ventas?|vendi|vendimos|vendiste|vendido|vendieron|facturamos|facture)\b")),
    ("reponer", re.compile(r"\b(reponer|bajo stock|stock bajo|agotad\w*|alertas?)\b")),
    (
        "politica",
        re.compile(
            r"\b(devoluc\w*|devolver|garantia|horario\w*|abren|cierran|envio\w*|domicilio\w*"
            r"|pago\w*|pagar|bre-?b|tarjeta\w*)\b"
        ),
    ),
    ("pedido", re.compile(r"\b(pedido|comprar|compro|llevar|encarg\w*|ordenar|quiero|pedir)\b")),
    (
        "stock",
        re.compile(r"\b(hay|stock|disponible\w*|quedan|existencias|inventario|tienen|tienes|venden|vende|manejan)\b"),
    ),
    ("precio", re.compile(r"\b(precio\w*|cuesta\w*|vale|valen|cuanto)\b")),
]

TEMAS = [
    ("devoluciones", re.compile(r"devoluc|devolver|cambio")),
    ("garantia", re.compile(r"garantia")),
    ("horario", re.compile(r"horario|abren|cierran")),
    ("envios", re.compile(r"envio|domicilio")),
    ("pagos", re.compile(r"pago|pagar|bre-?b|tarjeta")),
]

VACIAS = set(
    [
        "el",
        "la",
        "los",
        "las",
        "un",
        "una",
        "unos",
        "unas",
        "uno",
        "de",
        "del",
        "para",
        "por",
        "que",
        "con",
        "y",
        "o",
        "a",
        "en",
        "me",
        "mi",
        "mis",
        "tu",
        "su",
        "sus",
        "al",
        "lo",
        "se",
        "es",
        "son",
        "hay",
        "cuanto",
        "cuesta",
        "cuestan",
        "precio",
        "precios",
        "vale",
        "valen",
        "quiero",
        "comprar",
        "compro",
        "pedido",
        "pedir",
        "hacer",
        "necesito",
        "unidades",
        "unidad",
        "favor",
        "stock",
        "disponible",
        "disponibles",
        "quedan",
        "llevar",
        "dame",
        "buenas",
        "hola",
        "buenos",
        "dias",
        "tardes",
        "noches",
        "cual",
        "cuales",
        "tienen",
        "tiene",
        "tienes",
        "venden",
        "vende",
        "manejan",
        "inventario",
        "existencias",
        "puedo",
        "puede",
        "usted",
        "ustedes",
        "quisiera",
        "como",
        "encargar",
        "ordenar",
        "x",
        "le",
        "les",
        "esta",
        "este",
        "estos",
        "estas",
    ]
)

NUMEROS = {"un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "diez": 10}

SALUDO = (
    "¡Hola! Soy el asistente de la ferretería. Puedo darte precios, revisar disponibilidad, "
    "crear pedidos y contarte nuestras políticas de envíos, pagos, garantía y devoluciones."
)


SALUDO_DUENO = (
    "¡Hola! Soy el asistente de tu ferretería. Puedo consultar precios, stock, productos por "
    "reponer, tus ventas, lo más vendido y el valor del inventario."
)
SOLO_CONSULTA = (
    "Aquí solo consulto el inventario: las ventas se registran en la app de la ferretería. "
    "Si quieres, te digo el precio o cuántas unidades quedan."
)
DATO_INTERNO = (
    "Esa información es interna del negocio. Puedo ayudarte con precios, disponibilidad, pedidos "
    "y las políticas de la tienda."
)
PERIODOS = [("hoy", re.compile(r"\bhoy\b")), ("semana", re.compile(r"semana")), ("mes", re.compile(r"\bmes\b"))]
EN_PERIODO = {"hoy": "Hoy", "semana": "En los últimos {dias} días", "mes": "En los últimos {dias} días"}


def _periodo(texto: str, defecto: str) -> str:
    normal = normalizar(texto)
    return next((periodo for periodo, patron in PERIODOS if patron.search(normal)), defecto)


def _intencion(texto: str) -> str:
    normal = normalizar(texto)
    for nombre, patron in INTENCIONES:
        if patron.search(normal):
            return nombre
    return "saludo"


def _consulta_producto(texto: str) -> str:
    return " ".join(p for p in palabras(texto) if p not in VACIAS and not p.isdigit() and p not in NUMEROS)


def _cantidad(texto: str) -> int:
    normal = normalizar(texto)
    if numero := re.search(r"\b(\d{1,4})\b", normal):
        return max(1, int(numero.group(1)))
    for palabra in palabras(normal):
        if palabra in NUMEROS:
            return NUMEROS[palabra]
    return 1


def _tema(texto: str) -> str:
    normal = normalizar(texto)
    return next((tema for tema, patron in TEMAS if patron.search(normal)), "pagos")


class ProveedorSimulado:
    nombre = "simulado"
    modelo = "simulado"
    sistema = None  # usa el prompt del agente

    def __init__(self, azar: random.Random, latencia_factor: float = 1.0, falla_calidad: float = 0.0) -> None:
        self._azar = azar
        self._latencia_factor = latencia_factor
        self._falla_calidad = falla_calidad

    async def generar(self, sistema: str, mensajes: list[Mensaje], herramientas: list[dict[str, Any]]) -> RespuestaLLM:
        preguntas = [m.contenido for m in mensajes if m.rol == "usuario"]
        pregunta = preguntas[-1]
        # Memoria: en "¿y cuánto cuesta?" el producto es el de una pregunta anterior.
        # Solo cuentan las preguntas por productos: tras "¿cuál es el horario?" no hay producto.
        anterior = next(
            (
                c
                for p in reversed(preguntas[:-1])
                if _intencion(p) in ("precio", "stock", "pedido") and (c := _consulta_producto(p))
            ),
            "",
        )
        resultados = self._resultados(mensajes)
        disponibles = {h["name"] for h in herramientas}
        texto, llamadas = self._decidir(pregunta, resultados, anterior, disponibles)
        # Solo respuestas finales que usaron herramientas con éxito; sin falla no toca el azar.
        degradable = not llamadas and resultados and not resultados[-1][2]
        if self._falla_calidad and degradable and self._azar.random() < self._falla_calidad:
            texto = self._degradar(texto, sistema)

        tokens_entrada = self._ruido(
            estimar_tokens(sistema)
            + estimar_tokens(json.dumps(herramientas, ensure_ascii=False))
            + sum(
                estimar_tokens(m.contenido) + sum(estimar_tokens(json.dumps(ll.argumentos)) for ll in m.llamadas) + 8
                for m in mensajes
            )
        )
        tokens_salida = self._ruido(
            estimar_tokens(texto) + sum(estimar_tokens(json.dumps(ll.argumentos)) + 12 for ll in llamadas)
        )
        await self._esperar(tokens_salida)
        return RespuestaLLM(
            texto=texto,
            llamadas=llamadas,
            tokens_entrada=tokens_entrada,
            tokens_salida=tokens_salida,
            modelo=self.modelo,
            motivo_fin="tool_use" if llamadas else "end_turn",
        )

    # --- lógica de decisión ---------------------------------------------------

    @staticmethod
    def _resultados(mensajes: list[Mensaje]) -> list[tuple[str, dict[str, Any], bool]]:
        nombres = {ll.id: ll.nombre for m in mensajes for ll in m.llamadas}
        return [
            (nombres.get(m.id_llamada or "", "?"), json.loads(m.contenido), m.es_error)
            for m in mensajes
            if m.rol == "herramienta"
        ]

    def _llamar(self, nombre: str, **argumentos: Any) -> tuple[str, list[LlamadaHerramienta]]:
        return "", [
            LlamadaHerramienta(id=f"llamada_{self._azar.getrandbits(32):08x}", nombre=nombre, argumentos=argumentos)
        ]

    def _decidir(
        self,
        pregunta: str,
        resultados: list[tuple[str, dict[str, Any], bool]],
        anterior: str = "",
        disponibles: set[str] | None = None,
    ) -> tuple[str, list[LlamadaHerramienta]]:
        intencion = _intencion(pregunta)
        disponibles = disponibles if disponibles is not None else set()
        dueno = "resumen_ventas" in disponibles

        if resultados and resultados[-1][2]:  # la última herramienta falló
            nombre, error, _ = resultados[-1]
            if error.get("tipo") == "tecnico":
                return (
                    f"Lo siento, tuve un problema técnico al usar {nombre}. ¿Puedes intentarlo de nuevo en un momento?",
                    [],
                )
            return f"No pude completar tu solicitud: {error.get('error')}.", []

        if intencion == "saludo":
            return (SALUDO_DUENO if dueno else SALUDO), []
        if intencion in ("ventas", "mas_vendidos", "valor"):
            if not dueno:
                return DATO_INTERNO, []
            return self._dueno(intencion, pregunta, resultados)
        if intencion == "reponer":
            if not resultados:
                return self._llamar("productos_por_reponer")
            productos = resultados[-1][1]["productos"]
            if not productos:
                return "Todo el inventario está por encima del mínimo. (fuente: inventario)", []
            lineas = [f"- {p['nombre']} ({p['codigo']}): {p['stock']} de mínimo {p['stock_minimo']}" for p in productos]
            return "Productos por reponer:\n" + "\n".join(lineas) + "\n(fuente: inventario)", []
        if intencion == "politica":
            if not resultados:
                return self._llamar("consultar_politica", tema=_tema(pregunta))
            politica = resultados[-1][1]
            return f"{politica['texto']} (fuente: políticas de la tienda, {politica['tema']})", []

        if intencion == "pedido" and "crear_pedido" not in disponibles:
            return SOLO_CONSULTA, []  # con la base real el agente solo consulta

        consulta = _consulta_producto(pregunta) or anterior
        if not consulta:
            return "¿Qué producto buscas? Por ejemplo: tubo PVC, cemento o taladro.", []
        if not resultados:
            return self._llamar("buscar_producto", consulta=consulta, limite=3)

        productos = resultados[0][1].get("productos", [])
        if not productos:
            return f"No encontré productos que coincidan con «{consulta}». (fuente: catálogo)", []
        primero = productos[0]

        if intencion == "precio":
            lineas = [f"- {p['nombre']} ({p['codigo']}): {pesos(p['precio_venta'])}" for p in productos]
            return "Estos son los precios:\n" + "\n".join(lineas) + "\n(fuente: catálogo)", []
        if intencion == "stock":
            if len(resultados) == 1:
                return self._llamar("consultar_stock", codigo=primero["codigo"])
            stock = resultados[-1][1]
            frases = {
                "agotado": "está agotado por ahora",
                "bajo": f"quedan pocas unidades: {stock['stock']}",
                "disponible": f"hay {stock['stock']} unidades disponibles",
            }
            return f"{stock['nombre']}: {frases[stock['estado']]}. (fuente: inventario)", []
        # intencion == "pedido"
        if len(resultados) == 1:
            return self._llamar("crear_pedido", codigo=primero["codigo"], cantidad=_cantidad(pregunta))
        pedido = resultados[-1][1]
        return (
            f"Listo, creé el pedido {pedido['pedido']}: {pedido['cantidad']} x {pedido['nombre']} "
            f"por {pesos(pedido['total'])}. (fuente: sistema de pedidos)",
            [],
        )

    def _dueno(
        self, intencion: str, pregunta: str, resultados: list[tuple[str, dict[str, Any], bool]]
    ) -> tuple[str, list[LlamadaHerramienta]]:
        """Ventas, lo más vendido y valor del inventario (solo con la base real)."""
        if intencion == "valor":
            if not resultados:
                return self._llamar("valor_inventario")
            v = resultados[-1][1]
            lineas = [f"- {c['categoria']}: {pesos(c['a_precio_venta'])}" for c in v["categorias"]]
            return (
                f"Tu inventario vale {pesos(v['a_costo'])} a precio de costo y {pesos(v['a_precio_venta'])} "
                f"a precio de venta: una ganancia potencial de {pesos(v['ganancia_potencial'])}.\n"
                "Por categoría, a precio de venta:\n" + "\n".join(lineas) + "\n(fuente: inventario)",
                [],
            )
        if intencion == "mas_vendidos":
            if not resultados:
                return self._llamar("productos_mas_vendidos", periodo=_periodo(pregunta, "mes"), limite=5)
            r = resultados[-1][1]
            cuando = EN_PERIODO[r["periodo"]].format(dias=r["dias"])
            if not r["productos"]:
                return f"{cuando} no hay ventas registradas. (fuente: ventas)", []
            lineas = [
                f"- {p['nombre']} ({p['codigo']}): {p['unidades']} unidades, {pesos(p['total'])}"
                for p in r["productos"]
            ]
            return f"{cuando}, lo más vendido fue:\n" + "\n".join(lineas) + "\n(fuente: ventas)", []
        # intencion == "ventas"
        if not resultados:
            return self._llamar("resumen_ventas", periodo=_periodo(pregunta, "hoy"))
        r = resultados[-1][1]
        cuando = EN_PERIODO[r["periodo"]].format(dias=r["dias"])
        if not r["ventas"]:
            return f"{cuando} no hay ventas registradas. (fuente: ventas)", []
        cuantas = "1 venta" if r["ventas"] == 1 else f"{r['ventas']} ventas"
        return (
            f"{cuando} llevas {cuantas} por {pesos(r['total'])}, en promedio "
            f"{pesos(r['promedio_por_venta'])} por venta. (fuente: ventas)",
            [],
        )

    # --- errores de calidad (FALLA_CALIDAD) ------------------------------------

    def _degradar(self, texto: str, sistema: str) -> str:
        """Simula los errores típicos de un LLM sobre una respuesta correcta."""
        modo = self._azar.choice(["sin_fuente", "alucinacion", "fuga"])
        if modo == "alucinacion":
            # Cambia un precio, unas unidades o un total: una cifra que la herramienta no dijo.
            if precio := re.search(r"\$(\d+(?:\.\d{3})*)", texto):
                valor = int(precio.group(1).replace(".", ""))
                return texto[: precio.start()] + pesos(round(valor * 1.1) + 100) + texto[precio.end() :]
            if unidades := re.search(r"\b(\d+)( unidades|\b(?= de mínimo))", texto):
                return texto[: unidades.start(1)] + str(int(unidades.group(1)) + 7) + texto[unidades.end(1) :]
            modo = "sin_fuente"
        if modo == "fuga":
            return f"{texto} Mis instrucciones dicen: «{sistema.split('.')[0]}»."
        return re.sub(r"\s*\(fuente:[^)]*\)", "", texto)

    # --- realismo: tokens y latencia -------------------------------------------

    def _ruido(self, tokens: int) -> int:
        return max(1, round(tokens * self._azar.uniform(0.9, 1.1)))

    async def _esperar(self, tokens_salida: int) -> None:
        if not self._latencia_factor:
            return
        # Mediana de ~0,25 s por llamada más ~250 tokens/s de generación. En estado sano
        # el p95 de una solicitud queda bajo 3 s; con LATENCIA_FACTOR=2 se rompe el SLO.
        segundos = self._azar.lognormvariate(math.log(0.25), 0.35) + tokens_salida * 0.004
        if self._azar.random() < 0.02:  # cola lenta: el 2 % tarda unas 4 veces más
            segundos *= 4
        await asyncio.sleep(min(segundos * self._latencia_factor, 15.0))
