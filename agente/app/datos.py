"""Base de datos SQLite sintética de una ferretería.

Usa el mismo esquema de `productos` y `categorias` del proyecto
Sistema-de-Inventario-Ferre, más una tabla `pedidos` para el agente.
Los datos son inventados: no hay información real de ningún negocio.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

ESQUEMA = """
CREATE TABLE IF NOT EXISTS categorias (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre      TEXT NOT NULL UNIQUE,
    descripcion TEXT
);
CREATE TABLE IF NOT EXISTS productos (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo         TEXT NOT NULL UNIQUE,
    nombre         TEXT NOT NULL,
    descripcion    TEXT,
    precio_compra  REAL NOT NULL DEFAULT 0,
    precio_venta   REAL NOT NULL DEFAULT 0,
    stock          INTEGER NOT NULL DEFAULT 0,
    stock_minimo   INTEGER NOT NULL DEFAULT 5,
    categoria_id   INTEGER REFERENCES categorias(id),
    fecha_registro TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS pedidos (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    numero     TEXT UNIQUE,
    codigo     TEXT NOT NULL REFERENCES productos(codigo),
    cantidad   INTEGER NOT NULL CHECK (cantidad > 0),
    total      REAL NOT NULL,
    fecha      TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

CATEGORIAS = [
    ("Plomería", "Tubería, grifería y accesorios"),
    ("Eléctrico", "Cables, tomas, interruptores y bombillos"),
    ("Herramientas", "Herramienta manual y eléctrica"),
    ("Pinturas", "Pinturas, brochas y rodillos"),
    ("Tornillería", "Tornillos, chazos, puntillas y tuercas"),
    ("Construcción", "Cemento, arena, pegantes y similares"),
]

# (codigo, nombre, descripcion, precio_compra, precio_venta, stock, stock_minimo, categoria)
PRODUCTOS = [
    ("PLO-001", "Tubo PVC 1/2 pulgada", "Tubo de presión x 6 m", 9800, 14500, 120, 20, "Plomería"),
    ("PLO-002", "Codo PVC 1/2 pulgada", "Codo de 90 grados", 450, 900, 400, 50, "Plomería"),
    ("PLO-003", "Llave de paso 1/2 pulgada", "Llave de bola metálica", 12500, 19900, 35, 10, "Plomería"),
    ("PLO-004", "Grifo para lavaplatos", "Grifo cuello de ganso cromado", 48000, 79900, 8, 5, "Plomería"),
    ("PLO-005", "Cinta teflón", "Rollo de 10 m", 900, 2000, 250, 30, "Plomería"),
    ("PLO-006", "Sifón para lavamanos", "Sifón flexible plástico", 7500, 13900, 3, 6, "Plomería"),
    ("ELE-001", "Cable número 12", "Cable THHN por metro", 2100, 3500, 900, 200, "Eléctrico"),
    ("ELE-002", "Toma doble", "Toma corriente doble con polo a tierra", 5200, 9500, 80, 15, "Eléctrico"),
    ("ELE-003", "Interruptor sencillo", "Interruptor de pared blanco", 4300, 7900, 60, 15, "Eléctrico"),
    ("ELE-004", "Bombillo LED 9W", "Luz blanca, rosca E27", 3800, 6900, 150, 30, "Eléctrico"),
    ("ELE-005", "Breaker 20 amperios", "Breaker enchufable monopolar", 14500, 24900, 4, 8, "Eléctrico"),
    ("ELE-006", "Cinta aislante", "Cinta negra 18 m", 1900, 3900, 200, 25, "Eléctrico"),
    ("HER-001", "Martillo de uña", "Martillo 16 oz mango de fibra", 18000, 32900, 25, 5, "Herramientas"),
    ("HER-002", "Destornillador de pala", "Destornillador 1/4 x 6 pulgadas", 5500, 9900, 40, 10, "Herramientas"),
    ("HER-003", "Taladro percutor", "Taladro 600W con maletín", 165000, 249900, 6, 3, "Herramientas"),
    ("HER-004", "Flexómetro 5 metros", "Cinta métrica con freno", 9000, 16900, 30, 8, "Herramientas"),
    ("HER-005", "Alicate universal", "Alicate 8 pulgadas", 14000, 24500, 0, 5, "Herramientas"),
    ("HER-006", "Juego de brocas", "Brocas para metal y concreto x 10", 21000, 38900, 12, 4, "Herramientas"),
    ("PIN-001", "Pintura vinilo blanco galón", "Vinilo tipo 1 para interiores", 52000, 84900, 40, 10, "Pinturas"),
    ("PIN-002", "Pintura esmalte negro cuarto", "Esmalte sintético brillante", 21000, 34900, 18, 6, "Pinturas"),
    ("PIN-003", "Brocha 3 pulgadas", "Brocha de cerda natural", 4500, 8500, 70, 12, "Pinturas"),
    ("PIN-004", "Rodillo de felpa 9 pulgadas", "Rodillo con mango", 9500, 17500, 22, 6, "Pinturas"),
    ("PIN-005", "Lija de agua 150", "Pliego de lija", 1200, 2500, 5, 20, "Pinturas"),
    ("TOR-001", "Tornillo drywall 6x1", "Caja por 100 unidades", 6500, 11900, 90, 15, "Tornillería"),
    ("TOR-002", "Chazo plástico 1/4", "Bolsa por 50 unidades", 2500, 4900, 140, 20, "Tornillería"),
    ("TOR-003", "Puntilla 2 pulgadas", "Libra de puntilla con cabeza", 3900, 6900, 60, 15, "Tornillería"),
    ("TOR-004", "Tuerca hexagonal 3/8", "Bolsa por 20 unidades", 3100, 5900, 2, 10, "Tornillería"),
    ("CON-001", "Cemento gris 50 kg", "Bulto de cemento de uso general", 29500, 36900, 75, 20, "Construcción"),
    ("CON-002", "Pegante para cerámica 25 kg", "Bulto de pegacor", 21000, 31900, 30, 10, "Construcción"),
    ("CON-003", "Arena de pega", "Bulto de 40 kg", 6500, 10900, 55, 15, "Construcción"),
    ("CON-004", "Impermeabilizante galón", "Manto líquido para techos", 68000, 109900, 9, 4, "Construcción"),
]


def conectar(ruta: Path) -> sqlite3.Connection:
    conexion = sqlite3.connect(ruta, timeout=5)
    conexion.row_factory = sqlite3.Row
    conexion.execute("PRAGMA foreign_keys = ON")
    return conexion


def asegurar_base(ruta: Path) -> None:
    """Crea la base con datos semilla si no existe o está vacía."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    # closing() cierra la conexión; el "with" interno hace commit (o rollback si falla).
    with closing(conectar(ruta)) as conexion, conexion:
        conexion.executescript(ESQUEMA)
        if conexion.execute("SELECT COUNT(*) FROM productos").fetchone()[0]:
            return
        conexion.executemany("INSERT INTO categorias (nombre, descripcion) VALUES (?, ?)", CATEGORIAS)
        ids = {fila["nombre"]: fila["id"] for fila in conexion.execute("SELECT id, nombre FROM categorias")}
        conexion.executemany(
            """INSERT INTO productos (codigo, nombre, descripcion, precio_compra, precio_venta,
                                      stock, stock_minimo, categoria_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            [(*p[:7], ids[p[7]]) for p in PRODUCTOS],
        )
