# Tu inventario real: el agente con la base de Sistema-de-Inventario-Ferre

Por defecto el agente atiende con una base de ejemplo (datos inventados). Con un solo comando lee la base real de [Sistema-de-Inventario-Ferre](https://github.com/NeiderJPCuervo/Sistema-de-Inventario-Ferre), la app de escritorio (Tkinter + SQLite) con la que se manejan los productos y las ventas, y responde con tus datos de verdad. Trazas, costos, alertas, evaluador y guardián funcionan igual que siempre.

## Cómo se usa

1. Busca la carpeta donde está `ferreteria.db`. La app la crea en la carpeta desde donde abres `ferreteria_gui.py` (o `main.py`).
2. Con el stack arriba (`make arriba`), corre:

   ```bash
   make ferreteria CARPETA=~/ruta/a/Sistema-de-Inventario-Ferre
   ```

3. Abre la consola en http://127.0.0.1:8030 y pregunta:

| Pregunta | Herramienta | Qué responde |
|---|---|---|
| ¿Cuánto cuesta el martillo? | `buscar_producto` | Precio de venta |
| ¿Hay cemento? | `consultar_stock` | Unidades y si está bajo o agotado |
| ¿Qué hay que reponer? | `productos_por_reponer` | Productos en su stock mínimo o por debajo |
| ¿Cuánto vendí hoy? / ¿esta semana? / ¿este mes? | `resumen_ventas` | Número de ventas, total y promedio por venta |
| ¿Qué es lo más vendido del mes? | `productos_mas_vendidos` | Unidades y total por producto |
| ¿Cuánto vale mi inventario? | `valor_inventario` | Valor a precio de costo y de venta, en total y por categoría |

`make ferreteria` guarda `FERRETERIA_CARPETA` en tu `.env`, así que `make caos`, `make claude`, `make calma` y los demás siguen usando tu inventario. `make ejemplo` vuelve a la base de ejemplo.

Las ventas cuentan desde las 00:00 de hoy, de los últimos 7 días o de los últimos 30 días (hora de Colombia, la misma con la que la app guarda cada venta). Las ventas anuladas no cuentan.

## Por qué no puede dañar tu base

El agente **solo lee**. Hay tres seguros, uno encima del otro:

1. **Docker** monta la carpeta con `:ro` (read-only). El contenedor no puede escribir ahí aunque quisiera.
2. **SQLite** abre el archivo con `mode=ro` y `PRAGMA query_only`: rechaza cualquier `INSERT`, `UPDATE`, `DELETE` o `CREATE`. Si el archivo no existe, falla en vez de crear uno vacío.
3. **Las herramientas**: con la base real no existe `crear_pedido`, ni en el código ni en la lista que ve el modelo. Si alguien pide comprar algo, el agente explica que la venta se registra en la app de la ferretería.

Además, al arrancar el agente revisa que la base tenga las tablas `categorias` y `productos`. Si apuntas a otra carpeta, no arranca y te dice por qué.

Puedes seguir usando la app de escritorio mientras el agente está prendido: si la app está guardando una venta justo cuando el agente lee, el agente espera hasta 5 segundos a que termine.

## Tus datos

- **Los nombres de tus clientes nunca salen de la base.** Las herramientas de ventas devuelven totales y productos, no la columna `cliente`. Así no llegan al modelo, ni a los logs, ni a la API de Claude si la usas.
- **Con el proveedor simulado (el de siempre) nada sale de tu equipo** y no cuesta nada. Con `make claude`, las preguntas y lo que devuelven las herramientas (precios, stock, totales) viajan a la API de Anthropic y cada respuesta se cobra: el tope diario (`TOPE_DIARIO_USD`) sigue activo.
- **Las ventas y el valor del inventario son datos del dueño.** Por eso esas tres herramientas solo existen con la base real, que vive en tu equipo y escucha solo en 127.0.0.1. El agente de ejemplo, el que atiende clientes en el demo o en la nube, no las tiene: si le preguntan "¿cuánto vendieron hoy?", responde que esa información es interna. Si algún día sacas el agente con la base real de tu equipo, prende `AGENTE_LLAVE` primero.

## Si algo falla

| Mensaje | Qué hacer |
|---|---|
| `No encuentro ferreteria.db en ...` | La carpeta no es la de la app. Busca el archivo con `find ~ -name ferreteria.db`. |
| `No encuentro la base de la ferretería en /ferreteria/ferreteria.db` (en `docker compose logs agente`) | El contenedor no puede leer la carpeta. Usa la carpeta del proyecto de la app, no tu carpeta personal entera, y revisa que tenga permiso de lectura para todos (`ls -ld`). |
| `la base todavía no tiene ventas` | La versión de consola (`main.py`) no crea las tablas de ventas. Registra una venta en la app de escritorio y vuelve a preguntar. |

## Cómo está hecho

- `agente/app/datos.py`: `conectar(ruta, solo_lectura=True)` y `verificar_base`.
- `agente/app/herramientas.py`: las tres herramientas del dueño y el catálogo que cambia según la base.
- `agente/app/agente.py`: el prompt del sistema le dice al modelo que habla con el dueño y que es solo consulta.
- `compose.yaml` y `Makefile`: `FERRETERIA_CARPETA`, el montaje `:ro` y `make ferreteria` / `make ejemplo`.
- `agente/tests/test_ferreteria_real.py`: las pruebas crean una base con las mismas sentencias `CREATE TABLE` de `ferreteria_gui.py` y comprueban, entre otras cosas, que una conversación completa no cambia ni un byte del archivo.
- `evals/preguntas_doradas.toml`: los casos `dueno-*` (con `dueno = true`) prueban las preguntas del dueño contra cualquier modelo.

La decisión y sus alternativas están en el [ADR 0006](adr/0006-inventario-real-solo-lectura.md).
