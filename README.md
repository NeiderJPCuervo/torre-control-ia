# Torre de Control IA

Plataforma para **observar y operar agentes de IA en producción**: trazas de cada conversación, latencia, errores, tokens, **costo en dólares**, intentos de prompt injection y SLO. Todo con estándares abiertos (OpenTelemetry) y desplegable con un comando.

El agente de ejemplo es el asistente de una ferretería de Medellín: consulta precios y stock, crea pedidos y responde por políticas de la tienda usando herramientas sobre SQLite.

> **Por qué:** en 2026 monitorear sistemas de IA es el uso principal de los equipos SRE, y en Colombia solo 1 de cada 5 proyectos de IA llega a producción. El cuello de botella no es el modelo: es operarlo.

## Arranque rápido

Requiere Docker con Compose (unos 1,5 GB de RAM libres).

```bash
docker compose up -d --build --wait
docker compose --profile trafico run --rm trafico     # 2 minutos de tráfico simulado
```

| Qué | Dónde |
|---|---|
| API del agente (Swagger) | http://127.0.0.1:8010/docs |
| Grafana | http://127.0.0.1:3000 → Dashboards → *Torre de Control IA* |
| Prometheus | http://127.0.0.1:9090 |

Pregúntale algo:

```bash
curl -s -X POST http://127.0.0.1:8010/chat -H 'Content-Type: application/json' \
  -d '{"mensaje": "¿Hay taladro percutor?"}'
```

La respuesta incluye las herramientas usadas, los tokens, el costo y el `trace_id`, que puedes buscar en Grafana → Explore → Tempo.

Practica caos y mira cómo reaccionan los dashboards:

```bash
make caos     # 30 % de fallas en herramientas y 5 % en el modelo
make calma
```

`make` sin argumentos lista todos los atajos.

## Arquitectura

```
tráfico ──> agente (FastAPI) ──OTLP──> OTel Collector ──> Prometheus · Tempo · Loki ──> Grafana
               │ proveedor: simulado | ollama* | claude*
               └ herramientas: SQLite              * fase 2
```

Detalle en [docs/arquitectura.md](docs/arquitectura.md). Decisiones en [docs/adr/](docs/adr/).

- **LLM simulado por defecto** ([ADR 0002](docs/adr/0002-llm-simulado-por-defecto.md)): se comporta como un modelo real para la plataforma (pasos, latencia con colas lentas, tokens que crecen), pero no cuesta dinero ni RAM.
- **¿Por qué no Langfuse?** ([ADR 0001](docs/adr/0001-construir-vs-usar.md)): el objetivo es aprender a operar toda la cadena; como todo es OpenTelemetry, las mismas trazas se pueden mandar a Langfuse o a Grafana Cloud cambiando variables de entorno.

## Desarrollo

```bash
make venv        # entorno virtual con dependencias de desarrollo
make pruebas     # ruff + 40 pruebas (lo mismo que el CI)
make humo        # prueba de punta a punta con el stack arriba
make dashboards  # regenera los dashboards desde observabilidad/grafana/generar.py
```

| Variable | Por defecto | Para qué |
|---|---|---|
| `PROVEEDOR` | `simulado` | Modelo a usar |
| `FALLA_HERRAMIENTA`, `FALLA_LLM` | `0` | Probabilidad de falla inyectada (0 a 1) |
| `LATENCIA_FACTOR` | `1` | Multiplica la latencia simulada |
| `MAX_PASOS` | `5` | Máximo de llamadas al modelo por solicitud |
| `AGENTE_PUERTO` | `8010` | Puerto del agente en tu equipo |

## Estado

Fase 1 de 4 terminada. Siguientes pasos en la [hoja de ruta](docs/hoja-de-ruta.md): alertas y runbooks, evaluador de calidad, Ollama y Claude, Kubernetes, Terraform y la nube.

---

## English summary

**AI Control Tower** is an observability and operations platform for AI agents. A demo hardware-store agent (FastAPI, tool calling over SQLite) emits OpenTelemetry traces, metrics and logs following the GenAI semantic conventions. These go to an OTel Collector → Prometheus, Tempo and Loki → Grafana, with dashboards defined as code: golden signals, SLOs, per-conversation traces, token usage, USD cost and blocked prompt-injection attempts. A simulated LLM provider is the default, so the whole stack runs on a 6 GB laptop and in CI at no cost; Ollama and Claude providers are on the roadmap. CI runs lint, 40 tests and an end-to-end smoke test that checks telemetry actually reaches each backend. Next: alerting and runbooks, Kubernetes (k3d + Kustomize), supply-chain checks (Trivy, SBOM) and Terraform on a cloud VM.
