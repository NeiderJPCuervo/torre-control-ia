# ADR 0004: Claude como proveedor de modelo en la nube

- **Estado:** aceptada
- **Fecha:** 2026-12-11

## Contexto

- La plataforma ya funciona con un modelo de plantillas ([ADR 0002](0002-llm-simulado-por-defecto.md)) y con uno local en CPU ([ADR 0003](0003-ollama-modelo-local.md)). Faltaba el caso más común en producción: un modelo de pago, servido por API, donde cada token se factura.
- Con Ollama el dashboard de costos marca 0 USD. Para practicar FinOps de verdad hace falta una factura real, con sus reglas: caché del prompt, razonamiento que se cobra aunque no se vea y reintentos en otro modelo.
- El CI no puede gastar dinero ni tener una llave de API.

## Decisión

- **SDK oficial `anthropic`** (cliente asíncrono, endpoint beta de Messages) en `agente/app/proveedores/claude.py`, con la misma interfaz que los otros proveedores. Los dashboards y las alertas no cambian.
- **Modelo por defecto: `claude-opus-5-5`**, configurable con `CLAUDE_MODELO`. `claude-sonnet-5-5` y `claude-haiku-5-5` gastan menos; la decisión de cambiar se toma midiendo calidad y costo, no a ojo.
- **Credenciales fuera del código.** El SDK lee `ANTHROPIC_API_KEY` del entorno. En Docker llega desde `.env`, que está en `.gitignore`; en el equipo sirve también `ant auth login`. Si falta, el agente responde 503 con un mensaje que dice qué hacer.
- **Esfuerzo `low`** (`CLAUDE_ESFUERZO`). Opus 5.5 siempre razona; `effort` regula cuánto. Para preguntas de tienda basta poco, y cada token de razonamiento suma latencia y costo.
- **Caché del prompt con dos puntos.** Uno explícito al final del prompt del sistema (cubre herramientas y sistema, ~1.000 tokens que se repiten en cada llamada) y uno automático al final de la conversación (cada paso del bucle lee lo que envió el anterior).
- **Costo con cuatro tarifas.** `costos.toml` tiene precio de entrada, salida, lectura de caché y escritura en caché. El proveedor devuelve los tokens separados (`RespuestaLLM.consumos`) y el agente cobra cada tipo a su precio.
- **Reintento ante rechazos** con `fallbacks="default"`: si un filtro de seguridad declina, la API reintenta en el modelo que recomienda Anthropic. Se cobra cada intento a su precio y el span guarda `claude.fallback_modelo`.
- **Los bloques de razonamiento vuelven sin cambios** en el siguiente paso del bucle (`Mensaje.crudo`). La API puede rechazar un historial editado.
- **Import tardío:** el SDK solo se carga con `PROVEEDOR=claude`. Ocupa ~45 MB de RAM que el simulado no necesita.
- **El CI no llama a la API.** `agente/tests/test_claude.py` usa un cliente falso que devuelve objetos del propio SDK (`BetaMessage`).

## Consecuencias

- El dashboard de costos muestra lo que factura Anthropic, con la caché incluida. Se puede medir cuánto ahorra la caché y cuánto cuesta el razonamiento (`claude.razonamiento_tokens` en cada span).
- Cada respuesta cuesta dinero. `make trafico` o `make pico` con Claude gastan de verdad: antes de una prueba de carga hay que calcular el costo. El tope de gasto diario (`TOPE_DIARIO_USD`, `agente/app/guardian.py`) pasa al simulado si se supera, y el modo guardián ([ADR 0005](0005-modo-guardian.md)) baja antes a Haiku.
- El SDK emite sus propios spans dentro del span `chat`, con el proveedor de OpenTelemetry del agente. Las métricas de tokens y costo salen solo del agente, así que no se cuentan dos veces.
- El costo con fallback es una cota superior: un rechazo antes de generar nada puede no facturarse, según su categoría, pero aquí se cobra.
- La latencia depende de la red y de la carga de Anthropic. Los errores pasajeros (429, 5xx, cortes) los reintenta el SDK dos veces antes de que el agente responda 503.
- Queda pendiente medir con tráfico real: tokens, costo por respuesta, aciertos de la caché, latencia y calidad (`docs/aprendizaje.md`, sección 14).
