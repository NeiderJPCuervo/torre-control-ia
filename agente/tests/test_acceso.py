"""Llave de API y límite de peticiones de /chat (app/acceso.py)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.acceso import MAX_CLIENTES, Acceso, Limitador


class Reloj:
    def __init__(self) -> None:
        self.ahora = 1000.0

    def __call__(self) -> float:
        return self.ahora


def test_limitador_permite_la_rafaga_y_luego_pide_esperar():
    reloj = Reloj()
    limitador = Limitador(por_minuto=3, reloj=reloj)
    assert [limitador.espera("a") for _ in range(3)] == [0, 0, 0]
    # 3 por minuto = una ficha cada 20 s.
    assert limitador.espera("a") == pytest.approx(20)
    reloj.ahora += 20
    assert limitador.espera("a") == 0
    assert limitador.espera("a") > 0


def test_limitador_separa_clientes():
    limitador = Limitador(por_minuto=1, reloj=Reloj())
    assert limitador.espera("a") == 0
    assert limitador.espera("a") > 0
    assert limitador.espera("b") == 0


def test_limitador_no_acumula_mas_que_la_rafaga():
    reloj = Reloj()
    limitador = Limitador(por_minuto=2, reloj=reloj)
    reloj.ahora += 3600  # una hora sin pedir nada no da 120 fichas, solo 2
    limitador.espera("a")
    assert [limitador.espera("a") for _ in range(2)][-1] > 0


def test_limitador_tiene_memoria_acotada():
    reloj = Reloj()
    limitador = Limitador(por_minuto=60, reloj=reloj)
    for i in range(MAX_CLIENTES + 50):
        limitador.espera(f"ip:{i}")
    assert len(limitador._baldes) <= MAX_CLIENTES


def test_sin_llaves_ni_limite_todo_pasa():
    acceso = Acceso(llaves=(), limite_por_minuto=0)
    assert not acceso.exige_llave
    assert all(acceso.revisar(None, "10.0.0.1") is None for _ in range(100))


def test_llaves():
    acceso = Acceso(llaves=("vieja", "nueva"), limite_por_minuto=0)
    assert acceso.revisar(None, "ip").motivo == "sin_llave"
    assert acceso.revisar("otra", "ip").motivo == "llave_invalida"
    # Dos llaves válidas a la vez: así se rota una sin cortar el servicio.
    assert acceso.revisar("vieja", "ip") is None
    assert acceso.revisar("nueva", "ip") is None


def test_el_limite_es_por_llave_y_no_por_ip():
    acceso = Acceso(llaves=("a", "b"), limite_por_minuto=1, reloj=Reloj())
    assert acceso.revisar("a", "1.1.1.1") is None
    rechazo = acceso.revisar("a", "2.2.2.2")  # otra IP, misma llave: mismo balde
    assert rechazo.estado == 429 and rechazo.reintentar_en == 60
    assert acceso.revisar("b", "1.1.1.1") is None


def test_sin_llaves_el_limite_es_por_ip():
    acceso = Acceso(llaves=(), limite_por_minuto=1, reloj=Reloj())
    assert acceso.revisar(None, "1.1.1.1") is None
    assert acceso.revisar(None, "1.1.1.1").motivo == "limite"
    assert acceso.revisar(None, "2.2.2.2") is None


@pytest.fixture
def cliente_protegido(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_RUTA", str(tmp_path / "api.db"))
    monkeypatch.setenv("LATENCIA_FACTOR", "0")
    monkeypatch.setenv("AGENTE_LLAVES", "llave-1, llave-2")
    monkeypatch.setenv("LIMITE_POR_MINUTO", "2")
    from app.main import app

    with TestClient(app) as cliente:
        yield cliente


def test_chat_exige_llave(cliente_protegido, metricas):
    respuesta = cliente_protegido.post("/chat", json={"mensaje": "hola"})
    assert respuesta.status_code == 401
    assert respuesta.headers["WWW-Authenticate"] == "Bearer"
    malo = cliente_protegido.post("/chat", json={"mensaje": "hola"}, headers={"Authorization": "Bearer otra"})
    assert malo.status_code == 401
    motivos = {p.attributes["motivo"] for p in metricas()["agente.solicitudes.rechazadas"]}
    assert {"sin_llave", "llave_invalida"} <= motivos


def test_chat_rechaza_antes_de_validar_el_cuerpo(cliente_protegido):
    # Sin llave, ni siquiera se mira el cuerpo: 401 y no 422.
    assert cliente_protegido.post("/chat", json={"mensaje": ""}).status_code == 401


def test_chat_con_llave_y_limite(cliente_protegido):
    cabecera = {"Authorization": "Bearer llave-2"}
    for _ in range(2):
        assert cliente_protegido.post("/chat", json={"mensaje": "hola"}, headers=cabecera).status_code == 200
    respuesta = cliente_protegido.post("/chat", json={"mensaje": "hola"}, headers=cabecera)
    assert respuesta.status_code == 429
    assert int(respuesta.headers["Retry-After"]) >= 1


def test_salud_y_metrics_no_piden_llave(cliente_protegido):
    # Los usan las probes de Kubernetes y Prometheus: no deben depender de la llave.
    assert cliente_protegido.get("/salud").status_code == 200
    assert cliente_protegido.get("/metrics").status_code == 200
