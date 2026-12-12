"""Herramientas (tools) que el agente puede llamar.

Cada herramienta tiene un esquema JSON con el mismo formato que usan las APIs
de LLM (name, description, input_schema), así el mismo catálogo sirve para el
proveedor simulado, Ollama o Claude.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any

from .datos import conectar
from .texto import normalizar, palabras, raiz

CANTIDAD_MAXIMA = 1000  # unidades por pedido


class ErrorHerramienta(Exception):
    """Error esperado de negocio o de argumentos (se devuelve al modelo como resultado)."""


CATALOGO: list[dict[str, Any]] = [
    {
        "name": "buscar_producto",
        "description": "Busca productos de la ferretería por nombre o descripción. "
        "Devuelve código, nombre, categoría y precio de venta en pesos colombianos.",
        "input_schema": {
            "type": "object",
            "properties": {
                "consulta": {"type": "string", "description": "Palabras a buscar, p. ej. 'tubo pvc'"},
                "limite": {"type": "integer", "minimum": 1, "maximum": 10},
            },
            "required": ["consulta"],
            "additionalProperties": False,
        },
    },
    {
        "name": "consultar_stock",
        "description": "Consulta las unidades disponibles de un producto por su código.",
        "input_schema": {
            "type": "object",
            "properties": {"codigo": {"type": "string", "description": "Código, p. ej. 'PLO-001'"}},
            "required": ["codigo"],
            "additionalProperties": False,
        },
    },
    {
        "name": "consultar_politica",
        "description": "Devuelve la política de la tienda sobre un tema: devoluciones, "
        "garantia, horario, envios o pagos.",
        "input_schema": {
            "type": "object",
            "properties": {"tema": {"type": "string"}},
            "required": ["tema"],
            "additionalProperties": False,
        },
    },
    {
        "name": "crear_pedido",
        "description": "Crea un pedido de un producto y descuenta el stock. Falla si no hay unidades suficientes.",
        "input_schema": {
            "type": "object",
            "properties": {
                "codigo": {"type": "string"},
                "cantidad": {"type": "integer", "minimum": 1, "maximum": CANTIDAD_MAXIMA},
            },
            "required": ["codigo", "cantidad"],
            "additionalProperties": False,
        },
    },
    {
        "name": "productos_por_reponer",
        "description": "Lista los productos con stock en el mínimo o por debajo.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
]

POLITICAS = {
    "devoluciones": "Aceptamos devoluciones hasta 30 días después de la compra, con la factura "
    "y el producto sin uso en su empaque. Las herramientas eléctricas solo se cambian por "
    "defecto de fábrica.",
    "garantia": "Las herramientas eléctricas tienen 12 meses de garantía y la grifería 6 meses. "
    "Trae la factura y el producto a la tienda.",
    "horario": "Lunes a sábado de 7:00 a. m. a 6:00 p. m.; domingos y festivos de 8:00 a. m. a 1:00 p. m.",
    "envios": "Hacemos domicilios en Medellín y el Valle de Aburrá: gratis desde $150.000, si no "
    "cuestan $8.000. Si pides antes de las 2:00 p. m., llega el mismo día.",
    "pagos": "Recibimos efectivo, tarjetas débito y crédito, transferencias y pagos inmediatos Bre-B con QR o llave.",
}


class Herramientas:
    def __init__(self, db_ruta: Path) -> None:
        self._db_ruta = db_ruta
        self._funciones: dict[str, Callable[..., dict[str, Any]]] = {
            "buscar_producto": self.buscar_producto,
            "consultar_stock": self.consultar_stock,
            "consultar_politica": self.consultar_politica,
            "crear_pedido": self.crear_pedido,
            "productos_por_reponer": self.productos_por_reponer,
        }

    @property
    def nombres(self) -> list[str]:
        return list(self._funciones)

    def ejecutar(self, nombre: str, argumentos: dict[str, Any]) -> dict[str, Any]:
        funcion = self._funciones.get(nombre)
        if funcion is None:
            raise ErrorHerramienta(f"herramienta desconocida: {nombre}")
        try:
            return funcion(**argumentos)
        except TypeError as error:  # argumentos que no coinciden con la firma
            raise ErrorHerramienta(f"argumentos inválidos para {nombre}: {error}") from error

    # --- herramientas -----------------------------------------------------

    def buscar_producto(self, consulta: str, limite: int = 3) -> dict[str, Any]:
        terminos = [raiz(p) for p in palabras(consulta) if len(p) >= 3]
        if not terminos:
            raise ErrorHerramienta("la consulta no tiene palabras para buscar")
        with closing(conectar(self._db_ruta)) as conexion:
            filas = conexion.execute(
                """SELECT p.codigo, p.nombre, p.descripcion, p.precio_venta, c.nombre AS categoria
                   FROM productos p LEFT JOIN categorias c ON c.id = p.categoria_id"""
            ).fetchall()

        def coincide(termino: str, texto: str) -> bool:
            return any(raiz(p).startswith(termino) for p in palabras(texto))

        # Una palabra en el nombre vale el doble que en la descripción o la categoría:
        # "pintura blanca" es la pintura de vinilo blanco, no el bombillo de "luz blanca".
        puntuados = []
        for fila in filas:
            puntaje = sum(
                2
                if coincide(t, fila["nombre"])
                else 1
                if coincide(t, f"{fila['descripcion']} {fila['categoria']}")
                else 0
                for t in terminos
            )
            if puntaje:
                puntuados.append((puntaje, fila))
        # Solo los que mejor coinciden: con "tubo pvc" sale el tubo, no también el codo.
        mejor = max((puntaje for puntaje, _ in puntuados), default=0)
        puntuados = sorted((par for par in puntuados if par[0] == mejor), key=lambda par: par[1]["codigo"])
        return {
            "productos": [
                {
                    "codigo": f["codigo"],
                    "nombre": f["nombre"],
                    "categoria": f["categoria"],
                    "precio_venta": f["precio_venta"],
                }
                for _, f in puntuados[: max(1, min(int(limite), 10))]
            ]
        }

    def consultar_stock(self, codigo: str) -> dict[str, Any]:
        with closing(conectar(self._db_ruta)) as conexion:
            fila = conexion.execute(
                "SELECT codigo, nombre, stock, stock_minimo FROM productos WHERE codigo = ?",
                (codigo.strip().upper(),),
            ).fetchone()
        if fila is None:
            raise ErrorHerramienta(f"no existe el producto {codigo}")
        estado = "agotado" if fila["stock"] == 0 else "bajo" if fila["stock"] <= fila["stock_minimo"] else "disponible"
        return {**dict(fila), "estado": estado}

    def consultar_politica(self, tema: str) -> dict[str, Any]:
        clave = normalizar(tema).strip()
        for nombre, texto in POLITICAS.items():
            if nombre.startswith(clave[:5]) or clave.startswith(nombre[:5]):
                return {"tema": nombre, "texto": texto}
        raise ErrorHerramienta(f"no hay política sobre '{tema}'; temas: {', '.join(POLITICAS)}")

    def crear_pedido(self, codigo: str, cantidad: int) -> dict[str, Any]:
        cantidad = int(cantidad)
        # El esquema de CATALOGO ya dice 1 a 1000, pero eso solo lo lee el modelo: aquí se
        # hace cumplir (OWASP LLM06, agencia excesiva). Un modelo confundido o manipulado no
        # puede vaciar el inventario en un solo pedido.
        if not 1 <= cantidad <= CANTIDAD_MAXIMA:
            raise ErrorHerramienta(f"la cantidad debe estar entre 1 y {CANTIDAD_MAXIMA}")
        codigo = codigo.strip().upper()
        with closing(conectar(self._db_ruta)) as conexion:
            # BEGIN IMMEDIATE bloquea escrituras: dos pedidos a la vez no venden el mismo stock.
            conexion.execute("BEGIN IMMEDIATE")
            try:
                fila = conexion.execute(
                    "SELECT nombre, stock, precio_venta FROM productos WHERE codigo = ?", (codigo,)
                ).fetchone()
                if fila is None:
                    raise ErrorHerramienta(f"no existe el producto {codigo}")
                if fila["stock"] < cantidad:
                    raise ErrorHerramienta(
                        f"stock insuficiente de {fila['nombre']}: hay {fila['stock']}, pediste {cantidad}"
                    )
                total = fila["precio_venta"] * cantidad
                conexion.execute("UPDATE productos SET stock = stock - ? WHERE codigo = ?", (cantidad, codigo))
                cursor = conexion.execute(
                    "INSERT INTO pedidos (codigo, cantidad, total) VALUES (?, ?, ?)",
                    (codigo, cantidad, total),
                )
                numero = f"P-{cursor.lastrowid:05d}"
                conexion.execute("UPDATE pedidos SET numero = ? WHERE id = ?", (numero, cursor.lastrowid))
                conexion.commit()
            except Exception:
                conexion.rollback()
                raise
        return {"pedido": numero, "codigo": codigo, "nombre": fila["nombre"], "cantidad": cantidad, "total": total}

    def productos_por_reponer(self) -> dict[str, Any]:
        with closing(conectar(self._db_ruta)) as conexion:
            filas = conexion.execute(
                """SELECT codigo, nombre, stock, stock_minimo FROM productos
                   WHERE stock <= stock_minimo ORDER BY stock, codigo"""
            ).fetchall()
        return {"productos": [dict(f) for f in filas]}
