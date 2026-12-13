# ADR 0006: el agente con el inventario real, en solo lectura

- **Estado:** aceptada
- **Fecha:** 2026-12-13

## Contexto

- El agente atiende con una base de ejemplo que copia el esquema de `productos` y `categorias` de Sistema-de-Inventario-Ferre, la app de escritorio (Tkinter + SQLite) con la que se maneja una ferretería real. Faltaba lo más útil: que respondiera con los datos de verdad.
- La base real es la del negocio. Un agente que la modifique por error (o porque alguien lo engañó con prompt injection) puede descuadrar el inventario o inventar ventas. Ese riesgo es mayor que cualquier beneficio de escribir desde el chat.
- La app de escritorio sigue en uso mientras el agente corre, y guarda en modo rollback journal (sin WAL).
- Las ventas y el valor del inventario son datos internos. El agente de ejemplo atiende clientes (demo, nube); el de la base real lo usa el dueño en su equipo.
- La tabla `ventas` guarda el nombre del cliente.

## Decisión

- **El código vive en este repo.** La app de inventario no cambia: el agente lee su archivo `ferreteria.db` tal como lo deja la app. Así las dos evolucionan por separado y el repo de la app no depende de la Torre.
- **Solo lectura con tres seguros:** montaje `:ro` en Docker, `mode=ro` + `PRAGMA query_only` en SQLite, y sin `crear_pedido` en el catálogo cuando `DB_SOLO_LECTURA=true`. Cada uno basta solo; juntos cubren un error en cualquiera de los otros (OWASP LLM06, agencia excesiva).
- **No se crea ni se siembra nada.** Con la base real, `verificar_base` revisa que existan `categorias` y `productos` y el agente no arranca si faltan. Con `mode=ro`, un archivo que no existe da error en vez de crearse vacío.
- **Una sola variable para el usuario:** `FERRETERIA_CARPETA` en `.env` (la escribe `make ferreteria`). `compose.yaml` deriva de ella `DB_RUTA` y `DB_SOLO_LECTURA` con `${VAR:+...}` y monta la carpeta, no el archivo: así SQLite ve el journal de la app si existe.
- **Tres herramientas del dueño** (`resumen_ventas`, `productos_mas_vendidos`, `valor_inventario`) que solo existen con la base real. Devuelven totales ya calculados (en pesos enteros) para que el modelo no tenga que sumar: el evaluador exige que cada cifra de la respuesta venga de una herramienta.
- **Sin nombres de clientes.** Ninguna herramienta lee la columna `cliente`, así ese dato no llega al modelo, a los logs ni a una API externa (OWASP LLM02).
- **Periodos fijos** (`hoy`, `semana` = 7 días, `mes` = 30 días) en hora de Colombia, la misma con la que la app guarda `ventas.fecha`. Un `enum` en el esquema es más fácil de usar bien para un modelo pequeño que fechas libres.

## Alternativas descartadas

- **Copiar la base al agente** (un respaldo diario, por ejemplo). Evita compartir el archivo, pero las respuestas quedan viejas: "¿cuánto vendí hoy?" necesita el dato de ahora.
- **Una API en la app de inventario.** Sería lo correcto si la app fuera un servicio, pero es una app de escritorio. Agregarle un servidor HTTP es más código para mantener que leer un archivo SQLite.
- **Dejar que el agente registre ventas.** Útil, pero una venta mal registrada descuadra el inventario real. Si se hace algún día, debe pedir confirmación humana antes de escribir.

## Consecuencias

- El dueño puede preguntar por su inventario y sus ventas en lenguaje natural, con la misma observabilidad del resto de la Torre.
- La base real solo está en el equipo del dueño: no sale en el demo ni en Kubernetes. Para la nube haría falta otra decisión (por ejemplo, una réplica de solo lectura).
- Si el esquema de la app cambia (otra columna, otra tabla), las pruebas (`test_ferreteria_real.py`, que copia sus `CREATE TABLE`) y este ADR se tienen que actualizar a mano.
- Las preguntas doradas `dueno-*` miden las preguntas del dueño con cualquier proveedor, igual que las demás.
