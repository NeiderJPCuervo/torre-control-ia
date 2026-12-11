"""Modo guardián: escalera de modelos, tope de gasto diario, SLO y alertas."""

from __future__ import annotations

import logging
import random
from datetime import datetime, timedelta

import pytest

from app.agente import Agente
from app.config import Config
from app.costos import TablaCostos
from app.datos import asegurar_base
from app.fallas import Fallas
from app.guardian import ZONA, Escalon, GastoDiario, Guardian, PoliticaSLO, crear_guardian, escalera
from app.herramientas import Herramientas
from app.proveedores import ErrorProveedor, RespuestaLLM
from app.proveedores.simulado import ProveedorSimulado


class DePago:
    """Proveedor de pago falso: cada respuesta usa 1.000 tokens de entrada y 100 de salida."""

    nombre = "anthropic"
    sistema = None

    def __init__(self, modelo: str = "claude-opus-5-5", falla: bool = False) -> None:
        # Opus 5.5 (4 y 20 USD por millón): 0,006 USD por respuesta. Haiku 5.5: 0,00015 USD.
        self.modelo = modelo
        self.falla = falla
        self.llamadas = 0

    async def generar(self, sistema, mensajes, herramientas) -> RespuestaLLM:
        self.llamadas += 1
        if self.falla:
            raise ErrorProveedor("HTTP 529: sobrecargado")
        return RespuestaLLM("¡Hola! (fuente: catálogo)", [], 1000, 100, self.modelo, "end_turn")


class Reloj:
    def __init__(self) -> None:
        self.ahora = datetime(2026, 12, 11, 23, 50, tzinfo=ZONA)

    def __call__(self) -> datetime:
        return self.ahora


@pytest.fixture
def gasto(tmp_path) -> GastoDiario:
    return GastoDiario(tmp_path / "gasto.db")


def simulado() -> ProveedorSimulado:
    return ProveedorSimulado(random.Random(1), 0)


def tres_escalones(gasto, tope=0.01, reloj=None, slo=None) -> Guardian:
    """Opus → Haiku → simulado, como la escalera por defecto con Claude."""
    escalones = [
        Escalon(DePago(), de_pago=True),
        Escalon(DePago("claude-haiku-5-5"), de_pago=True),
        Escalon(simulado(), de_pago=False),
    ]
    return Guardian(escalones, tope, gasto, reloj or Reloj(), slo)


def cambios(caplog) -> list[str]:
    return [r.motivo for r in caplog.records if getattr(r, "evento", "") == "guardian_cambio"]


# --- gasto del día ------------------------------------------------------------------


def test_el_gasto_se_suma_por_dia_y_sobrevive_al_reinicio(tmp_path):
    gasto = GastoDiario(tmp_path / "gasto.db")
    gasto.sumar("2026-12-11", 0.25)
    assert gasto.sumar("2026-12-11", 0.5) == pytest.approx(0.75)
    assert GastoDiario(tmp_path / "gasto.db").total("2026-12-11") == pytest.approx(0.75)
    assert gasto.total("2026-12-12") == 0.0


def test_un_solo_proveedor_no_vigila_ni_tiene_tope(gasto):
    principal = DePago()
    solo = Guardian(principal)
    assert (solo.vigila, solo.activo) == (False, False)
    # Sin un escalón gratis al que saltar no hay tope: el gasto no cambia nada.
    sin_gratis = Guardian([Escalon(principal, True), Escalon(DePago("claude-haiku-5-5"), True)], 1.0, gasto)
    sin_gratis.registrar(principal, 5.0)
    assert not sin_gratis.activo
    assert sin_gratis.proveedor() is principal


# --- presupuesto --------------------------------------------------------------------


def test_por_presupuesto_baja_a_haiku_y_luego_al_simulado(gasto, caplog):
    g = tres_escalones(gasto, tope=0.01)
    opus, haiku, sim = (e.proveedor for e in g.escalones)
    assert g.proveedor() is opus

    with caplog.at_level(logging.INFO, logger="app.guardian"):
        g.registrar(opus, 0.006)
        assert g.proveedor() is opus  # 60 %: sigue Opus
        g.registrar(sim, 1.0)  # el simulado no cuenta: no es dinero real
        g.registrar(opus, 0.002)
        assert g.proveedor() is haiku  # 80 %: ahorra con Haiku, 40 veces más barato
        g.registrar(haiku, 0.002)
        g.registrar(opus, 0.006)  # una solicitud que ya estaba en curso con Opus
        assert g.superado()
        assert g.proveedor() is sim

    assert g.gastado_hoy() == pytest.approx(0.016)
    assert [m.split(":")[0] for m in cambios(caplog)] == ["presupuesto", "presupuesto"]
    avisos = [r for r in caplog.records if getattr(r, "evento", "") == "tope_superado"]
    assert len(avisos) == 1  # se avisa una vez, no en cada llamada


def test_si_el_siguiente_escalon_es_gratis_espera_al_100(gasto):
    haiku = DePago("claude-haiku-5-5")
    g = Guardian([Escalon(haiku, True), Escalon(simulado(), False)], 0.01, gasto, Reloj())
    g.registrar(haiku, 0.009)
    assert g.proveedor() is haiku  # al 90 % sigue respondiendo el modelo real
    g.registrar(haiku, 0.002)
    assert g.proveedor() is g.respaldo


def test_a_medianoche_vuelve_el_modelo_principal(gasto, caplog):
    reloj = Reloj()
    g = tres_escalones(gasto, reloj=reloj)
    g.registrar(g.principal, 0.02)
    assert g.proveedor() is g.respaldo

    reloj.ahora += timedelta(minutes=15)  # 00:05 del día siguiente en Colombia
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="app.guardian"):
        assert g.gastado_hoy() == 0.0
        assert g.proveedor() is g.principal
    assert cambios(caplog) == ["nuevo día: hay presupuesto otra vez"]


def test_el_dia_se_cuenta_en_hora_de_colombia(gasto):
    reloj = Reloj()
    # 03:00 UTC del 12 = 22:00 del 11 en Colombia: sigue siendo el día 11.
    reloj.ahora = datetime.fromisoformat("2026-12-12T03:00:00+00:00")
    g = tres_escalones(gasto, reloj=reloj)
    g.registrar(g.principal, 0.003)
    assert gasto.total("2026-12-11") == pytest.approx(0.003)


def test_un_reinicio_no_salta_el_tope(gasto):
    primero = tres_escalones(gasto)
    primero.registrar(primero.principal, 0.02)
    reiniciado = tres_escalones(gasto)
    assert reiniciado.superado()
    assert reiniciado.proveedor() is reiniciado.respaldo


# --- SLO ----------------------------------------------------------------------------


def test_por_errores_baja_un_escalon_y_vuelve_tras_el_enfriamiento(gasto, caplog):
    reloj = Reloj()
    g = tres_escalones(gasto, tope=0, reloj=reloj, slo=PoliticaSLO(ventana=10, minimo=4, enfriamiento_s=60))
    opus, haiku, _ = (e.proveedor for e in g.escalones)

    with caplog.at_level(logging.INFO, logger="app.guardian"):
        for _ in range(3):
            g.resultado(opus, ok=False, latencia_s=0.5)
        assert g.proveedor() is opus  # con 3 muestras todavía no decide
        g.resultado(opus, ok=False, latencia_s=0.5)
        assert g.proveedor() is haiku
        g.resultado(opus, ok=False, latencia_s=0.5)  # llega tarde: ya no es el escalón actual
        assert g.proveedor() is haiku

        reloj.ahora += timedelta(seconds=61)
        assert g.proveedor() is opus  # vuelve a probar el de arriba

    assert cambios(caplog) == [
        "errores: 100% de las últimas 4 solicitudes",
        "recuperación: se vuelve a probar el escalón de arriba",
    ]


def test_por_latencia_baja_hasta_el_ultimo_escalon(gasto):
    g = tres_escalones(gasto, tope=0, slo=PoliticaSLO(minimo=4, latencia_p95_s=3.0))
    for escalon in g.escalones[:2]:
        for _ in range(4):
            g.resultado(escalon.proveedor, ok=True, latencia_s=5.0)
    assert g.proveedor() is g.respaldo
    assert g.motivo == "latencia p95: 5.0 s (objetivo 3 s)"
    for _ in range(10):
        g.resultado(g.respaldo, ok=True, latencia_s=9.0)  # el último escalón no tiene a dónde bajar
    assert g.nivel() == 2


def test_pocos_errores_no_cambian_el_modelo(gasto):
    g = tres_escalones(gasto, tope=0, slo=PoliticaSLO(ventana=20, minimo=10, max_errores=0.25))
    for i in range(20):
        g.resultado(g.principal, ok=i % 5 != 4, latencia_s=1.0)  # 20 % de errores
    assert g.proveedor() is g.principal


# --- construcción desde la configuración --------------------------------------------


def test_la_escalera_segun_la_configuracion():
    assert escalera(Config(proveedor="simulado")) == ["simulado"]
    assert escalera(Config(proveedor="ollama")) == ["ollama"]
    assert escalera(Config(proveedor="claude")) == ["claude:claude-opus-5-5", "claude:claude-haiku-5-5", "simulado"]
    assert escalera(Config(proveedor="claude", claude_modelo="claude-haiku-5-5")) == [
        "claude:claude-haiku-5-5",
        "simulado",
    ]
    propia = Config(proveedor="claude", guardian_cadena=" claude:claude-sonnet-5-5, ollama ,simulado,")
    assert escalera(propia) == ["claude:claude-sonnet-5-5", "ollama", "simulado"]


def test_crear_guardian(tmp_path):
    azar = random.Random(1)
    ruta = tmp_path / "g.db"
    solo = crear_guardian(Config(proveedor="simulado", gasto_ruta=ruta), azar)
    assert (solo.vigila, solo.activo) == (False, False)

    g = crear_guardian(Config(proveedor="claude", tope_diario_usd=0.5, gasto_ruta=ruta), azar)
    assert [(e.proveedor.nombre, e.proveedor.modelo, e.de_pago) for e in g.escalones] == [
        ("anthropic", "claude-opus-5-5", True),
        ("anthropic", "claude-haiku-5-5", True),
        ("simulado", "simulado", False),
    ]
    assert (g.activo, g.tope_usd, g.slo.latencia_p95_s) == (True, 0.5, 3.0)

    sin_tope = crear_guardian(Config(proveedor="claude", tope_diario_usd=0, gasto_ruta=ruta), azar)
    assert (sin_tope.vigila, sin_tope.activo) == (True, False)  # el SLO sigue vigilando

    with pytest.raises(ValueError, match="GUARDIAN_CADENA"):
        crear_guardian(Config(guardian_cadena="claude:claude-opus-5-5,gpt"), azar)


# --- integración con el agente ------------------------------------------------------


def construir(config: Config, guardian: Guardian) -> Agente:
    asegurar_base(config.db_ruta)
    return Agente(
        config=config,
        proveedor=guardian.principal,
        herramientas=Herramientas(config.db_ruta),
        costos=TablaCostos.desde_archivo(config.costos_ruta),
        fallas=Fallas(0, 0, random.Random(1)),
        guardian=guardian,
    )


async def test_el_agente_cambia_al_simulado_al_superar_el_tope(config, gasto, spans, metricas):
    principal = DePago()
    g = Guardian([Escalon(principal, True), Escalon(simulado(), False)], 0.01, gasto, Reloj())
    agente = construir(config, g)

    primera = await agente.responder("hola")
    assert primera.costo_usd == pytest.approx(0.006)
    assert not g.superado()  # 0,006 < 0,01

    segunda = await agente.responder("hola otra vez")  # 0,012: aquí se supera
    assert g.superado()
    tercera = await agente.responder("¿Cuánto cuesta el tubo PVC?")

    assert principal.llamadas == 2
    assert [r.resultado for r in (primera, segunda, tercera)] == ["ok"] * 3
    assert "(fuente: catálogo)" in tercera.respuesta  # la responde el simulado
    invocaciones = [s for s in spans.get_finished_spans() if s.name.startswith("invoke_agent")]
    assert invocaciones[-1].attributes["gen_ai.provider.name"] == "simulado"
    assert invocaciones[-1].attributes["agente.tope_superado"] is True
    assert invocaciones[-1].attributes["agente.guardian.nivel"] == 1
    assert "agente.tope_superado" not in invocaciones[0].attributes

    leidas = metricas()
    assert [p.value for p in leidas["agente.tope.superado"]] == [1.0]
    assert [p.value for p in leidas["agente.tope.limite.usd"]] == [0.01]
    assert leidas["agente.tope.gasto_hoy.usd"][0].value == pytest.approx(0.012)
    [nivel] = leidas["agente.guardian.nivel"]
    assert (nivel.value, nivel.attributes["gen_ai.provider.name"]) == (1.0, "simulado")


async def test_el_agente_deja_de_fallar_cuando_el_modelo_se_cae(config, gasto, metricas):
    caido = DePago(falla=True)
    g = Guardian(
        [Escalon(caido, True), Escalon(simulado(), False)], 0, gasto, Reloj(), PoliticaSLO(ventana=5, minimo=3)
    )
    agente = construir(config, g)

    resultados = []
    for _ in range(5):
        try:
            resultados.append((await agente.responder("hola")).resultado)
        except ErrorProveedor:  # la API lo convierte en un 503
            resultados.append("error")

    assert resultados == ["error", "error", "error", "ok", "ok"]
    assert caido.llamadas == 3
    assert g.motivo == "errores: 100% de las últimas 3 solicitudes"
    [nivel] = metricas()["agente.guardian.nivel"]
    assert nivel.value == 1.0
