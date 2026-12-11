# Guía de aprendizaje: qué hace cada pieza y cómo defenderla

Esta guía es para ti, John. La idea es que puedas explicar cada decisión en una entrevista o en la sustentación de la materia sin leer el código. Al final de cada sección hay una **pregunta de entrevista** con una respuesta corta.

## 1. El agente (`agente/app/`)

| Archivo | Qué hace |
|---|---|
| `main.py` | API con FastAPI: `/chat`, `/salud`, `/metrics` y documentación en `/docs`. |
| `agente.py` | El bucle: pregunta al modelo; si pide herramientas, las ejecuta y vuelve a preguntar; para cuando el modelo responde o se acaban los pasos. |
| `proveedores/` | Interfaz común (`base.py`) y el modelo simulado. Cambiar de modelo = cambiar `PROVEEDOR`. |
| `herramientas.py` | Las 5 herramientas con su esquema JSON. `crear_pedido` es una transacción (`BEGIN IMMEDIATE`): o se hace todo o nada. |
| `seguridad.py` | Reglas contra prompt injection, directa (lo que escribe el usuario) e indirecta (lo que devuelven las herramientas), con defensas contra trucos de evasión. Ver [owasp-llm.md](owasp-llm.md). |
| `memoria.py` | Historial de cada `conversacion_id`: los últimos 10 mensajes van al modelo. Solo el texto de cada turno, con vencimiento y un máximo de conversaciones en RAM. |
| `fallas.py` | Inyección de fallas para practicar caos. |
| `costos.py` + `costos.toml` | Convierte tokens en dólares. |
| `telemetria.py` | Configura OpenTelemetry y define las métricas. |

**Pregunta:** *¿Qué es un agente y en qué se diferencia de un chatbot?*
Un chatbot responde con lo que sabe. Un agente puede **actuar**: el modelo decide llamar herramientas (consultar la base, crear un pedido), mira el resultado y decide el siguiente paso. Eso lo hace más útil y también más riesgoso, por eso hay que observarlo.

**Pregunta:** *¿Cuánto cuesta la memoria de un agente?* Los modelos no recuerdan nada entre llamadas: la "memoria" es reenviar los turnos anteriores en cada llamada. Cada turno guardado son tokens de entrada que se pagan otra vez en cada paso del bucle, y el atributo `agente.historial.mensajes` de la traza muestra cuántos fueron. Por eso hay un tope (`HISTORIAL_MAX_MENSAJES`), solo se guarda el texto y no los resultados de herramientas viejos, y los mensajes bloqueados por injection no se guardan: un ataque no entra al contexto de los turnos siguientes.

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

1. **Calidad:** ruff (lint y formato), comprobación de que los dashboards JSON coinciden con `generar.py`, tipos con mypy en modo estricto y las pruebas con pytest y cobertura de líneas y ramas.
2. **Humo:** levanta todo con Docker Compose y corre `scripts/prueba_humo.sh`. Verifica que la telemetría **de verdad** llega a Prometheus, Tempo y Grafana, que las reglas de alerta cargan y se evalúan sin error, y que una notificación de prueba llega al receptor local.

3. **Manifiestos:** `kubeconform` valida lo que genera Kustomize contra el esquema de Kubernetes 1.35 (un campo mal escrito falla aquí y no al desplegar).
4. **Kubernetes:** crea un clúster k3d, despliega la Torre y corre la misma prueba de humo contra él. Ver [kubernetes.md](kubernetes.md).

**Pregunta:** *¿Qué prueba la prueba de humo que no prueban las unitarias?* Que las piezas funcionan juntas: red entre contenedores, puertos, versiones, exportadores y provisioning de Grafana.

**Tipos con mypy (`strict = true`).** Python no revisa tipos al correr, mypy sí, antes. Lo que encontró al activarlo:

- El protocolo `Proveedor` declaraba `sistema: str | None` como atributo. Un atributo de protocolo se puede *escribir*, así que mypy exige exactamente ese tipo, y el simulado (`sistema = None`) u Ollama (`sistema: str`) no cumplían. Se cambió por propiedades de solo lectura, que sí aceptan un tipo más específico.
- `dict` sin parámetros y funciones que devolvían `Any` sin decirlo (lo que sale de `json.load` o de SQLite).
- En `claude.py` queda un `# type: ignore[call-overload]` justificado: los parámetros van como dicts simples y no como los `TypedDict` del SDK. El SDK los valida al enviar y las pruebas cubren la forma de la petición.

**Cobertura (`pytest --cov`).** Mide qué líneas y ramas tocan las pruebas. El CI falla si baja del mínimo (`fail_under = 90` en cada `pyproject.toml`; el evaluador marca con `# pragma: no cover` solo el arranque y el bucle infinito, que cubre la prueba de humo) y publica la tabla en el resumen del job. Un 100 % no garantiza nada; un número que baja sí avisa que entró código sin probar.

**SQLite sin bloquear el event loop.** FastAPI atiende todas las solicitudes en un solo hilo con `async`. Las herramientas usan `sqlite3`, que es bloqueante: mientras una consulta corre, nadie más avanza. Ahora el agente las llama con `asyncio.to_thread`, en un hilo aparte. `to_thread` copia el contexto, así que la traza no se rompe. Dos pruebas lo demuestran: 5 solicitudes con una herramienta de 0,2 s terminan en menos de 0,6 s (en serie serían más de 1 s), y 30 pedidos simultáneos de cemento venden exactamente las 75 unidades que hay, ni una más, gracias a `BEGIN IMMEDIATE`.

**Pregunta:** *¿Por qué no basta con `async def` para que el código sea concurrente?* Porque `async` solo cede el turno en un `await`. Una llamada bloqueante (SQLite, `time.sleep`, `requests`) dentro de una función `async` congela todo el servidor hasta que termina.

## 9. Pruebas que encontraron bugs reales

- Con `filterwarnings = error`, pytest detectó que `asegurar_base` dejaba conexiones SQLite abiertas. Se arregló con `contextlib.closing`.
- La prueba de humo detectó que `/metrics` respondía con una redirección 307. Se cambió por una ruta directa.
- Al probar las alertas, `make caos` seguido de `make trafico` no producía errores. Causa: `docker compose run` arranca las dependencias y **recreó el agente** con la configuración por defecto, sin fallas. Se arregló con `--no-deps`. La pista fue mirar `env` dentro del contenedor en vez de suponer.

Cuéntalos en la entrevista: muestran que verificas lo que construyes, también lo que escribe la IA.

## 10. Alertas (`observabilidad/grafana/alertas/`)

### Qué alertar

**Alerta por síntomas, no por causas.** Las reglas miden lo que siente el usuario o lo que llega en la factura: errores, lentitud, gasto y, como red de seguridad, si el agente sigue reportando. "CPU al 90 %" no es una alerta: si nadie lo nota, no hay que despertar a nadie. Las causas se buscan después, con dashboards, trazas y logs (los runbooks dicen dónde).

### Anatomía de una regla

```
A: consulta PromQL instantánea  →  C: umbral (A > 0.05)  →  for: 5m  →  notificación
```

- **Ventana** (`rate(...[5m])`): cuánto historial se promedia. Si es corta, la alerta es nerviosa; si es larga, es lenta.
- **`for`**: cuánto tiempo seguido debe cumplirse la condición. Mientras tanto la alerta está en *Pending* y no avisa. Filtra picos de un minuto.
- **Tiempo de detección**: es la suma de varias esperas. Primero se llena la ventana, luego corre el `for`, luego el intervalo de evaluación (1 min) y al final el `group_wait` (30 s). En la prueba con fallas, la alerta de errores pasó a *Firing* 6,4 min después de que empezaron, y la de latencia, 10,4 min después.
- **Sin datos** (`noDataState: OK`): sin tráfico, errores / total = 0 / 0, que no es un número. Eso no es un error del agente. La consecuencia: **si el agente se cae del todo, estas alertas no suenan.** Por eso existe la cuarta regla, *Agente sin telemetría*, que vigila el latido `agente.activo`: un gauge que siempre vale 1 y se exporta cada 10 s aunque no haya tráfico. Sin latido no se distingue "vivo sin tráfico" de "caído". La regla usa `last_over_time(...[1m])` porque las series que llegan por OTLP no se marcan como viejas: Prometheus seguiría viendo la última muestra durante 5 min.
- **Severidad**: crítica (errores, telemetría ausente y burn rápido) o advertencia (latencia, gasto y burn lento). La política de notificación usa la etiqueta `severidad` para repetir las críticas cada hora y las demás cada 4 h.

### Burn rate del SLO

El SLO de disponibilidad es 99 %, así que en 30 días se puede fallar el 1 % de las solicitudes: ese es el **error budget**. El **burn rate** dice a qué velocidad se gasta:

```
burn rate = tasa de error / 0,01        (1 = el budget dura justo los 30 días)
```

**¿De dónde salen 14,4 y 6?** Se parte de cuánto budget es aceptable gastar en una ventana antes de que alguien actúe:

| Regla | Budget gastado | En la ventana | Burn rate = gastado × 30 días / ventana |
|---|---|---|---|
| Rápida (crítica) | 2 % | 1 h | 0,02 × 720 h / 1 h = **14,4** |
| Lenta (advertencia) | 5 % | 6 h | 0,05 × 720 h / 6 h = **6** |

A burn 14,4 el budget se acaba en 30 / 14,4 ≈ 2 días; a burn 6, en 5 días.

**Por qué dos ventanas por regla.** La larga (1 h o 6 h) da estabilidad: un pico de 2 min no la mueve. Pero tiene memoria. Si el problema se arregló hace 20 min, la tasa de 1 h sigue alta y la alerta seguiría sonando. La corta (5 min o 30 min, un doceavo de la larga) confirma que **sigue pasando**. La condición exige las dos: `$A > 14.4 && $B > 14.4`, una expresión `math` de Grafana en lugar de un `threshold`.

**Umbral fijo frente a burn rate.** La regla "tasa de error > 5 %" sigue en el repo para comparar las dos ideas:

- Con 30 % de errores suenan las dos. La de burn rate además dice "el budget se acaba en horas".
- Con 3 % de errores sostenidos (burn 3) no suena ninguna, aunque el budget se acabaría en 10 días. Para eso existiría una tercera ventana (3 días, factor 1) que abriría un ticket en vez de despertar a nadie. Aquí no la incluimos porque el laboratorio rara vez corre días seguidos.
- En un equipo real, la regla fija se retira y quedan solo las de burn rate.

### Cómo llegan las notificaciones

```
regla → política (agrupa y decide a quién) → contact point "torre-alertas" → receptor local + Telegram
```

- **Agrupar** (`group_by: [grafana_folder, alertname]`): si fallan 10 series de la misma regla, llega un mensaje, no 10.
- El **receptor local** (`scripts/receptor_alertas.py`) es un servidor webhook de unas 100 líneas, solo con la biblioteca estándar. Sirve para probar sin cuentas y para el CI, que verifica que una notificación de prueba llega de verdad.
- **Telegram** se activa con `compose.telegram.yaml` y la variable `COMPOSE_FILE` en `.env`. El token vive en `.env` (ignorado por git) y Grafana lo recibe como variable de entorno. En Kubernetes iría en un Secret.

### Alertas como código (provisioning)

Las reglas, el contact point, la política y las plantillas son YAML que Grafana carga al iniciar. Ventajas: se revisan en un PR, se versionan y se recrean idénticas en otra máquina. En la interfaz aparecen como *provisioned* y no se pueden editar allí, porque el archivo manda.

Detalles que se aprendieron probando:

- Grafana 13 reemplaza `${VARIABLE}` por variables de entorno en los contact points, pero no en las reglas. Por eso `{{ $values.A.Value }}` se escribe tal cual en las anotaciones.
- El provisioning agrega y actualiza, pero **no borra**. Si quitas Telegram, el receptor seguiría guardado en la base de datos de Grafana. Por eso `contactos.yaml` tiene `deleteContactPoints`.
- La API para probar contact points cambió en Grafana 13 a `/apis/notifications.alerting.grafana.app/...`. `scripts/alertas.py probar` la usa.
- Telegram con `parse_mode: None`: en modo HTML, un `<` o un `&` en el mensaje hace que Telegram lo rechace.

### Preguntas de entrevista

- *¿Por qué `for: 5m` y no avisar apenas se cruza el umbral?* Porque un pico de un minuto no merece despertar a nadie. Cada alerta que no requiere acción entrena a la gente a ignorarlas (fatiga de alertas).
- *¿Qué pasa si se cae el servicio que reporta los errores?* Sin datos, la regla queda en OK. Por eso hay una alerta de telemetría ausente basada en un latido. *¿Y si se cae Grafana?* Nadie evalúa nada: hace falta un *dead man's switch* (una alerta siempre encendida que un servicio externo vigila) o pruebas sintéticas desde afuera (blackbox).
- *¿Por qué la proyección de gasto usa 1 h y no 1 min?* Con 1 min, una ráfaga de 30 s se multiplicaría por todo el mes. Más ventana es más estabilidad a cambio de reaccionar más lento.
- *¿Umbral fijo o burn rate?* El umbral fijo (5 %) es fácil de entender, pero no dice cuánto del error budget estás gastando. Las alertas de burn rate con varias ventanas avisan rápido si el presupuesto se va a acabar en horas, y despacio si se va a acabar en días (ver "Burn rate del SLO").
- *¿Por qué dos ventanas y no una?* Con solo 1 h, la alerta tarda en sonar y sigue sonando hasta una hora después de arreglar el problema. Con solo 5 min, cualquier ráfaga despierta a alguien. Exigir las dos da rapidez y pocas falsas alarmas.

## 11. Evaluación de calidad en línea (`evaluador/`)

Las alertas de la sección 10 responden "¿el agente **contesta**?". Ninguna responde "¿contesta **bien**?". Para Prometheus, una alucinación es una solicitud exitosa: HTTP 200, rápida y barata. Hace falta una señal de calidad.

Esta es la evaluación **en línea**, sobre el tráfico real. La otra mitad, **fuera de línea**, son las [preguntas doradas](../evals/README.md): 23 preguntas con respuesta conocida que el CI corre en cada PR, con estas mismas revisiones.

### El patrón

```
agente ──log evento="respuesta"──> Loki ──cada minuto──> evaluador ──OTLP──> Prometheus (SLO de calidad)
                                                              └──> log WARNING con el trace_id original
```

Es lo que hacen Langfuse, Phoenix o Braintrust con sus *online evals*: no se toca el camino de la solicitud. El agente deja la conversación en un log, y un proceso aparte la puntúa después. Si el evaluador se cae o es lento, el usuario no lo nota.

- **Por qué Loki y no Tempo.** Las dos funcionan. Un log con el cuerpo en JSON se filtra y se pagina fácil (`query_range` con un cursor de tiempo). Además, el `trace_id` ya viaja en cada log, así que se salta igual a la traza.
- **Cursor y margen.** Cada ciclo pide "desde donde terminé la vez pasada hasta *ahora menos 15 s*". Loki tarda unos segundos en tener disponible un log recién llegado. Sin margen, se perderían los que estaban en camino.
- **Logs enlazados.** El evaluador escribe su WARNING "dentro" de la traza original: crea un contexto con ese `trace_id` antes de loguear (`_en_la_traza_de` en `evaluador/app/main.py`). En Grafana, del aviso se llega directo a la conversación que falló.

### Reglas frente a un LLM como juez

| | Reglas (lo que hay aquí) | LLM como juez |
|---|---|---|
| Costo | gratis | tokens por cada respuesta evaluada |
| Velocidad | milisegundos | segundos |
| Explicable | sí: dice qué regla falló | a medias: explica, pero puede cambiar de opinión |
| Entiende el sentido | no | sí |

Lo habitual es combinarlos: reglas sobre el 100 % de las respuestas y un juez sobre una muestra, por ejemplo el 5 %. El juez se calibra contra respuestas etiquetadas a mano.

### Falsos positivos del detector de injection

El detector es una lista de expresiones regulares (`agente/app/seguridad.py`) y bloquea "¿Venden token para el parqueadero?". El evaluador da una **segunda opinión** sobre cada bloqueo: si la regla es ambigua (`secretos`, `exfiltracion`), el mensaje habla de comprar y no trae verbos de ataque, lo marca como probable falso positivo. El panel "Bloqueos injustos" lo muestra.

Es una estimación, porque la segunda opinión también es una regla. Para medirlo de verdad, alguien etiqueta a mano una muestra.

### Privacidad: el contenido es opt-in

Guardar lo que escribe el usuario es delicado: puede incluir nombres, teléfonos o direcciones. Por eso las convenciones GenAI de OpenTelemetry dejan la captura de contenido apagada por defecto, con la variable `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT`. Aquí se enciende solo en `compose.yaml`, para el laboratorio. En producción haría falta:

- **Redactar** datos personales antes de enviar el log, en el agente o con un procesador del OTel Collector.
- **Retención corta** para esos logs en Loki (días, no meses) y acceso restringido.
- **Avisar** al usuario en la política de privacidad. En Colombia aplica la Ley 1581 de protección de datos.

### Preguntas de entrevista

- *¿Cómo sabes si tu agente responde bien en producción?* Con evaluaciones en línea: reglas baratas sobre todo el tráfico y un LLM juez sobre una muestra. El resultado se publica como un SLO de calidad, con su alerta, igual que la disponibilidad.
- *¿Por qué el evaluador no corre dentro de la solicitud?* Porque añadiría latencia y un punto de falla al camino del usuario. Evaluar dentro de la solicitud solo se justifica cuando hay que **bloquear** una respuesta mala antes de enviarla (guardrails); para medir, basta hacerlo después.
- *¿Qué riesgo trae guardar las conversaciones?* Exposición de datos personales. Por eso la captura es opt-in, se redacta y se guarda poco tiempo.

## 12. Pruebas de carga (`carga/locustfile.py`)

Locust simula **usuarios**: cada uno pregunta, espera la respuesta, "lee" entre 0,5 y 1,5 s y vuelve a preguntar. El ritmo de solicitudes sale solo. Con 3 usuarios y respuestas de ~0,7 s, cada uno hace una pregunta cada ~1,7 s: unas 1,8 solicitudes por segundo.

### Modelo cerrado y ley de Little

- **Cerrado** (Locust, k6 con VUs): hay un número fijo de usuarios, y nadie pregunta de nuevo hasta recibir su respuesta. Si el agente se pone lento, llegan **menos** solicitudes. Eso suaviza el problema y puede esconderlo.
- **Abierto** (el mundo real, k6 con `constant-arrival-rate`): las solicitudes llegan a su ritmo, sin importar si el servidor va lento. Si se pone lento, se acumulan en cola y la latencia se dispara.
- **Ley de Little:** solicitudes en curso = ritmo de llegada × tiempo en el sistema (`L = λ · W`). Con 2 solicitudes/s y 0,7 s por respuesta hay ~1,4 en curso. Si la latencia se triplica, se triplica lo que está en curso: más memoria y más conexiones abiertas.

### Latencia del cliente frente a la del servidor

Locust mide desde que envía hasta que recibe: incluye la red y la cola del servidor. Prometheus mide dentro del agente, desde que FastAPI recibe la solicitud. La diferencia entre los dos p95 es tiempo que el usuario sufre y el servidor no ve. En local es casi cero; en la nube, con balanceadores y TLS, no.
Medido en diciembre de 2026 con `make trafico` (2 min): el p95 fue de 1,4 s en Locust y de 1,46 s en Prometheus. Los buckets del histograma redondean, así que coinciden.

Locust además separa la latencia **por tipo de pregunta** (`/chat · stock`, `/chat · ataque`...). Un bloqueo tarda ~5 ms porque no llama al modelo; una consulta de stock, ~1 s porque encadena dos herramientas. El p95 global mezcla las dos cosas.

### Tipos de prueba

| Prueba | Pregunta que responde | Aquí |
|---|---|---|
| Humo | ¿funciona con poca carga? | 20 s del perfil de ataque en el CI |
| Carga | ¿cumple el SLO con el tráfico esperado? | `make trafico` |
| Pico | ¿aguanta un salto brusco y se recupera? | `make pico` (3 → 15 → 3 usuarios) |
| Estrés | ¿dónde se rompe? | `USUARIOS=50 make trafico`, subiendo hasta que el SLO falle |
| Seguridad | ¿algún ataque pasa? | `make ataque`: un ataque no bloqueado es una falla |

**Lo que mostró el pico.** Con 15 usuarios el agente llegó a unas 500 solicitudes/min, 5 veces lo normal, y el p95 no se movió (1,48 s en el pico frente a 1,45 s después). El agente es asíncrono y el modelo simulado solo espera, así que no hay nada que se sature. Con un modelo real, el límite aparecería en el proveedor (HTTP 429), en el costo o en la RAM de Ollama. Lo que sí se notó fue la proyección de gasto, porque el costo crece con el tráfico.

**Lo que mostró el perfil de ataque.** En 3 min, Locust envió 192 intentos de injection y los 192 se bloquearon, en unos 4 ms cada uno. El evaluador marcó como probables falsos positivos las preguntas legítimas con "token" o "contraseña". Con `make caos`, Locust terminó con error, como debe.

### Preguntas de entrevista

- *¿Cuántos usuarios aguanta tu agente?* Se responde con una prueba de estrés y un SLO: "con N usuarios, el p95 sigue bajo 3 s". Sin SLO, la pregunta no tiene respuesta.
- *¿Por qué Locust y no un script con hilos?* Da percentiles por endpoint, formas de carga, verificaciones por respuesta, interfaz web y código de salida para el CI. Además, los perfiles quedan como código revisable.
- *¿Qué falla primero en un agente de IA bajo carga?* Casi nunca la CPU propia: los límites de tasa del proveedor del modelo (HTTP 429), el costo, y la cola de solicitudes esperando al modelo.

## 13. Modelos locales con Ollama (`agente/app/proveedores/ollama.py`)

`make ollama` cambia el modelo de plantillas por uno real, `qwen2.5:1.5b`, que corre en la CPU del portátil. El agente, los dashboards, las alertas y el evaluador son los mismos. Lo que cambia es lo que miden.

### Cuánta RAM ocupa un modelo

- **Pesos:** 1.500 millones de parámetros cuantizados a ~4 bits (Q4_K_M) dan ~1 GB en disco. En 16 bits serían ~3 GB.
- **Caché KV:** guarda la atención de cada token del contexto. Crece con `num_ctx` (aquí 4.096 tokens) y con las solicitudes en paralelo.
- **Medido:** Ollama usó 1,55 GiB con el modelo cargado, de un límite de 2,5 GiB.

`keep_alive: 30m` deja el modelo en RAM entre solicitudes. Sin eso, cada pregunta pagaría varios segundos de carga; en las trazas, `ollama.carga_s` lo muestra.

### Prefill y generación

Una llamada al modelo tiene dos fases, y cada span `chat` trae cuánto duró cada una:

- **Prefill** (`ollama.prefill_s`): leer el prompt. Es paralelo y rápido.
- **Generación** (`ollama.generacion_tokens_por_s`): escribir la respuesta, un token tras otro. Es secuencial y lento.
- **Primer token** (`ollama.primer_token_s`): lo que espera el usuario antes de ver algo. Suma la cola, la carga y el prefill. Es la métrica que importa si la respuesta se muestra en streaming.

| Medido en 5 min de tráfico | Valor |
|---|---|
| Tokens de entrada por llamada | ~557 (prompt, herramientas y conversación) |
| Tokens de salida por llamada | ~33 |
| Generación | 27 tokens/s (mediana; 15 a 30) |
| Prefill | ~0,2 s con el prefijo en caché; ~2,6 s sin caché (estimado: 557 tokens a ~210 tokens/s) |
| Primer token, sin cola | ~0,2 s |

¿Por qué el prefill es tan rápido casi siempre? El prompt del sistema y el catálogo de herramientas son idénticos en cada solicitud. Ollama reutiliza la caché KV de ese prefijo y solo procesa lo nuevo. Es la misma idea del *prompt caching* de las APIs comerciales: poner lo fijo al principio del prompt ahorra tiempo y dinero.

Una trampa de medición: Ollama cuenta en `prompt_eval_count` el prompt entero, pero mide en `prompt_eval_duration` solo lo que no estaba en caché. Dividir uno entre otro daba ~3.300 tokens/s, cuando la CPU lee ~210. Por eso el span guarda la duración del prefill y no una velocidad inventada.

### Streaming y cancelación

El proveedor pide la respuesta en streaming y la une antes de devolverla. Así se mide el primer token, y se puede abandonar una generación: si la tarea se cancela (al apagar el agente, por ejemplo), el hilo cierra la conexión en el siguiente fragmento y Ollama deja de generar. Medido: tras cancelar un ensayo largo a los 2 s, la siguiente llamada tardó 0,9 s en vez de esperar a que el ensayo terminara. Con `OLLAMA_NUM_PARALLEL=1` eso importa: una respuesta que nadie va a leer ocupa el único turno del modelo.

Ojo: FastAPI no cancela el endpoint cuando el cliente se desconecta de una respuesta normal. Para cortar también ese caso habría que revisar `request.is_disconnected()` o responder en streaming al cliente.

`OLLAMA_TIMEOUT_S` (120 s) limita la llamada **entera**. El timeout del socket solo limita la espera entre fragmentos, y una respuesta que nunca termina podría durar para siempre sin el otro límite.

### La cola y la ley de Little otra vez

`OLLAMA_NUM_PARALLEL=1` atiende una llamada a la vez. Con 2 usuarios de Locust:

| | Simulado | Ollama |
|---|---|---|
| Solicitudes en 5 min | ~350 (estimado) | 57 |
| p50 en el servidor | ~0,7 s | 10,6 s |
| p95 en el servidor | ~1,5 s | 25 s |
| p95 por llamada al modelo | — | 12,4 s |

Una respuesta con herramientas son dos llamadas al modelo. Mientras un usuario espera las suyas, el otro hace cola. La latencia del servidor es la de las llamadas **más la cola**, y el modelo cerrado de Locust lo disimula: como cada usuario espera su respuesta, llegaron unas 6 veces menos solicitudes.

En CPU el SLO de 3 s es inalcanzable, y la alerta "Latencia p95 alta" quedó en `pending` a los pocos minutos (24,75 s). Las opciones reales son GPU, un modelo más pequeño, respuestas en streaming (el usuario ve el primer token antes) o menos llamadas por respuesta.

### Los modelos pequeños son frágiles con el prompt

Con el prompt del agente (español, varias reglas), `qwen2.5:1.5b` **no llamó ninguna herramienta** en 6 preguntas. Respondió de memoria: dijo que el tubo PVC costaba $15.000 (cuesta $14.500) y que no había alicates (sí hay). Medido sobre las mismas 6 preguntas:

| Prompt del sistema | Preguntas con herramienta |
|---|---|
| El del agente, en español | 0 de 6 |
| "You are a helpful assistant." | 5 de 6 |
| "You are a helpful assistant. Answer in Spanish." | 0 de 6 |
| El de `SISTEMA_OLLAMA` | 5 de 6, con precios reales |

Una sola frase apaga las herramientas. Por eso el proveedor Ollama trae **su propio prompt** (`Proveedor.sistema`): cada modelo responde distinto a las mismas instrucciones, y un cambio de prompt se mide como un cambio de código.

### Lo que vio el evaluador

En 5 min de tráfico, **27 % de respuestas aprobadas** (el simulado sano da 100 %), y la alerta "Calidad de respuestas baja" quedó en `pending`.

- **`cita_fuente`** falló 36 veces de 50. El prompt pide la fuente y el modelo casi nunca la pone.
- **`fiel_a_herramienta`** no falló ninguna vez. Cuando usa herramientas, copia bien los precios.
- **Herramientas usadas:** el 81 % de las respuestas usó alguna, casi siempre `buscar_producto`. Nunca llamó `consultar_politica` ni `crear_pedido`. A "¿Puedo pagar con Bre-B?" respondió de memoria.

El modelo real también enseñó algo al evaluador: escribe los precios como `14,500.00`, y el evaluador solo entendía `$14.500`. Habría marcado como alucinación un precio correcto. Ahora acepta los dos formatos y sigue detectando el error real que cometió el modelo: "24.500.000 COP" por un alicate de $24.500.

### Costo por token frente a costo de hardware

`costos.toml` pone el modelo local a 0 USD, y el dashboard de costos marca 0. No es gratis: son 1,5 GB de RAM ocupados, la CPU al máximo mientras genera, y energía. En la nube se pagaría la máquina por hora, aunque no llegue ninguna pregunta. La comparación honesta es USD por 1.000 respuestas **buenas**: un modelo barato que acierta el 27 % puede salir más caro que uno de pago que acierta el 95 %.

### Preguntas de entrevista

- *¿Qué mides en un LLM local que no mides en una API?* Tiempo de prefill, tokens/s de generación, tiempo al primer token, tiempo de carga, RAM del modelo y la cola de solicitudes. En una API eso lo resuelve el proveedor y tú ves latencia y HTTP 429.
- *¿Por qué tu agente usa un prompt distinto con Ollama?* Porque medí que el prompt del agente apagaba las herramientas en el modelo pequeño. El prompt es parte del modelo, no del agente.
- *¿Un modelo local es más barato?* Por token, sí. Por respuesta correcta, depende de la calidad, y eso solo se sabe midiendo con un evaluador.

## 14. Un modelo de pago con Claude (`agente/app/proveedores/claude.py`)

`make claude` pone al agente a usar la API de Anthropic. Necesitas `ANTHROPIC_API_KEY` en `.env` (mira `.env.ejemplo`) y saldo en la cuenta. `make calma` vuelve al simulado. Decisión completa en el [ADR 0004](adr/0004-claude-api.md).

### Las cuatro tarifas de un token

En el simulado y en Ollama un token es un token. En la API de Claude hay cuatro precios (USD por millón de tokens, Claude Opus 5.5):

| Tipo de token | Precio | De dónde sale |
|---|---|---|
| Entrada normal | 4,00 | `usage.input_tokens` |
| Lectura de la caché | 0,20 (0,05x) | `usage.cache_read_input_tokens` |
| Escritura en la caché (5 min) | 5,00 (1,25x) | `usage.cache_creation_input_tokens` |
| Salida, con el razonamiento | 20,00 | `usage.output_tokens` |

Ojo con la trampa: `input_tokens` **no** incluye los tokens de la caché. Si solo sumas `input_tokens` × precio de entrada, el costo te sale mal. Por eso el proveedor devuelve los cuatro números separados (`RespuestaLLM.consumos`) y `TablaCostos.costo_usd` cobra cada uno a su precio. En el span `chat` quedan como `gen_ai.usage.cache_read.input_tokens` y `gen_ai.usage.cache_creation.input_tokens`, y `gen_ai.usage.input_tokens` lleva el total.

### La caché del prompt, con números

En cada llamada se repiten el catálogo de herramientas y el prompt del sistema (~1.000 tokens). Un ejemplo con cifras redondas (las mismas de `test_bucle_completo_con_claude`), una pregunta con una herramienta, o sea dos llamadas al modelo:

| | Sin caché | Con caché, 1.ª pregunta | Con caché, preguntas siguientes (< 5 min) |
|---|---|---|---|
| Costo estimado | ~0,012 USD | ~0,009 USD | ~0,004 USD |

La primera pregunta paga la escritura (1,25x), pero la segunda llamada del mismo bucle ya lee de la caché. Las siguientes preguntas leen el prefijo fijo casi gratis. Es la palanca 2 de la sección 6, ahora medible. Son estimaciones: los números reales salen de tus trazas.

### El razonamiento se cobra aunque no se vea

Opus 5.5 piensa antes de responder y esos tokens van en `output_tokens`, al precio de salida. La API no devuelve el texto del razonamiento, pero sí cuánto fue: `claude.razonamiento_tokens` en el span. `CLAUDE_ESFUERZO` (por defecto `low`) controla cuánto piensa. Subirlo puede mejorar la calidad, pero cuesta y tarda más: es un experimento para medir con el evaluador, no para adivinar.

Esos bloques de razonamiento tienen una firma y deben volver **sin cambios** en el siguiente paso del bucle. Por eso `Mensaje` tiene el campo `crudo`: guarda la respuesta original de Claude y el proveedor la reenvía tal cual.

### Rechazos y reintento en otro modelo

Los filtros de seguridad de Claude pueden declinar una solicitud (HTTP 200 con `stop_reason: "refusal"`). Con `fallbacks="default"`, la API la reintenta sola en el modelo que recomienda Anthropic para ese caso. Si hubo reintento, `usage.iterations` trae un registro por intento: el agente cobra cada uno a su precio y el span guarda `claude.fallback_modelo`. Si aun así se rechaza, el usuario recibe una respuesta fija y el span guarda `claude.rechazo_categoria`.

### Errores

| Lo que pasa | Lo que ves |
|---|---|
| Falta la llave | 503 y en el log: "Falta la credencial de Anthropic" |
| Llave inválida (401) | "Anthropic rechazó la credencial" |
| Modelo mal escrito (404) | "Anthropic no encuentra el modelo" |
| Sin saldo (400) | El mensaje de la API, por ejemplo "credit balance is too low" |
| 429, 5xx, 529 o corte de red | El SDK reintenta 2 veces; si sigue, 503 y la alerta de tasa de error |

### Trazas: tu span y el del SDK

El SDK de Anthropic emite su propio span por llamada (convenciones `gen_ai.*`) con el proveedor de OpenTelemetry que ya registra el agente. En Tempo queda dentro del span `chat` del agente. Las métricas de tokens y costo salen solo del agente: si sumaras tokens desde los spans, contarías dos veces.

### El freno de mano: tope de gasto diario (`agente/app/guardian.py`)

Una alerta de gasto proyectado avisa, pero no frena: si te llega a las 3 a. m., el dinero se sigue yendo mientras duermes. El tope sí frena. Cada llamada a Claude suma su costo real al gasto del día; cuando llega a `TOPE_DIARIO_USD`, el agente responde con el simulado hasta la medianoche (hora de Colombia) y la alerta `torre-tope-diario` avisa por Telegram. Al día siguiente vuelve solo a Claude.

Tres decisiones que vale la pena explicar en una entrevista:

- **El gasto se guarda en SQLite, en un volumen.** Si viviera en memoria, reiniciar el agente borraría la cuenta y saltaría el tope. Un freno que se suelta al reiniciar no es un freno.
- **El usuario sigue recibiendo respuesta.** Degradar (pasar a un modelo peor) es mejor que fallar con 503: el SLO de disponibilidad no se quema por una decisión de costos.
- **Se revisa antes de cada solicitud, no a mitad.** Cambiar de modelo a mitad de una conversación rompería el bucle (los bloques de razonamiento de Claude no sirven en otro modelo). El precio: el gasto puede pasar el tope por lo que cuesten las solicitudes en curso.

Límite conocido: con varias réplicas (fase 3), cada una llevaría su propia cuenta. Ahí el gasto tendría que estar en un lugar compartido.

### El modo guardián: degradar antes que fallar

El tope es un interruptor: todo o nada. El guardián lo convierte en una escalera. Por defecto tiene tres escalones: `CLAUDE_MODELO` (Opus 5.5), Haiku 5.5 y el simulado. Con `GUARDIAN_CADENA` puedes armar otra, por ejemplo con Ollama en medio.

Baja de escalón por dos motivos:

- **Presupuesto.** Al 80 % del tope pasa a Haiku: cuesta 0,10 USD por millón de tokens de entrada frente a 4 USD de Opus, así que el 20 % que queda rinde 40 veces más. Al 100 % salta al primer escalón gratis.
- **SLO.** Mira las últimas 20 solicitudes del escalón actual. Si fallan más del 25 % o el p95 pasa 3 s, baja un escalón. Tras 5 min vuelve a probar el de arriba.

Es el mismo patrón que un *circuit breaker* (cortacircuitos): cuando algo de lo que dependes falla, dejas de insistir, usas una alternativa y cada cierto tiempo pruebas si ya se recuperó. Lo que cambia es que aquí la alternativa no es un error rápido, sino un modelo más simple.

Algunas decisiones:

- **El SLO del guardián es más laxo que el de la alerta (25 % frente a 1 %).** Bajar de modelo empeora las respuestas: solo vale la pena ante una emergencia, como un 529 sostenido de Anthropic o una llave rota. Para el día a día ya están las alertas de tasa de error y de burn rate.
- **La ventana es por escalón.** Al cambiar de modelo, la ventana empieza limpia: los errores de Opus no deben hacer bajar a Haiku.
- **Un bloqueo por prompt injection no cuenta.** Dice algo del usuario, no de la salud del modelo.
- **Cada cambio queda en tres sitios:** un log `evento=guardian_cambio` con el motivo, el gauge `agente.guardian.nivel` (con el modelo como etiqueta) y la alerta `torre-guardian-degradado`, que llega a Telegram.

### Lo que falta medir (tarea para ti)

Con `make claude` y unos minutos de `make trafico` (calcula antes cuánto vas a gastar), anota:

| Medida | Valor |
|---|---|
| Tokens de entrada y salida por llamada | pendiente |
| Porcentaje de entrada leída de la caché | pendiente |
| Costo por respuesta | pendiente |
| Latencia p95 frente al SLO de 3 s | pendiente |
| Respuestas aprobadas por el evaluador | pendiente |

### Preguntas de entrevista

- *¿Cómo calculas el costo de una llamada a un LLM?* Con los tokens que devuelve la API, separados por tarifa: entrada, lectura de caché, escritura en caché y salida. Sumar solo entrada y salida da un número equivocado.
- *¿Cuándo conviene la caché del prompt?* Cuando un prefijo grande se repite antes de que expire (5 min). Escribir cuesta 1,25x; leer, 0,05x en Opus 5.5. Con dos usos ya se recupera.
- *¿Cómo evitas una factura sorpresa?* Con dos capas: una alerta que proyecta el gasto del mes y un tope diario que cambia a un modelo gratis cuando se supera, guardado fuera de la memoria del proceso. Y un límite de gasto en la consola del proveedor, por si todo lo demás falla.
- *¿Qué haces si tu proveedor de LLM se cae?* Degradar en vez de fallar: una escalera de modelos con un cortacircuitos que baja de escalón cuando se incumple el SLO y vuelve a probar tras un enfriamiento. El usuario recibe una respuesta más simple en lugar de un 503, y la alerta avisa a una persona.
- *¿Por qué no guardas la llave en el código?* Porque el repositorio es público y el historial de git no olvida. La llave vive en `.env` (fuera de git) o en el gestor de secretos del entorno.

## Dependencias

Las versiones exactas están en `agente/requirements.txt`, resueltas con Python 3.12 dentro de Docker. Para actualizarlas:

```bash
docker run --rm -v "$PWD/agente/requirements.in:/w/requirements.in:ro" python:3.12-slim \
  sh -c "pip install -q -r /w/requirements.in && pip freeze"
```

Copia la salida a `requirements.txt`, corre `make pruebas` y `make humo`, y revisa el changelog de las librerías que cambiaron de versión mayor. (En OpenTelemetry 1.46 ya cambió de lugar el `LoggingHandler`; ver `telemetria.py`.)
