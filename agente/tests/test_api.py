"""API HTTP de punta a punta (sin red: TestClient de FastAPI)."""

from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_RUTA", str(tmp_path / "api.db"))
    monkeypatch.setenv("LATENCIA_FACTOR", "0")
    monkeypatch.setenv("SEMILLA", "3")
    from app.main import app

    with TestClient(app) as cliente:
        yield cliente


def test_salud(cliente):
    respuesta = cliente.get("/salud")
    assert respuesta.status_code == 200
    assert respuesta.json()["proveedor"] == "simulado"


def test_chat(cliente):
    respuesta = cliente.post("/chat", json={"mensaje": "¿Cuánto cuesta el cemento?", "conversacion_id": "abc-1"})
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["conversacion_id"] == "abc-1"
    assert cuerpo["herramientas"] == ["buscar_producto"]
    assert cuerpo["costo_usd"] > 0
    assert len(cuerpo["trace_id"]) == 32


def test_metrics_sin_redireccion(cliente):
    respuesta = cliente.get("/metrics", follow_redirects=False)
    assert respuesta.status_code == 200
    assert respuesta.headers["content-type"].startswith("text/plain")


def test_validacion(cliente):
    assert cliente.post("/chat", json={"mensaje": ""}).status_code == 422
    assert cliente.post("/chat", json={"mensaje": "hola", "conversacion_id": "con espacios"}).status_code == 422


def test_falla_del_modelo_es_503(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_RUTA", str(tmp_path / "api.db"))
    monkeypatch.setenv("LATENCIA_FACTOR", "0")
    monkeypatch.setenv("FALLA_LLM", "1")
    from app.main import app

    with TestClient(app) as cliente:
        assert cliente.post("/chat", json={"mensaje": "hola"}).status_code == 503


def test_resumen_sin_prometheus(cliente):
    respuesta = cliente.get("/resumen")
    assert respuesta.status_code == 200
    assert respuesta.json() == {"disponible": False, "motivo": "PROMETHEUS_URL está vacía."}


def test_trazas_valida_el_id(cliente):
    assert cliente.get("/trazas/no-es-un-id").status_code == 422


def test_trazas_sin_tempo(cliente):
    respuesta = cliente.get("/trazas/" + "ab" * 16)
    assert respuesta.status_code == 503
    assert "Tempo" in respuesta.json()["detail"]


def test_trazas_que_aun_no_llega(cliente, monkeypatch):
    from app.main import app

    monkeypatch.setattr(app.state.resumen, "traza", lambda trace_id: None)
    respuesta = cliente.get("/trazas/" + "ab" * 16)
    assert respuesta.status_code == 404
    assert "10 s" in respuesta.json()["detail"]


def test_trazas_ok(cliente, monkeypatch):
    from app.main import app

    monkeypatch.setattr(app.state.resumen, "traza", lambda trace_id: {"trace_id": trace_id, "spans": []})
    assert cliente.get("/trazas/" + "ab" * 16).json() == {"trace_id": "ab" * 16, "spans": []}


def arranques(caplog) -> list[logging.LogRecord]:
    return [r for r in caplog.records if getattr(r, "evento", None) == "arranque"]


def test_anuncia_el_arranque_sin_fallas(cliente, caplog):
    # El fixture ya arrancó la app: se vuelve a arrancar con caplog activo.
    caplog.set_level(logging.INFO, logger="app.main")
    from app.main import app

    with TestClient(app):
        pass
    (registro,) = arranques(caplog)
    assert registro.getMessage() == "Agente arrancó con simulado; sin fallas inyectadas."
    assert registro.game_day is False


def test_anuncia_el_arranque_del_game_day(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("DB_RUTA", str(tmp_path / "api.db"))
    monkeypatch.setenv("FALLA_HERRAMIENTA", "0.3")
    monkeypatch.setenv("FALLA_LLM", "0.05")
    monkeypatch.setenv("LATENCIA_FACTOR", "3")
    caplog.set_level(logging.INFO, logger="app.main")
    from app.main import app

    with TestClient(app):
        pass
    (registro,) = arranques(caplog)
    assert registro.getMessage().endswith("fallas: herramientas 30%, modelo 5%, latencia x3.")
    assert registro.game_day is True
    assert registro.falla_herramienta == 0.3
