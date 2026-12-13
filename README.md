# Torre de Control IA

Plataforma para **observar y operar agentes de IA en producción**: trazas de cada conversación, latencia, errores, tokens, **costo en dólares**, intentos de prompt injection, **calidad de las respuestas**, SLO y **alertas con runbooks** que llegan a Telegram. Todo con estándares abiertos (OpenTelemetry) y desplegable con un comando.

El agente de ejemplo es el asistente de una ferretería de Medellín: consulta precios y stock, crea pedidos y responde por políticas de la tienda usando herramientas sobre SQLite.

<p align="center">
  <img src="docs/img/game-day.gif" width="900" alt="Simulacro de caos en el dashboard de Grafana: tras make caos la tasa de error sube, la alerta pasa de normal a pending y a firing, llega la notificación con el runbook, la traza muestra la herramienta que falló y, tras make calma, el agente se recupera">
  <br>
  <sub><b>Un game day real, acelerado.</b> <code>make caos</code> → la alerta crítica se dispara a los 6 min → la notificación trae el runbook → la traza muestra qué falló → <code>make calma</code> → recuperación. <a href="#simulacro-de-caos-game-day">Cómo repetirlo</a>.</sub>
</p>

> **Por qué:** en 2026 monitorear sistemas de IA es el uso principal de los equipos SRE, y en Colombia solo 1 de cada 5 proyectos de IA llega a producción. El cuello de botella no es el modelo: es operarlo.

## En imágenes

[![Consola web: chat con el agente y la telemetría de cada respuesta](docs/img/consola.png)](docs/img/consola.png)

*La consola web: señales doradas en vivo, presupuesto de error, guardián y gasto. Cada respuesta del chat muestra sus herramientas, tokens, costo y latencia, y abajo se dibuja la cascada de su traza. El intento de prompt injection se bloquea antes de llegar al modelo.*

**¿Sin Docker?** `make demo` abre la consola con datos grabados de un simulacro real, sin agente ni servidor. Es la misma versión que se publica en GitHub Pages: ver [docs/demo.md](docs/demo.md).

| Visión general: señales doradas, SLO y calidad | Guardián y SLO: error budget y burn rate |
|---|---|
| [![Dashboard de visión general](docs/img/vision-general.png)](docs/img/vision-general.png) | [![Dashboard de guardián y SLO](docs/img/guardian-slo.png)](docs/img/guardian-slo.png) |
| **Costos (FinOps): dólares, tokens y proyección del mes** | **Una conversación en Tempo: cada paso del agente** |
| [![Dashboard de costos](docs/img/costos.png)](docs/img/costos.png) | [![Traza de una conversación con una herramienta en rojo](docs/img/traza.png)](docs/img/traza.png) |
| **Alertas como código, cada una con su runbook** | |
| [![Reglas de alerta en Grafana](docs/img/alertas.png)](docs/img/alertas.png) | |

Los tres dashboards usan la paleta de la consola, y cada color significa siempre lo mismo: verde bien, ámbar cuidado, rojo mal y violeta seguridad. Las líneas verticales son anotaciones: cada arranque del agente (un paso del game day, como `make caos` o `make calma`) y cada cambio de modelo del guardián. Las variables *Proveedor* y *Modelo* filtran los paneles para comparar modelos. Las capturas de los dashboards son de un simulacro con el proveedor simulado: tráfico normal, un ataque de prompt injection, `make caos` y `make calma`.

## Arranque rápido

Requiere Docker con Compose (unos 1,5 GB de RAM libres).

```bash
docker compose up -d --build --wait
docker compose --profile trafico run --rm --no-deps trafico  # 2 minutos de carga con Locust
```

| Qué | Dónde |
|---|---|
| Consola web (chat con telemetría) | http://127.0.0.1:8030 |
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

O abre la **consola web** en http://127.0.0.1:8030: arriba, las señales doradas de los últimos 30 minutos; a la derecha, el presupuesto de error, el guardián y el gasto; en el chat, las cifras de cada respuesta, y abajo, la cascada de su traza (con un botón para abrirla en Grafana). Ver [consola/README.md](consola/README.md).

El agente recuerda la conversación si le mandas el mismo `conversacion_id` (la respuesta trae uno si no lo envías):

```bash
curl -s -X POST http://127.0.0.1:8010/chat -H 'Content-Type: application/json' \
  -d '{"mensaje": "¿Y cuánto cuesta?", "conversacion_id": "mi-chat"}'
```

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

## Simulacro de caos (game day)

El GIF del inicio es una corrida real del 11 de diciembre de 2026, con 3 usuarios de Locust y el proveedor simulado:

| Minuto | Qué pasó |
|---|---|
| 0:00 | `make caos`: 30 % de fallas en herramientas y 5 % en el modelo |
| 1:00 | "Tasa de error alta" pasa a *Pending*: la condición se cumple, pero aún no se ha sostenido 5 min |
| 6:00 | Pasa a *Firing* (error del 8,6 %) y llega la notificación con el enlace al [runbook](docs/runbooks/tasa-de-error.md) |
| 7:20 | Diagnóstico con el runbook: la traza en Tempo muestra en rojo la herramienta que falló |
| 7:30 | `make calma` quita las fallas |
| 10:00 | La alerta vuelve a *Normal* sola, sin que nadie la apague a mano |

Para repetirlo:

```bash
make arriba
SEGUNDOS=900 make trafico   # en otra terminal: 15 min de carga
make caos                   # espera ~6 min mirando el dashboard y make alertas
make calma                  # cuando la alerta esté en Firing
```

En los dashboards, una anotación vertical marca el momento de cada `make caos` y `make calma`, con las fallas que tenía el agente al arrancar. Dos cosas que deja ver: la alerta tarda 6 minutos porque espera a que el problema se sostenga (así no despierta a nadie por un pico de un minuto), y el SLO de disponibilidad del dashboard sigue en rojo un rato después de la recuperación: mide todo el rango del dashboard, y el error budget gastado no vuelve.

## Arquitectura

```mermaid
flowchart LR
    U([Usuarios · Locust]) -->|POST /chat| A
    W([Consola web<br/>React · nginx]) -->|/chat · /salud<br/>/resumen · /trazas| A
    subgraph A[agente · FastAPI]
        direction TB
        S[Detector de<br/>prompt injection] --> L[Bucle del agente]
        L --> P[Modelo<br/>simulado · Ollama · Claude]
        L --> H[Herramientas<br/>SQLite]
    end
    A -->|OTLP: trazas,<br/>métricas y logs| C[OTel Collector]
    A -.->|consultas fijas<br/>para la consola| PR
    C --> PR[(Prometheus)] & T[(Tempo)] & LK[(Loki)]
    PR & T & LK --> G[Grafana<br/>dashboards y alertas como código]
    LK -->|respuestas| E[Evaluador<br/>de calidad]
    E -->|OTLP| C
    G -->|alerta + runbook| TG([Telegram])
```

Detalle en [docs/arquitectura.md](docs/arquitectura.md). Decisiones en [docs/adr/](docs/adr/). Seguridad del LLM, riesgo por riesgo, frente al OWASP Top 10: [docs/owasp-llm.md](docs/owasp-llm.md).

**Modelo real y local con Ollama** ([ADR 0003](docs/adr/0003-ollama-modelo-local.md)): `make ollama` levanta Ollama, descarga `qwen2.5:1.5b` (~1 GB la primera vez, más ~3,5 GB de imagen) y pone al agente a usarlo. Necesita ~1,5 GB de RAM libres. Los mismos dashboards, alertas y evaluador muestran cómo cambian la latencia, los tokens y la calidad. `make ollama-apagar` vuelve al simulado y libera la RAM. `make caos` y `make arriba` conservan el proveedor en uso; `make lento`, `make degradar` y `make calma` usan el simulado.

**Modelo de pago con Claude** ([ADR 0004](docs/adr/0004-claude-api.md)): pon tu `ANTHROPIC_API_KEY` en `.env` y corre `make claude`. El dashboard de costos muestra lo que factura Anthropic, con la caché del prompt incluida, y cada span `chat` dice cuántos tokens fueron razonamiento. Cada respuesta cuesta dinero: calcula el gasto antes de una prueba de carga. El **modo guardián** cuida el bolsillo y el SLO: al 80 % del tope de gasto diario (`TOPE_DIARIO_USD`, 1 USD por defecto) pasa de Opus a Haiku, al 100 % al simulado, y si un modelo falla o se pone lento baja un escalón solo. Cada cambio avisa por Telegram. `make calma` vuelve al simulado.

**Tu inventario real** ([guía](docs/ferreteria-real.md), [ADR 0006](docs/adr/0006-inventario-real-solo-lectura.md)): `make ferreteria CARPETA=...` conecta el agente a la base de [Sistema-de-Inventario-Ferre](https://github.com/NeiderJPCuervo/Sistema-de-Inventario-Ferre), la app de escritorio con la que se maneja la ferretería. Lee en solo lectura (Docker `:ro`, SQLite `mode=ro` y sin `crear_pedido`) y suma tres preguntas del dueño: cuánto vendió hoy, en la semana o en el mes, lo más vendido y cuánto vale el inventario. Los nombres de los clientes nunca salen de la base. `make ejemplo` vuelve a los datos de ejemplo.

- **LLM simulado por defecto** ([ADR 0002](docs/adr/0002-llm-simulado-por-defecto.md)): se comporta como un modelo real para la plataforma (pasos, latencia con colas lentas, tokens que crecen), pero no cuesta dinero ni RAM.
- **¿Por qué no Langfuse?** ([ADR 0001](docs/adr/0001-construir-vs-usar.md)): el objetivo es aprender a operar toda la cadena; como todo es OpenTelemetry, las mismas trazas se pueden mandar a Langfuse o a Grafana Cloud cambiando variables de entorno.

## Comparativa de modelos

El mismo agente, las mismas preguntas y los mismos dashboards con tres modelos distintos. Así se ve lo que cambia de verdad al pasar de un modelo a otro: latencia, costo y calidad.

| Modelo | p95 en el servidor | Costo por respuesta | Calidad (evaluador) | Qué enseña |
|---|---|---|---|---|
| Simulado | 1,48 s | 0,0061 USD¹ | 100 % | La plataforma completa sin gastar dinero ni RAM |
| Ollama `qwen2.5:1.5b` (CPU) | 25 s | 0 USD² | 27 % | En CPU el SLO de 3 s es inalcanzable y los modelos pequeños olvidan citar la fuente |
| Claude Opus 5.5 | pendiente | pendiente | pendiente | Se mide con `make claude` y `make comparar` (necesita tu llave de la API) |

¹ Cifra ficticia: el simulado cobra tokens inventados a la tarifa de Claude Opus 5.5 para practicar FinOps.
² Sin factura por tokens, pero con costo de hardware: RAM, CPU y energía.

**Cómo se midió.** El simulado, con `make comparar` (11 de diciembre de 2026: 508 solicitudes en 5 min con 3 usuarios de Locust). Ollama, con 2 usuarios durante 5 min en un portátil de 5,6 GB sin GPU; el detalle está en [docs/aprendizaje.md](docs/aprendizaje.md#la-cola-y-la-ley-de-little-otra-vez). Para llenar la fila de Claude basta con poner al agente a usarlo (`make claude`) y correr la misma medición:

```bash
make comparar    # 5 min de carga y luego una fila de esta tabla: p50, p95, errores, costo, tokens y calidad
```

`make comparar` usa [`scripts/comparar_modelos.py`](scripts/comparar_modelos.py), que consulta Prometheus y agrupa por modelo. Ojo con Claude: 5 minutos de carga son cientos de respuestas pagadas. Además, si el gasto del día llega al tope (`TOPE_DIARIO_USD`), el agente pasa al simulado a mitad de la medición y la tabla mezcla los dos modelos. Empieza con algo corto, como `SEGUNDOS=60 USUARIOS=1 make comparar`.

## Desarrollo

```bash
make venv        # entorno virtual con dependencias de desarrollo
make pruebas     # ruff + zizmor + mypy estricto + 242 pruebas con cobertura (lo mismo que el CI)
make humo        # prueba de punta a punta con el stack arriba
make k8s-validar # valida los manifiestos de Kubernetes con kubeconform
make evals       # 28 preguntas doradas contra el agente (también con PROVEEDOR=ollama o claude)
make dashboards  # regenera los dashboards desde observabilidad/grafana/generar.py
make consola     # consola web con recarga en vivo en http://127.0.0.1:5173 (necesita Node 22+)
make consola-pruebas # lint, tipos y pruebas de la consola (lo mismo que el CI)
make demo        # la consola con datos grabados, sin agente ni Docker (ver docs/demo.md)
```

| Variable | Por defecto | Para qué |
|---|---|---|
| `PROVEEDOR` | `simulado` | `simulado`, `ollama` o `claude` (`make ollama` y `make claude` lo configuran solos) |
| `FERRETERIA_CARPETA` | vacía | Carpeta de `ferreteria.db` de la app de inventario; el agente la lee en solo lectura (`make ferreteria` la guarda en `.env`) |
| `OLLAMA_MODELO` | `qwen2.5:1.5b` | Modelo de Ollama (`qwen2.5:0.5b` si tienes poca RAM) |
| `OLLAMA_TIMEOUT_S` | `120` | Tiempo máximo de una llamada a Ollama |
| `ANTHROPIC_API_KEY` | vacía | Llave de la API de Claude (solo en `.env`, nunca en el código) |
| `CLAUDE_MODELO` | `claude-opus-5-5` | Modelo de Claude (`claude-sonnet-5-5` o `claude-haiku-5-5` gastan menos) |
| `CLAUDE_ESFUERZO` | `low` | Cuánto razona Claude: `low`, `medium`, `high`, `xhigh` o `max` |
| `CLAUDE_MAX_TOKENS`, `CLAUDE_TIMEOUT_S` | `4096`, `60` | Tope de salida y tiempo máximo de una llamada a Claude |
| `TOPE_DIARIO_USD` | `1` | Gasto real máximo por día (hora de Colombia); al 80 % baja a Haiku y al 100 % responde el simulado. `0` = sin tope |
| `GUARDIAN_CADENA` | vacía | Escalera de modelos del guardián (vacía: `CLAUDE_MODELO`, Haiku y simulado). Ej.: `claude:claude-opus-5-5,ollama,simulado` |
| `GUARDIAN_MAX_ERRORES`, `GUARDIAN_LATENCIA_S` | `0.25`, `3` | El guardián baja un escalón si en las últimas 20 solicitudes fallan más de ese porcentaje o el p95 pasa esos segundos |
| `GUARDIAN_ENFRIAMIENTO_S` | `300` | Segundos antes de volver a probar el modelo de arriba |
| `AGENTE_LLAVE` | vacía | Llave que exige `/chat` (`Authorization: Bearer ...`); vacía = sin llave. Solo en `.env` |
| `LIMITE_POR_MINUTO` | `0` | Peticiones a `/chat` por minuto por llave (o por IP); `0` = sin límite |
| `FALLA_HERRAMIENTA`, `FALLA_LLM` | `0` | Probabilidad de falla inyectada (0 a 1) |
| `FALLA_CALIDAD` | `0` | Probabilidad de que el simulador degrade una respuesta (0 a 1) |
| `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT` | `false` (`true` en `compose.yaml`) | Guarda el texto de las conversaciones en los logs para el evaluador |
| `EVALUADOR_INTERVALO` | `60` | Segundos entre ciclos del evaluador |
| `LATENCIA_FACTOR` | `1` | Multiplica la latencia simulada |
| `MAX_PASOS` | `5` | Máximo de llamadas al modelo por solicitud |
| `HISTORIAL_MAX_MENSAJES` | `10` | Mensajes de la conversación que van al modelo (0 = sin memoria) |
| `HISTORIAL_TTL_S`, `HISTORIAL_MAX_CONVERSACIONES` | `1800`, `1000` | Cuándo se olvida una conversación quieta y cuántas caben en RAM |
| `AGENTE_PUERTO` | `8010` | Puerto del agente en tu equipo |
| `RECEPTOR_PUERTO` | `8020` | Puerto del receptor de alertas en tu equipo |
| `CONSOLA_PUERTO` | `8030` | Puerto de la consola web en tu equipo |
| `PROMETHEUS_URL`, `TEMPO_URL` | vacías (en `compose.yaml`, las de `observabilidad`) | De dónde saca el agente los paneles de la consola (`/resumen`) y sus cascadas (`/trazas`). Vacías = la consola muestra solo el chat |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | vacías | Alertas por Telegram (solo en `.env`) |

## Kubernetes

```bash
make abajo && make k8s-arriba   # clúster k3d local con la Torre completa (consola en :8030)
make k8s-humo                   # la misma prueba de humo, contra el clúster
```

Kustomize con una base y un overlay por entorno, Pod Security `restricted`, disco de solo lectura, probes y límites de recursos. El CI valida los manifiestos con kubeconform y despliega en un clúster k3d real en cada PR. Detalle en [docs/kubernetes.md](docs/kubernetes.md).

## Seguridad de la cadena de suministro

Acciones del CI fijadas por SHA, todas las imágenes de terceros por digest, auditoría de los workflows con [zizmor](https://docs.zizmor.sh/) y Dependabot semanal con 7 días de espera antes de proponer una versión nueva. `/chat` admite una llave de API y un límite de peticiones por cliente, para que nadie gaste tus créditos de Claude. Qué hace cada cosa y por qué, en [docs/seguridad.md](docs/seguridad.md).

Cada versión (`git tag v*`) publica en GHCR imágenes escaneadas con Trivy, con su SBOM (syft), una atestación de procedencia firmada y los manifiestos de Kubernetes por digest. Ver [docs/release.md](docs/release.md).

## Estado

Fase 1 de 4 terminada; fase 2 en curso (alertas, runbooks, evaluador de calidad, pruebas de carga, modelo local con Ollama y proveedor Claude con tope de gasto diario y modo guardián listos). Fase 3 en curso: seguridad de la cadena de suministro, Kubernetes local y CI de release listos. Siguientes pasos en la [hoja de ruta](docs/hoja-de-ruta.md): Terraform y la nube.

## Licencia

[MIT](LICENSE) © 2026 Jhon Neider Cuervo Quintero.

---

## English summary

**AI Control Tower** is an observability and operations platform for AI agents. A demo hardware-store agent (FastAPI, tool calling over SQLite) emits OpenTelemetry traces, metrics and logs following the GenAI semantic conventions. These go to an OTel Collector → Prometheus, Tempo and Loki → Grafana, with dashboards defined as code: golden signals, SLOs, per-conversation traces, token usage, USD cost and blocked prompt-injection attempts. An online evaluator reads each answer from Loki, scores it with rules (cites its source, numbers match the tool results, no leaked internals) and publishes a quality SLO, plus an estimate of the injection detector's false-positive rate. A simulated LLM provider is the default, so the whole stack runs on a 6 GB laptop and in CI at no cost; a local Ollama provider (`qwen2.5:1.5b`, CPU only) and a Claude provider (official `anthropic` SDK, with real cost per token type including prompt-cache reads and writes) are one command away, with a daily spend cap that falls back to the simulated provider and pages on Telegram. Alert rules, contact points and notification policies are provisioned as code too (error rate, p95 latency, projected monthly spend, missing telemetry, multiwindow SLO burn rate and answer quality), each with a runbook, delivered to Telegram and to a local webhook receiver used in CI. A real chaos game day is recorded as a GIF at the top of this README, and `make comparar` measures p95 latency, cost per answer and quality for whichever model is running. Load tests use Locust with normal, spike and attack profiles; the attack profile fails if any injection attempt gets past the detector. CI runs lint, type checks, 143 tests and an end-to-end smoke test (including a short Locust run) that checks telemetry actually reaches each backend and that a test notification is delivered. The same stack also runs on Kubernetes (k3d + Kustomize, Pod Security `restricted`, read-only root filesystems), and CI validates the manifests with kubeconform and deploys them to a real k3d cluster on every PR. Supply chain: actions pinned by SHA, all third-party images pinned by digest, zizmor workflow audits and Dependabot with a 7-day cooldown. Tagged releases publish Trivy-scanned images to GHCR with SPDX SBOMs (syft), signed build provenance and digest-pinned Kubernetes manifests. Next: Terraform on a cloud VM.
