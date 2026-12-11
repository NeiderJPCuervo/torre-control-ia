# Torre de Control IA

Plataforma para **observar y operar agentes de IA en producción**: trazas de cada conversación, latencia, errores, tokens, **costo en dólares**, intentos de prompt injection, **calidad de las respuestas**, SLO y **alertas con runbooks** que llegan a Telegram. Todo con estándares abiertos (OpenTelemetry) y desplegable con un comando.

El agente de ejemplo es el asistente de una ferretería de Medellín: consulta precios y stock, crea pedidos y responde por políticas de la tienda usando herramientas sobre SQLite.

> **Por qué:** en 2026 monitorear sistemas de IA es el uso principal de los equipos SRE, y en Colombia solo 1 de cada 5 proyectos de IA llega a producción. El cuello de botella no es el modelo: es operarlo.

## Arranque rápido

Requiere Docker con Compose (unos 1,5 GB de RAM libres).

```bash
docker compose up -d --build --wait
docker compose --profile trafico run --rm --no-deps trafico  # 2 minutos de carga con Locust
```

| Qué | Dónde |
|---|---|
| API del agente (Swagger) | http://127.0.0.1:8010/docs |
| Grafana | http://127.0.0.1:3000 → Dashboards → *Torre de Control IA* |
| Prometheus | http://127.0.0.1:9090 |
| Alertas | Grafana → Alerting → Alert rules · `make alertas` en la terminal |

Pregúntale algo:

```bash
curl -s -X POST http://127.0.0.1:8010/chat -H 'Content-Type: application/json' \
  -d '{"mensaje": "¿Hay taladro percutor?"}'
```

La respuesta incluye las herramientas usadas, los tokens, el costo y el `trace_id`, que puedes buscar en Grafana → Explore → Tempo.

Practica caos y mira cómo reaccionan los dashboards y las alertas:

```bash
make caos                   # 30 % de fallas en herramientas y 5 % en el modelo
make lento                  # el agente responde 3 veces más lento
make degradar               # el 30 % de las respuestas sale mal (sin fuente, cifras inventadas)
SEGUNDOS=900 make trafico   # 15 minutos de carga (Locust)
make alertas                # qué alertas están en Pending o Firing
make calma                  # vuelve a la normalidad
```

`make` sin argumentos lista todos los atajos.

**Pruebas de carga** con [Locust](https://locust.io) (`carga/locustfile.py`), en tres perfiles:

```bash
make trafico     # normal: 3 usuarios, 5 % de ataques (PERFIL, SEGUNDOS y USUARIOS se pueden cambiar)
make pico        # 3 → 15 → 3 usuarios en 6 min: ¿aguanta el agente un pico?
make ataque      # 50 % de intentos de prompt injection: ninguno debe pasar
make locust      # interfaz web con gráficos en vivo: http://127.0.0.1:8089
```

Locust mide la latencia desde el cliente por tipo de pregunta y cuenta como falla cualquier respuesta que no sea 200 o un ataque que no se bloqueó.

## Alertas

Siete reglas como código en [`observabilidad/grafana/alertas/`](observabilidad/grafana/alertas/), cada una con su [runbook](docs/runbooks/):

| Alerta | Se dispara cuando |
|---|---|
| Tasa de error alta (crítica) | más del 5 % de errores durante 5 min |
| Latencia p95 alta | p95 mayor que 3 s durante 10 min |
| Gasto mensual proyectado alto | el ritmo de la última hora proyecta más de 50 USD al mes |
| Agente sin telemetría (crítica) | el agente deja de enviar su latido durante 2 min (caído o sin conexión) |
| Error budget quemándose rápido (crítica) | burn rate > 14,4 en 1 h y en 5 min: el budget del SLO de 99 % se acabaría en 2 días |
| Error budget quemándose lento | burn rate > 6 en 6 h y en 30 min: se acabaría en 5 días |
| Calidad de respuestas baja | menos del 90 % de las respuestas pasa las revisiones del evaluador durante 10 min |

Por defecto las notificaciones llegan a un receptor local (`docker compose logs -f receptor-alertas`), sin cuentas.

**Para recibirlas en Telegram:**

1. En Telegram, habla con **@BotFather**, envía `/newbot` y copia el token.
2. Crea tu `.env` y pega el token en `TELEGRAM_BOT_TOKEN`: `cp .env.ejemplo .env`. Ese archivo está en `.gitignore`.
3. Abre tu bot, envíale `/start` y corre `make telegram-chat`. Copia tu chat_id en `TELEGRAM_CHAT_ID`.
4. En `.env`, quita el `#` de la línea `COMPOSE_FILE=...` y reinicia con `make arriba`.
5. Corre `make alerta-prueba`. Te debe llegar un mensaje. Si sale `401 Unauthorized`, el token está mal copiado; si sale `chat not found`, revisa el chat_id.

## Arquitectura

```
tráfico ──> agente (FastAPI) ──OTLP──> OTel Collector ──> Prometheus · Tempo · Loki ──> Grafana
               │ proveedor: simulado | ollama | claude                   │
               └ herramientas: SQLite                                    │ respuestas
                                                                         ▼
                                        evaluador (cada minuto) ──OTLP──> métricas de calidad
```

Detalle en [docs/arquitectura.md](docs/arquitectura.md). Decisiones en [docs/adr/](docs/adr/).

**Modelo real y local con Ollama** ([ADR 0003](docs/adr/0003-ollama-modelo-local.md)): `make ollama` levanta Ollama, descarga `qwen2.5:1.5b` (~1 GB la primera vez, más ~3,5 GB de imagen) y pone al agente a usarlo. Necesita ~1,5 GB de RAM libres. Los mismos dashboards, alertas y evaluador muestran cómo cambian la latencia, los tokens y la calidad. `make ollama-apagar` vuelve al simulado y libera la RAM. `make caos` y `make arriba` conservan el proveedor en uso; `make lento`, `make degradar` y `make calma` usan el simulado.

**Modelo de pago con Claude** ([ADR 0004](docs/adr/0004-claude-api.md)): pon tu `ANTHROPIC_API_KEY` en `.env` y corre `make claude`. El dashboard de costos muestra lo que factura Anthropic, con la caché del prompt incluida, y cada span `chat` dice cuántos tokens fueron razonamiento. Cada respuesta cuesta dinero: calcula el gasto antes de una prueba de carga. Un **tope de gasto diario** (`TOPE_DIARIO_USD`, 1 USD por defecto) pasa el agente al simulado y avisa por Telegram si se supera. `make calma` vuelve al simulado.

- **LLM simulado por defecto** ([ADR 0002](docs/adr/0002-llm-simulado-por-defecto.md)): se comporta como un modelo real para la plataforma (pasos, latencia con colas lentas, tokens que crecen), pero no cuesta dinero ni RAM.
- **¿Por qué no Langfuse?** ([ADR 0001](docs/adr/0001-construir-vs-usar.md)): el objetivo es aprender a operar toda la cadena; como todo es OpenTelemetry, las mismas trazas se pueden mandar a Langfuse o a Grafana Cloud cambiando variables de entorno.

## Desarrollo

```bash
make venv        # entorno virtual con dependencias de desarrollo
make pruebas     # ruff + zizmor + 121 pruebas del agente y del evaluador (lo mismo que el CI)
make humo        # prueba de punta a punta con el stack arriba
make dashboards  # regenera los dashboards desde observabilidad/grafana/generar.py
```

| Variable | Por defecto | Para qué |
|---|---|---|
| `PROVEEDOR` | `simulado` | `simulado`, `ollama` o `claude` (`make ollama` y `make claude` lo configuran solos) |
| `OLLAMA_MODELO` | `qwen2.5:1.5b` | Modelo de Ollama (`qwen2.5:0.5b` si tienes poca RAM) |
| `OLLAMA_TIMEOUT_S` | `120` | Tiempo máximo de una llamada a Ollama |
| `ANTHROPIC_API_KEY` | vacía | Llave de la API de Claude (solo en `.env`, nunca en el código) |
| `CLAUDE_MODELO` | `claude-opus-5-5` | Modelo de Claude (`claude-sonnet-5-5` o `claude-haiku-5-5` gastan menos) |
| `CLAUDE_ESFUERZO` | `low` | Cuánto razona Claude: `low`, `medium`, `high`, `xhigh` o `max` |
| `CLAUDE_MAX_TOKENS`, `CLAUDE_TIMEOUT_S` | `4096`, `60` | Tope de salida y tiempo máximo de una llamada a Claude |
| `TOPE_DIARIO_USD` | `1` | Gasto real máximo por día (hora de Colombia); al pasarlo responde el simulado. `0` = sin tope |
| `FALLA_HERRAMIENTA`, `FALLA_LLM` | `0` | Probabilidad de falla inyectada (0 a 1) |
| `FALLA_CALIDAD` | `0` | Probabilidad de que el simulador degrade una respuesta (0 a 1) |
| `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT` | `false` (`true` en `compose.yaml`) | Guarda el texto de las conversaciones en los logs para el evaluador |
| `EVALUADOR_INTERVALO` | `60` | Segundos entre ciclos del evaluador |
| `LATENCIA_FACTOR` | `1` | Multiplica la latencia simulada |
| `MAX_PASOS` | `5` | Máximo de llamadas al modelo por solicitud |
| `AGENTE_PUERTO` | `8010` | Puerto del agente en tu equipo |
| `RECEPTOR_PUERTO` | `8020` | Puerto del receptor de alertas en tu equipo |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | vacías | Alertas por Telegram (solo en `.env`) |

## Seguridad de la cadena de suministro

Acciones del CI fijadas por SHA, imagen base por digest, auditoría de los workflows con [zizmor](https://docs.zizmor.sh/) y Dependabot semanal con 7 días de espera antes de proponer una versión nueva. Qué hace cada cosa y por qué, en [docs/seguridad.md](docs/seguridad.md).

## Estado

Fase 1 de 4 terminada; fase 2 en curso (alertas, runbooks, evaluador de calidad, pruebas de carga, modelo local con Ollama y proveedor Claude con tope de gasto diario listos). Siguientes pasos en la [hoja de ruta](docs/hoja-de-ruta.md): modo guardián, Kubernetes, Terraform y la nube.

## Licencia

[MIT](LICENSE) © 2026 Jhon Neider Cuervo Quintero.

---

## English summary

**AI Control Tower** is an observability and operations platform for AI agents. A demo hardware-store agent (FastAPI, tool calling over SQLite) emits OpenTelemetry traces, metrics and logs following the GenAI semantic conventions. These go to an OTel Collector → Prometheus, Tempo and Loki → Grafana, with dashboards defined as code: golden signals, SLOs, per-conversation traces, token usage, USD cost and blocked prompt-injection attempts. An online evaluator reads each answer from Loki, scores it with rules (cites its source, numbers match the tool results, no leaked internals) and publishes a quality SLO, plus an estimate of the injection detector's false-positive rate. A simulated LLM provider is the default, so the whole stack runs on a 6 GB laptop and in CI at no cost; a local Ollama provider (`qwen2.5:1.5b`, CPU only) and a Claude provider (official `anthropic` SDK, with real cost per token type including prompt-cache reads and writes) are one command away, with a daily spend cap that falls back to the simulated provider and pages on Telegram. Alert rules, contact points and notification policies are provisioned as code too (error rate, p95 latency, projected monthly spend, missing telemetry, multiwindow SLO burn rate and answer quality), each with a runbook, delivered to Telegram and to a local webhook receiver used in CI. Load tests use Locust with normal, spike and attack profiles; the attack profile fails if any injection attempt gets past the detector. CI runs lint, 121 tests and an end-to-end smoke test (including a short Locust run) that checks telemetry actually reaches each backend and that a test notification is delivered. Next: automatic model downgrade on budget or SLO burn, Kubernetes (k3d + Kustomize), supply-chain checks (Trivy, SBOM) and Terraform on a cloud VM.
