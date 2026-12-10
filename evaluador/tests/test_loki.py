"""Lectura incremental de Loki: parseo y cursor."""

from __future__ import annotations

import json
import urllib.parse

import pytest

from app.loki import SEGUNDO, LectorLoki, parsear


def respuesta_loki(*eventos: tuple[int, dict, dict]) -> dict:
    return {
        "status": "success",
        "data": {
            "result": [
                {
                    "stream": {"resultado": "ok", "trace_id": "ab" * 16, **etiquetas},
                    "values": [[str(ts), json.dumps(c)]],
                }
                for ts, c, etiquetas in eventos
            ]
        },
    }


CUERPO = {"mensaje": "Hola", "respuesta": "¡Hola!", "herramientas": [], "regla_injection": None}


def test_parsear_ordena_y_omite_lineas_rotas():
    datos = respuesta_loki((20, CUERPO, {}), (10, CUERPO, {"resultado": "bloqueada"}))
    datos["data"]["result"].append({"stream": {}, "values": [["15", "esto no es json"]]})
    registros = parsear(datos)
    assert [r.timestamp_ns for r in registros] == [10, 20]
    assert registros[0].resultado == "bloqueada"
    assert registros[1].trace_id == "ab" * 16


class LokiFalso:
    def __init__(self, paginas: list[dict]):
        self.paginas = paginas
        self.pedidos: list[dict] = []

    def __call__(self, url: str) -> dict:
        self.pedidos.append(dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query)))
        return self.paginas.pop(0) if self.paginas else respuesta_loki()


def test_cursor_no_repite_ni_salta_ventanas():
    ahora = [1000 * SEGUNDO]
    loki = LokiFalso([respuesta_loki((990 * SEGUNDO, CUERPO, {}))])
    lector = LectorLoki("http://loki:3100", margen_s=15, inicial_s=120, reloj=lambda: ahora[0], abrir=loki)

    assert len(lector.nuevos()) == 1
    ahora[0] += 60 * SEGUNDO
    assert lector.nuevos() == []

    primera, segunda = loki.pedidos
    assert int(primera["start"]) == (1000 - 15 - 120) * SEGUNDO
    assert int(primera["end"]) == (1000 - 15) * SEGUNDO
    # La segunda ventana empieza justo donde terminó la primera.
    assert int(segunda["start"]) == int(primera["end"])
    assert int(segunda["end"]) == (1060 - 15) * SEGUNDO


def test_pagina_llena_pide_la_siguiente():
    loki = LokiFalso([respuesta_loki((1, CUERPO, {}), (2, CUERPO, {})), respuesta_loki((3, CUERPO, {}))])
    lector = LectorLoki("http://loki:3100", lote=2, reloj=lambda: 1000 * SEGUNDO, abrir=loki)
    assert [r.timestamp_ns for r in lector.nuevos()] == [1, 2, 3]
    assert int(loki.pedidos[1]["start"]) == 3


def test_si_loki_falla_el_cursor_no_avanza():
    def caido(_url: str) -> dict:
        raise OSError("connection refused")

    lector = LectorLoki("http://loki:3100", reloj=lambda: 1000 * SEGUNDO, abrir=caido)
    with pytest.raises(OSError):
        lector.nuevos()
    assert lector.cursor is None
