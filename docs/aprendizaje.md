# Guía de aprendizaje: qué hace cada pieza y cómo defenderla

Esta guía es para ti, John. La idea es que puedas explicar cada decisión en una entrevista o en la sustentación de la materia sin leer el código. Al final de cada sección hay una **pregunta de entrevista** con una respuesta corta.

## 1. El agente (`agente/app/`)

| Archivo | Qué hace |
|---|---|
| `main.py` | API con FastAPI: `/chat`, `/salud`, `/metrics` y documentación en `/docs`. |
| `agente.py` | El bucle: pregunta al modelo; si pide herramientas, las ejecuta y vuelve a preguntar; para cuando el modelo responde o se acaban los pasos. |
| `proveedores/` | Interfaz común (`base.py`) y el modelo simulado. Cambiar de modelo = cambiar `PROVEEDOR`. |
| `herramientas.py` | Las 5 herramientas con su esquema JSON. `crear_pedido` es una transacción (`BEGIN IMMEDIATE`): o se hace todo o nada. |
| `seguridad.py` | Reglas contra prompt injection antes de llamar al modelo. |
| `fallas.py` | Inyección de fallas para practicar caos. |
| `costos.py` + `costos.toml` | Convierte tokens en dólares. |
| `telemetria.py` | Configura OpenTelemetry y define las métricas. |

**Pregunta:** *¿Qué es un agente y en qué se diferencia de un chatbot?*
Un chatbot responde con lo que sabe. Un agente puede **actuar**: el modelo decide llamar herramientas (consultar la base, crear un pedido), mira el resultado y decide el siguiente paso. Eso lo hace más útil y también más riesgoso, por eso hay que observarlo.

## 2. Los tres pilares de la observabilidad

- **Métricas** (Prometheus): números en el tiempo. Baratas, para dashboards y alertas. *"¿Cuántos errores por minuto?"*
- **Trazas** (Tempo): el recorrido de **una** solicitud por todos sus pasos. *"¿Por qué esta respuesta tardó 6 s?"*
- **Logs** (Loki): eventos con detalle. *"¿Qué pasó exactamente?"*

Lo potente es **conectarlos**: cada log lleva `trace_id`, y en Grafana saltas del log a su traza.

**Pregunta:** *¿Por qué OpenTelemetry y no la librería de cada proveedor?*
Porque es el estándar abierto: instrumentas una vez y mandas los datos a Grafana, Datadog, Langfuse o lo que use la empresa. Cambiar de backend no toca el código.

## 3. Convenciones GenAI (`gen_ai.*`)

OpenTelemetry definió nombres estándar para IA: `gen_ai.usage.input_tokens`, `gen_ai.operation.name` (`chat`, `execute_tool`, `invoke_agent`), `gen_ai.tool.name`... Los usamos para que cualquier herramienta entienda los datos sin traducción. El SDK oficial de Claude ya emite spans con estos mismos nombres, así que en la fase 2 encajan solos.

## 4. Push y pull de métricas

- **Push (OTLP):** el agente envía las métricas cada 10 s al collector. Es lo que usa la fase 1.
- **Pull (`/metrics`):** Prometheus visita la app y lee las métricas. Es lo clásico en Kubernetes (fase 3).

El agente soporta las dos. **Pregunta:** *¿cuándo usarías cada una?* Pull cuando Prometheus puede ver los pods (Kubernetes); push cuando la app vive detrás de un firewall o es un job corto que termina antes de que lo visiten.

## 5. SLI, SLO y error budget

- **SLI** (indicador): lo que mides. Ejemplo: porcentaje de solicitudes sin error.
- **SLO** (objetivo): la meta. Ejemplo: 99 % en 30 días.
- **Error budget** (presupuesto de error): el 1 % que **sí** puede fallar. Si se gasta rápido, se frena el despliegue de cosas nuevas y se arregla la estabilidad.

**Pregunta:** *¿Por qué no un SLO de 100 %?* Porque es imposible y carísimo, y deja sin margen para cambiar nada. El SLO se fija con lo que el usuario realmente nota.

## 6. FinOps de IA

El costo de un LLM depende de los tokens. Un detalle clave que muestra el dashboard de costos: **en cada paso del bucle se reenvía toda la conversación**, así que los tokens de entrada crecen con los pasos. Una pregunta con dos herramientas cuesta unas 3 veces más que un saludo. Palancas para bajar el costo:

1. Bloquear lo inútil antes del modelo (las reglas de injection ya lo hacen).
2. Prompt caching: el prompt de sistema y las herramientas se repiten en cada llamada.
3. Un modelo más barato para tareas simples, medido con evaluaciones y no a ojo.

## 7. Contenedores

- El `Dockerfile` copia primero `requirements.txt` y luego el código: si solo cambia el código, Docker reutiliza la capa de dependencias y construye en segundos.
- Corre con un usuario sin privilegios (`uid 10001`).
- `HEALTHCHECK` + `depends_on: condition: service_healthy`: el agente no arranca hasta que la observabilidad está lista.
- Los puertos solo escuchan en `127.0.0.1`.
- Versiones fijas (`grafana/otel-lgtm:0.42.0`, `requirements.txt` con `==`): la misma imagen hoy y en 6 meses.

## 8. CI (`.github/workflows/ci.yml`)

1. **Calidad:** ruff (lint y formato), comprobación de que los dashboards JSON coinciden con `generar.py`, y las 40 pruebas.
2. **Humo:** levanta todo con Docker Compose y corre `scripts/prueba_humo.sh`, que verifica que la telemetría **de verdad** llega a Prometheus, Tempo y Grafana.

**Pregunta:** *¿Qué prueba la prueba de humo que no prueban las unitarias?* Que las piezas funcionan juntas: red entre contenedores, puertos, versiones, exportadores y provisioning de Grafana.

## 9. Pruebas que encontraron bugs reales

- Con `filterwarnings = error`, pytest detectó que `asegurar_base` dejaba conexiones SQLite abiertas. Se arregló con `contextlib.closing`.
- La prueba de humo detectó que `/metrics` respondía con una redirección 307. Se cambió por una ruta directa.

Cuéntalos en la entrevista: muestran que verificas lo que construyes, también lo que escribe la IA.

## Dependencias

Las versiones exactas están en `agente/requirements.txt`, resueltas con Python 3.12 dentro de Docker. Para actualizarlas:

```bash
docker run --rm -v "$PWD/agente/requirements.in:/w/requirements.in:ro" python:3.12-slim \
  sh -c "pip install -q -r /w/requirements.in && pip freeze"
```

Copia la salida a `requirements.txt`, corre `make pruebas` y `make humo`, y revisa el changelog de las librerías que cambiaron de versión mayor. (En OpenTelemetry 1.46 ya cambió de lugar el `LoggingHandler`; ver `telemetria.py`.)
