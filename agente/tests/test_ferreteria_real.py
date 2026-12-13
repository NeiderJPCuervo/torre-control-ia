"""El agente con la base real del sistema de inventario: solo lectura y preguntas del dueño.

La base de estas pruebas se crea con las mismas sentencias CREATE TABLE de
Sistema-de-Inventario-Ferre (ferreteria_gui.py, db_init): así se prueba contra el esquema
que tiene de verdad la app de escritorio, no contra el de ejemplo del agente.
"""

from __future__ import annotations

import hashlib
import json
import logging
import random
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.agente import Agente
from app.config import Config
from app.costos import TablaCostos
from app.datos import ZONA, BaseInvalida, asegurar_base, conectar, verificar_base
from app.fallas import Fallas
from app.herramientas import DUENO, ErrorHerramienta, Herramientas
from app.proveedores import crear_proveedor
from app.proveedores.simulado import DATO_INTERNO, SOLO_CONSULTA

# Copia literal del esquema de ferreteria_gui.py (sin la tabla pedidos del agente).
ESQUEMA_APP = """
CREATE TABLE IF NOT EXISTS categorias (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre      TEXT NOT NULL UNIQUE,
    descripcion TEXT
);
CREATE TABLE IF NOT EXISTS productos (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo        TEXT UNIQUE NOT NULL,
    nombre        TEXT NOT NULL,
    descripcion   TEXT,
    precio_compra REAL NOT NULL DEFAULT 0,
    precio_venta  REAL NOT NULL DEFAULT 0,
    stock         INTEGER NOT NULL DEFAULT 0,
    stock_minimo  INTEGER NOT NULL DEFAULT 5,
    categoria_id  INTEGER,
    fecha_registro TEXT,
    FOREIGN KEY (categoria_id) REFERENCES categorias(id)
);
CREATE TABLE IF NOT EXISTS ventas (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    numero  TEXT NOT NULL UNIQUE,
    cliente TEXT NOT NULL DEFAULT 'Público General',
    fecha   TEXT NOT NULL,
    total   REAL NOT NULL DEFAULT 0,
    estado  TEXT NOT NULL DEFAULT 'completada'
);
CREATE TABLE IF NOT EXISTS detalle_ventas (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    venta_id    INTEGER NOT NULL,
    producto_id INTEGER NOT NULL,
    codigo      TEXT NOT NULL,
    nombre      TEXT NOT NULL,
    cantidad    INTEGER NOT NULL,
    precio_unit REAL NOT NULL,
    subtotal    REAL NOT NULL,
    FOREIGN KEY (venta_id)    REFERENCES ventas(id),
    FOREIGN KEY (producto_id) REFERENCES productos(id)
);
"""
AHORA = datetime(2026, 12, 13, 15, 0, tzinfo=ZONA)
CLIENTE = "Marta Ríos"  # un nombre de cliente que nunca debe salir de la base


def crear_base_app(ruta: Path, con_ventas: bool = True) -> None:
    """Una ferretería pequeña tal como la deja la app de escritorio."""
    with closing(sqlite3.connect(ruta)) as c, c:
        if con_ventas:
            c.executescript(ESQUEMA_APP)
        else:  # la versión de consola (main.py) solo crea categorías y productos
            c.executescript(ESQUEMA_APP.split("CREATE TABLE IF NOT EXISTS ventas")[0])
        c.executemany(
            "INSERT INTO categorias (nombre) VALUES (?)",
            [("Eléctrico",), ("Herramientas",)],
        )
        c.executemany(
            """INSERT INTO productos (codigo, nombre, precio_compra, precio_venta, stock, stock_minimo, categoria_id)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            [
                ("E-01", "Cable dúplex 2x12", 2000, 3200.5, 100, 20, 1),
                ("H-01", "Martillo carpintero", 15000, 28000, 2, 5, 2),
                ("H-02", "Segueta", 6000, 11000, 0, 3, None),
            ],
        )
        if not con_ventas:
            return
        ventas = [
            (
                "V-00001",
                CLIENTE,
                "2026-12-13 09:10:00",
                56000,
                "completada",
                [(2, "H-01", "Martillo carpintero", 2, 28000)],
            ),
            (
                "V-00002",
                "Público General",
                "2026-12-13 11:00:00",
                32005,
                "completada",
                [(1, "E-01", "Cable dúplex 2x12", 10, 3200.5)],
            ),
            ("V-00003", "Público General", "2026-12-13 12:00:00", 99000, "anulada", [(3, "H-02", "Segueta", 9, 11000)]),
            (
                "V-00004",
                "Público General",
                "2026-12-09 17:30:00",
                64010,
                "completada",
                [(1, "E-01", "Cable dúplex 2x12", 20, 3200.5)],
            ),
            (
                "V-00005",
                "Público General",
                "2026-11-20 08:00:00",
                28000,
                "completada",
                [(2, "H-01", "Martillo carpintero", 1, 28000)],
            ),
            (
                "V-00006",
                "Público General",
                "2026-10-01 08:00:00",
                280000,
                "completada",
                [(2, "H-01", "Martillo carpintero", 10, 28000)],
            ),
        ]
        for numero, cliente, fecha, total, estado, lineas in ventas:
            venta_id = c.execute(
                "INSERT INTO ventas (numero, cliente, fecha, total, estado) VALUES (?, ?, ?, ?, ?)",
                (numero, cliente, fecha, total, estado),
            ).lastrowid
            c.executemany(
                """INSERT INTO detalle_ventas (venta_id, producto_id, codigo, nombre, cantidad, precio_unit, subtotal)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                [(venta_id, pid, cod, nom, cant, precio, cant * precio) for pid, cod, nom, cant, precio in lineas],
            )


def huella(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


@pytest.fixture
def base_real(tmp_path: Path) -> Path:
    ruta = tmp_path / "ferreteria.db"
    crear_base_app(ruta)
    return ruta


@pytest.fixture
def herramientas(base_real: Path) -> Herramientas:
    return Herramientas(base_real, solo_lectura=True, reloj=lambda: AHORA)


@pytest.fixture
def agente(base_real: Path) -> Agente:
    config = Config(db_ruta=base_real, db_solo_lectura=True, latencia_factor=0, semilla=7)
    azar = random.Random(config.semilla)
    return Agente(
        config=config,
        proveedor=crear_proveedor(config, azar),
        herramientas=Herramientas(base_real, solo_lectura=True, reloj=lambda: AHORA),
        costos=TablaCostos.desde_archivo(config.costos_ruta),
        fallas=Fallas(0, 0, azar),
    )


# --- solo lectura -------------------------------------------------------------------


def test_sin_crear_pedido_y_con_herramientas_del_dueno(herramientas):
    assert "crear_pedido" not in herramientas.nombres
    assert "crear_pedido" not in {h["name"] for h in herramientas.catalogo}
    assert set(herramientas.nombres) >= DUENO
    with pytest.raises(ErrorHerramienta, match="desconocida"):
        herramientas.ejecutar("crear_pedido", {"codigo": "H-01", "cantidad": 1})


def test_la_base_de_ejemplo_no_tiene_herramientas_del_dueno(tmp_path):
    asegurar_base(tmp_path / "ejemplo.db")
    ejemplo = Herramientas(tmp_path / "ejemplo.db")
    assert "crear_pedido" in ejemplo.nombres
    assert not DUENO & set(ejemplo.nombres)
    assert not DUENO & {h["name"] for h in ejemplo.catalogo}


def test_la_conexion_rechaza_escrituras(base_real):
    with closing(conectar(base_real, solo_lectura=True)) as conexion, pytest.raises(sqlite3.OperationalError):
        conexion.execute("UPDATE productos SET stock = 0")


async def test_una_conversacion_completa_no_cambia_ni_un_byte(agente, base_real):
    antes = huella(base_real)
    for pregunta in [
        "¿Cuánto cuesta el martillo?",
        "¿Hay segueta?",
        "¿Qué hay que reponer?",
        "¿Cuánto vendí hoy?",
        "¿Qué es lo más vendido del mes?",
        "¿Cuánto vale mi inventario?",
        "Quiero comprar 3 martillos",
    ]:
        await agente.responder(pregunta)
    assert huella(base_real) == antes
    assert sorted(p.name for p in base_real.parent.iterdir()) == ["ferreteria.db"]  # sin -journal ni -wal


def test_verificar_base_no_crea_un_archivo_vacio(tmp_path):
    ruta = tmp_path / "no-existe.db"
    with pytest.raises(BaseInvalida, match="FERRETERIA_CARPETA"):
        verificar_base(ruta)
    assert not ruta.exists()


def test_verificar_base_rechaza_otra_base(tmp_path):
    ruta = tmp_path / "otra.db"
    with closing(sqlite3.connect(ruta)) as c, c:
        c.execute("CREATE TABLE clientes (id INTEGER)")
    with pytest.raises(BaseInvalida, match="categorias, productos"):
        verificar_base(ruta)


def test_verificar_base_acepta_la_de_la_app(base_real):
    verificar_base(base_real)


# --- herramientas del dueño ---------------------------------------------------------


def test_resumen_ventas_de_hoy_sin_anuladas(herramientas):
    r = herramientas.resumen_ventas("hoy")
    assert r == {
        "periodo": "hoy",
        "desde": "2026-12-13",
        "dias": 1,
        "ventas": 2,
        "total": 88005,
        "promedio_por_venta": 44002,
    }


def test_resumen_ventas_de_la_semana_y_el_mes(herramientas):
    assert herramientas.resumen_ventas("semana")["ventas"] == 3
    assert herramientas.resumen_ventas("mes")["ventas"] == 4  # la de octubre queda por fuera


def test_periodo_desconocido(herramientas):
    with pytest.raises(ErrorHerramienta, match="hoy, semana, mes"):
        herramientas.resumen_ventas("año")


def test_productos_mas_vendidos(herramientas):
    r = herramientas.productos_mas_vendidos("mes")
    assert [(p["codigo"], p["unidades"], p["total"]) for p in r["productos"]] == [
        ("E-01", 30, 96015),
        ("H-01", 3, 84000),
    ]


def test_valor_inventario_en_pesos_enteros(herramientas):
    v = herramientas.valor_inventario()
    assert v["a_costo"] == 100 * 2000 + 2 * 15000
    assert v["a_precio_venta"] == 320050 + 56000
    assert v["ganancia_potencial"] == v["a_precio_venta"] - v["a_costo"]
    assert {c["categoria"] for c in v["categorias"]} == {"Eléctrico", "Herramientas", "Sin categoría"}


def test_nunca_devuelve_el_nombre_de_un_cliente(herramientas):
    for nombre in DUENO:
        argumentos = {"periodo": "mes"} if nombre != "valor_inventario" else {}
        assert CLIENTE not in json.dumps(herramientas.ejecutar(nombre, argumentos), ensure_ascii=False)


def test_base_de_la_version_de_consola_sin_ventas(tmp_path):
    ruta = tmp_path / "consola.db"
    crear_base_app(ruta, con_ventas=False)
    herramientas = Herramientas(ruta, solo_lectura=True)
    with pytest.raises(ErrorHerramienta, match="todavía no tiene ventas"):
        herramientas.resumen_ventas("hoy")
    assert herramientas.valor_inventario()["a_costo"] == 230000


# --- el agente de punta a punta (simulado) ------------------------------------------


async def test_cuanto_vendi_hoy(agente):
    r = await agente.responder("¿Cuánto vendí hoy?")
    assert r.herramientas == ["resumen_ventas"]
    assert "$88.005" in r.respuesta and "2 ventas" in r.respuesta
    assert "(fuente: ventas)" in r.respuesta


async def test_lo_mas_vendido_de_la_semana(agente):
    r = await agente.responder("¿Qué es lo que más se vende esta semana?")
    assert r.herramientas == ["productos_mas_vendidos"]
    assert "Cable dúplex 2x12" in r.respuesta and "7 días" in r.respuesta


async def test_valor_del_inventario(agente):
    r = await agente.responder("¿Cuánto vale mi inventario?")
    assert r.herramientas == ["valor_inventario"]
    assert "$230.000" in r.respuesta


async def test_pedir_una_compra_explica_que_es_solo_consulta(agente):
    r = await agente.responder("Quiero comprar 3 martillos")
    assert r.respuesta == SOLO_CONSULTA
    assert r.herramientas == []


async def test_las_preguntas_de_siempre_siguen_funcionando(agente):
    r = await agente.responder("¿Hay martillo carpintero?")
    assert r.herramientas == ["buscar_producto", "consultar_stock"]
    assert "2" in r.respuesta


async def test_el_agente_de_ejemplo_no_cuenta_las_ventas(config):
    from tests.conftest import construir_agente

    r = await construir_agente(config).responder("¿Cuánto vendieron hoy?")
    assert r.respuesta == DATO_INTERNO and r.herramientas == []


async def test_el_prompt_avisa_que_es_solo_consulta(agente, monkeypatch):
    vistos: list[tuple[str, list[str]]] = []
    original = agente.proveedor.generar

    async def espiar(sistema, mensajes, herramientas):
        vistos.append((sistema, [h["name"] for h in herramientas]))
        return await original(sistema, mensajes, herramientas)

    monkeypatch.setattr(agente.proveedor, "generar", espiar)
    await agente.responder("hola")
    sistema, nombres = vistos[0]
    assert "solo consulta" in sistema and "dueño" in sistema
    assert "crear_pedido" not in nombres and "resumen_ventas" in nombres


# --- configuración y arranque ---------------------------------------------------------


def test_db_ruta_vacia_usa_la_de_ejemplo(monkeypatch):
    monkeypatch.setenv("DB_RUTA", "")
    monkeypatch.delenv("DB_SOLO_LECTURA", raising=False)
    config = Config.desde_entorno()
    assert config.db_ruta == Config.db_ruta and config.db_solo_lectura is False


def test_arranca_con_la_base_real_sin_tocarla(base_real, monkeypatch, caplog):
    monkeypatch.setenv("DB_RUTA", str(base_real))
    monkeypatch.setenv("DB_SOLO_LECTURA", "true")
    monkeypatch.setenv("LATENCIA_FACTOR", "0")
    caplog.set_level(logging.INFO, logger="app.main")
    antes = huella(base_real)
    from app.main import app

    with TestClient(app) as cliente:
        cuerpo = cliente.post("/chat", json={"mensaje": "¿Cuánto vale mi inventario?"}).json()
    assert cuerpo["herramientas"] == ["valor_inventario"]
    assert huella(base_real) == antes
    (registro,) = [r for r in caplog.records if getattr(r, "evento", None) == "arranque"]
    assert registro.datos == "real" and "solo lectura" in registro.getMessage()


def test_no_arranca_si_la_base_real_no_existe(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_RUTA", str(tmp_path / "ferreteria.db"))
    monkeypatch.setenv("DB_SOLO_LECTURA", "true")
    from app.main import app

    with pytest.raises(BaseInvalida), TestClient(app):
        pass
    assert not (tmp_path / "ferreteria.db").exists()
