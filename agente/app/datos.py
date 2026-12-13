"""Base de datos SQLite de la ferretería: la de ejemplo o la real, en solo lectura.

La base de ejemplo usa el mismo esquema del proyecto Sistema-de-Inventario-Ferre
(`categorias`, `productos`, `ventas` y `detalle_ventas`), más una tabla `pedidos`
para el agente. Sus datos son inventados: no hay información real de ningún negocio.

Con DB_SOLO_LECTURA=true el agente lee la base real de la app de escritorio. Esa base
nunca se crea ni se modifica desde aquí: ver `conectar` y docs/ferreteria-real.md.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

# La app de escritorio guarda la fecha de cada venta con la hora local de Colombia.
ZONA = timezone(timedelta(hours=-5), "COT")
FORMATO_FECHA = "%Y-%m-%d %H:%M:%S"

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
    venta_id    INTEGER NOT NULL REFERENCES ventas(id),
    producto_id INTEGER NOT NULL REFERENCES productos(id),
    codigo      TEXT NOT NULL,
    nombre      TEXT NOT NULL,
    cantidad    INTEGER NOT NULL,
    precio_unit REAL NOT NULL,
    subtotal    REAL NOT NULL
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

# Ventas de ejemplo: (días atrás, hora, cliente, [(codigo, cantidad), ...]). Las fechas se
# calculan al crear la base, así "¿cuánto vendí hoy?" siempre tiene respuesta en el demo.
VENTAS = [
    (0, "08:15:00", "Público General", [("CON-001", 4), ("CON-003", 6)]),
    (0, "10:40:00", "Público General", [("PIN-001", 2), ("PIN-003", 2)]),
    (2, "16:05:00", "Público General", [("PLO-001", 3), ("PLO-002", 6), ("PLO-005", 2)]),
    (5, "11:30:00", "Público General", [("ELE-001", 25), ("ELE-002", 4)]),
    (12, "09:20:00", "Público General", [("HER-003", 1), ("HER-006", 1)]),
    (20, "15:45:00", "Público General", [("CON-001", 10), ("TOR-001", 3)]),
]


def conectar(ruta: Path, solo_lectura: bool = False) -> sqlite3.Connection:
    """Abre la base. En solo lectura, SQLite rechaza cualquier escritura (doble seguro)."""
    if solo_lectura:
        # mode=ro abre el archivo sin permiso de escritura: si no existe, falla en vez de
        # crear uno vacío. query_only además rechaza INSERT, UPDATE, DELETE y CREATE.
        conexion = sqlite3.connect(f"{ruta.resolve().as_uri()}?mode=ro", uri=True, timeout=5)
        conexion.execute("PRAGMA query_only = ON")
    else:
        conexion = sqlite3.connect(ruta, timeout=5)
        conexion.execute("PRAGMA foreign_keys = ON")
    conexion.row_factory = sqlite3.Row
    return conexion


class BaseInvalida(Exception):
    """La base real no existe o no tiene las tablas de la app de inventario."""


def verificar_base(ruta: Path) -> None:
    """Revisa, sin tocarla, que la base real tenga lo que el agente necesita."""
    if not ruta.is_file():
        raise BaseInvalida(
            f"No encuentro la base de la ferretería en {ruta}. Revisa FERRETERIA_CARPETA "
            "(la carpeta donde está ferreteria.db)."
        )
    with closing(conectar(ruta, solo_lectura=True)) as conexion:
        tablas = {fila[0] for fila in conexion.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    faltan = {"categorias", "productos"} - tablas
    if faltan:
        raise BaseInvalida(
            f"{ruta} no parece la base del sistema de inventario: le faltan las tablas {', '.join(sorted(faltan))}."
        )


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
        _sembrar_ventas(conexion)


def _sembrar_ventas(conexion: sqlite3.Connection) -> None:
    """Ventas de ejemplo con el mismo formato que guarda la app de escritorio (V-00001...)."""
    productos = {
        fila["codigo"]: fila for fila in conexion.execute("SELECT id, codigo, nombre, precio_venta FROM productos")
    }
    hoy = datetime.now(ZONA).date()
    for numero, (dias, hora, cliente, lineas) in enumerate(VENTAS, start=1):
        fecha = f"{(hoy - timedelta(days=dias)).isoformat()} {hora}"
        total = sum(productos[codigo]["precio_venta"] * cantidad for codigo, cantidad in lineas)
        cursor = conexion.execute(
            "INSERT INTO ventas (numero, cliente, fecha, total) VALUES (?, ?, ?, ?)",
            (f"V-{numero:05d}", cliente, fecha, total),
        )
        conexion.executemany(
            """INSERT INTO detalle_ventas (venta_id, producto_id, codigo, nombre, cantidad, precio_unit, subtotal)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    cursor.lastrowid,
                    productos[codigo]["id"],
                    codigo,
                    productos[codigo]["nombre"],
                    cantidad,
                    productos[codigo]["precio_venta"],
                    productos[codigo]["precio_venta"] * cantidad,
                )
                for codigo, cantidad in lineas
            ],
        )
