# ADR 0003: Ollama como proveedor de modelo local

- **Estado:** aceptada
- **Fecha:** 2026-12-10

## Contexto

- La plataforma (dashboards, alertas, evaluador y pruebas de carga) solo se había probado con el proveedor simulado ([ADR 0002](0002-llm-simulado-por-defecto.md)). Faltaba ver cómo se comporta con un modelo real: latencia de verdad, tokens de verdad y errores de verdad.
- El equipo tiene 5,6 GB de RAM y no tiene GPU. Lo que cabe es un modelo pequeño cuantizado, corriendo en CPU.
- El CI no debe descargar varios GB ni depender de un modelo que responde lento.

## Decisión

- **Ollama** sirve el modelo, en su imagen oficial (`ollama/ollama:0.40.21`). Expone una API HTTP con llamadas a herramientas (`/api/chat`, campo `tools`) y gestiona la descarga, la cuantización y la carga del modelo.
- **Modelo por defecto: `qwen2.5:1.5b`** (cuantizado a 4 bits, ~1 GB). Es de los modelos más pequeños que llaman herramientas de forma aceptable. Con `OLLAMA_MODELO=qwen2.5:0.5b` se usa uno más liviano.
- El proveedor (`agente/app/proveedores/ollama.py`) usa solo la biblioteca estándar y cumple la misma interfaz que el simulado. Los dashboards y las alertas no cambian.
- **Es opcional:** perfil `ollama` en `compose.yaml`, que se activa con `make ollama`. El simulado sigue por defecto, y `make ollama-apagar` vuelve a él antes de detener Ollama.
- **El CI no corre Ollama.** Las pruebas usan una API falsa (`agente/tests/test_ollama.py`) que verifica la conversión de mensajes, las herramientas, los errores y el bucle completo.
- **Prompt propio** (`SISTEMA_OLLAMA`, expuesto como `Proveedor.sistema`). Medido: con el prompt del agente, el modelo llamó herramientas en 0 de 6 preguntas e inventó precios; con su propio prompt, en 5 de 6. El simulado sigue con el prompt del agente, del que dependen las pruebas de fuga del evaluador.
- `OLLAMA_NUM_PARALLEL=1`. En CPU, atender dos solicitudes a la vez reparte los núcleos y las dos tardan el doble. Es mejor una cola, que además se ve en la latencia.

## Consecuencias

- Se puede comparar el mismo agente con un modelo de plantillas y uno real. El evaluador de calidad y el SLO de latencia muestran la diferencia con números.
- En CPU el SLO de latencia (p95 < 3 s) no se cumple: con 2 usuarios, el p95 fue de 25 s (12,4 s por llamada al modelo, más la cola). Eso es parte de la lección: un modelo local necesita GPU o un modelo aún más pequeño para ese objetivo.
- La calidad baja: 27 % de respuestas aprobadas, casi todo por no citar la fuente. Los precios que da con herramientas son correctos. Medición completa en `docs/aprendizaje.md`, sección 13.
- El costo por token es 0 (`costos.toml`), pero el costo de hardware es real: RAM, CPU y energía. El dashboard de costos ya no cuenta toda la historia.
- La primera vez se descargan unos 4,5 GB: ~3,5 GB de imagen y ~1 GB de modelo.
