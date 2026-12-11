"""Tope de gasto diario: cuenta del día, cambio al simulado, reinicio a medianoche y alerta."""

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
from app.guardian import ZONA, GastoDiario, Guardian
from app.herramientas import Herramientas
from app.main import crear_guardian
from app.proveedores import RespuestaLLM
from app.proveedores.simulado import ProveedorSimulado


class DePago:
    """Proveedor de pago falso: cada respuesta usa 1.000 tokens de entrada y 100 de salida."""

    nombre = "anthropic"
    modelo = "claude-opus-5-5"  # 4 USD y 20 USD por millón: 0,006 USD por respuesta
    sistema = None

    def __init__(self) -> None:
        self.llamadas = 0

    async def generar(self, sistema, mensajes, herramientas) -> RespuestaLLM:
        self.llamadas += 1
        return RespuestaLLM("¡Hola! (fuente: catálogo)", [], 1000, 100, self.modelo, "end_turn")


class Reloj:
    def __init__(self) -> None:
        self.ahora = datetime(2026, 12, 11, 23, 50, tzinfo=ZONA)

    def __call__(self) -> datetime:
        return self.ahora


@pytest.fixture
def gasto(tmp_path) -> GastoDiario:
    return GastoDiario(tmp_path / "gasto.db")


def guardian(gasto: GastoDiario, tope: float = 0.01, reloj=None) -> Guardian:
    return Guardian(DePago(), ProveedorSimulado(random.Random(1), 0), tope, gasto, reloj or Reloj())


def test_el_gasto_se_suma_por_dia_y_sobrevive_al_reinicio(tmp_path):
    gasto = GastoDiario(tmp_path / "gasto.db")
    gasto.sumar("2026-12-11", 0.25)
    assert gasto.sumar("2026-12-11", 0.5) == pytest.approx(0.75)
    assert GastoDiario(tmp_path / "gasto.db").total("2026-12-11") == pytest.approx(0.75)
    assert gasto.total("2026-12-12") == 0.0


def test_sin_respaldo_o_sin_tope_no_vigila(gasto):
    principal = DePago()
    assert not Guardian(principal).activo
    assert not Guardian(principal, ProveedorSimulado(random.Random(1), 0), 0, gasto).activo
    sin_respaldo = Guardian(principal, None, 1.0, gasto)
    sin_respaldo.registrar(principal, 5.0)
    assert sin_respaldo.proveedor() is principal


def test_al_superar_el_tope_responde_el_respaldo(gasto, caplog):
    g = guardian(gasto, tope=0.01)
    assert g.proveedor() is g.principal

    g.registrar(g.principal, 0.006)
    assert not g.superado()
    g.registrar(g.respaldo, 1.0)  # el simulado no cuenta: no es dinero real
    assert g.gastado_hoy() == pytest.approx(0.006)

    with caplog.at_level(logging.WARNING, logger="app.guardian"):
        g.registrar(g.principal, 0.006)
        g.registrar(g.principal, 0.006)  # una solicitud que ya estaba en curso
    assert g.superado()
    assert g.proveedor() is g.respaldo
    avisos = [r for r in caplog.records if getattr(r, "evento", "") == "tope_superado"]
    assert len(avisos) == 1  # se avisa una vez, no en cada llamada


def test_a_medianoche_vuelve_el_proveedor_de_pago(gasto):
    reloj = Reloj()
    g = guardian(gasto, tope=0.01, reloj=reloj)
    g.registrar(g.principal, 0.02)
    assert g.proveedor() is g.respaldo

    reloj.ahora += timedelta(minutes=15)  # 00:05 del día siguiente en Colombia
    assert g.gastado_hoy() == 0.0
    assert g.proveedor() is g.principal


def test_el_dia_se_cuenta_en_hora_de_colombia(gasto):
    reloj = Reloj()
    # 03:00 UTC del 12 = 22:00 del 11 en Colombia: sigue siendo el día 11.
    reloj.ahora = datetime.fromisoformat("2026-12-12T03:00:00+00:00")
    g = guardian(gasto, reloj=reloj)
    g.registrar(g.principal, 0.003)
    assert gasto.total("2026-12-11") == pytest.approx(0.003)


def test_un_reinicio_no_salta_el_tope(gasto):
    primero = guardian(gasto, tope=0.01)
    primero.registrar(primero.principal, 0.02)
    reiniciado = guardian(gasto, tope=0.01)
    assert reiniciado.superado()
    assert reiniciado.proveedor() is reiniciado.respaldo


def test_crear_guardian_segun_el_proveedor(tmp_path):
    azar = random.Random(1)
    simulado = Config(proveedor="simulado", gasto_ruta=tmp_path / "g.db")
    assert not crear_guardian(simulado, ProveedorSimulado(azar, 0), azar).activo

    claude = Config(proveedor="claude", tope_diario_usd=0.5, gasto_ruta=tmp_path / "g.db")
    g = crear_guardian(claude, DePago(), azar)
    assert (g.activo, g.tope_usd, g.respaldo.nombre) == (True, 0.5, "simulado")

    sin_tope = Config(proveedor="claude", tope_diario_usd=0, gasto_ruta=tmp_path / "g.db")
    assert not crear_guardian(sin_tope, DePago(), azar).activo


async def test_el_agente_cambia_al_simulado_y_publica_la_alerta(config, gasto, spans, metricas):
    asegurar_base(config.db_ruta)
    g = guardian(gasto, tope=0.01)
    agente = Agente(
        config=config,
        proveedor=g.principal,
        herramientas=Herramientas(config.db_ruta),
        costos=TablaCostos.desde_archivo(config.costos_ruta),
        fallas=Fallas(0, 0, random.Random(1)),
        guardian=g,
    )

    primera = await agente.responder("hola")
    assert primera.costo_usd == pytest.approx(0.006)
    assert not g.superado()  # 0,006 < 0,01

    segunda = await agente.responder("hola otra vez")  # 0,012: aquí se supera
    assert g.superado()
    tercera = await agente.responder("¿Cuánto cuesta el tubo PVC?")

    assert g.principal.llamadas == 2
    assert [r.resultado for r in (primera, segunda, tercera)] == ["ok"] * 3
    assert "(fuente: catálogo)" in tercera.respuesta  # la responde el simulado
    invocaciones = [s for s in spans.get_finished_spans() if s.name.startswith("invoke_agent")]
    assert invocaciones[-1].attributes["gen_ai.provider.name"] == "simulado"
    assert invocaciones[-1].attributes["agente.tope_superado"] is True
    assert "agente.tope_superado" not in invocaciones[0].attributes

    leidas = metricas()
    assert [p.value for p in leidas["agente.tope.superado"]] == [1.0]
    assert [p.value for p in leidas["agente.tope.limite.usd"]] == [0.01]
    assert leidas["agente.tope.gasto_hoy.usd"][0].value == pytest.approx(0.012)
