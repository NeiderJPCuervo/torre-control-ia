# Arquitectura

## Fase 1 (local, Docker Compose)

```mermaid
flowchart LR
    U[Clientes / generador de tráfico] -->|POST /chat| A
    subgraph A[agente · FastAPI]
        direction TB
        S[Detector de injection] --> L[Bucle del agente]
        L --> P[Proveedor LLM<br/>simulado · ollama · claude]
        L --> H[Herramientas<br/>SQLite ferretería]
    end
    A -->|OTLP HTTP :4318<br/>trazas · métricas · logs| C
    subgraph O[observabilidad · grafana/otel-lgtm]
        C[OTel Collector] --> PR[Prometheus<br/>métricas]
        C --> T[Tempo<br/>trazas]
        C --> LK[Loki<br/>logs]
        PR & T & LK --> G[Grafana<br/>dashboards y alertas como código]
    end
    PR -.->|/metrics pull, fase 3| A
    LK -->|eventos evento=respuesta| E[evaluador<br/>revisiones de calidad]
    E -->|OTLP: métricas y logs| C
    G -->|webhook| R[receptor-alertas<br/>pruebas y CI]
    G -.->|si está activo| TG[Telegram]
```

## Una solicitud, paso a paso

1. `POST /chat` llega a FastAPI. La instrumentación automática abre el span `POST /chat`.
2. El agente abre `invoke_agent asistente-ferreteria` y revisa el mensaje con las reglas de `seguridad.py`. Si es un intento de prompt injection, responde sin llamar al modelo y suma `agente.injection.detectado`.
3. Si la solicitud trae un `conversacion_id` conocido, el agente antepone los últimos turnos de esa conversación (`memoria.py`).
4. Bucle (máximo `MAX_PASOS`):
   - `chat simulado` (span CLIENT): llamada al modelo. Registra tokens, duración y costo.
   - Si el modelo pide herramientas: `execute_tool <nombre>` por cada una. Los errores de negocio (sin stock) vuelven al modelo como resultado; las fallas técnicas marcan el span en rojo.
5. Al terminar se registra la solicitud (`agente.solicitudes`, `agente.solicitud.duracion`) y un log con `trace_id`, tokens y costo.
6. Si la captura de contenido está activa, el agente deja además un log `evento="respuesta"` con el mensaje, la respuesta y lo que devolvió cada herramienta.
7. Cada minuto el evaluador lee esos eventos en Loki, les pasa tres revisiones (fuente, cifras fieles a las herramientas, sin datos internos) y publica `evaluador.respuestas`, `evaluador.revisiones` y `evaluador.bloqueos`. Cada respuesta reprobada deja un log enlazado a la traza original.

## Señales y nombres

| Señal | Nombre en Prometheus | Para qué |
|---|---|---|
| Solicitudes | `agente_solicitudes_total{resultado}` | Tráfico, errores, SLO de disponibilidad |
| Duración de punta a punta | `agente_solicitud_duracion_seconds_*` | Latencia p95, SLO de latencia |
| Tokens | `gen_ai_client_token_usage_*{gen_ai_token_type}` | Consumo, tamaño del contexto |
| Duración por llamada al modelo | `gen_ai_client_operation_duration_seconds_*` | ¿El lento es el modelo o las herramientas? |
| Costo | `agente_costo_usd_total{gen_ai_response_model}` | FinOps |
| Herramientas | `agente_herramienta_llamadas_total{gen_ai_tool_name,estado}` | Fallas por herramienta |
| Injection | `agente_injection_detectado_total{regla}` | Seguridad |
| Pasos | `agente_pasos_*` | Complejidad de cada respuesta |

Los nombres con `gen_ai.*` siguen las convenciones semánticas de GenAI de OpenTelemetry. Prometheus cambia los puntos por guiones bajos y agrega la unidad (`_seconds`) y `_total` a los contadores.

## SLO (objetivos de nivel de servicio)

| SLO | Objetivo | Consulta (resumen) |
|---|---|---|
| Disponibilidad | ≥ 99 % de solicitudes sin error | `1 - errores / total` |
| Latencia | ≥ 95 % de solicitudes en menos de 3 s | `bucket{le="3"} / count` |
| Calidad | ≥ 90 % de respuestas aprobadas por el evaluador | `evaluador_respuestas_total{veredicto="aprobada"} / total` |

## Alertas

Grafana evalúa cada minuto nueve reglas sobre Prometheus: tasa de error, latencia p95, gasto mensual proyectado, tope de gasto diario superado, modelo degradado por el guardián, telemetría ausente (el latido `agente_activo`), dos de burn rate del SLO de disponibilidad (rápido: 1 h y 5 min; lento: 6 h y 30 min) y la de calidad de respuestas (evaluador). Cuando una se cumple durante su `for`, la política de notificación la agrupa por regla y la envía al contact point `torre-alertas`. Ese contact point tiene el receptor local siempre y Telegram si lo activas. Las reglas, el contact point, la política y las plantillas están en `observabilidad/grafana/alertas/`, y cada alerta enlaza su runbook en `docs/runbooks/`.

## Fases siguientes

- **Fase 3:** los cinco componentes de `otel-lgtm` se separan en Kubernetes (k3d) con Kustomize; Prometheus también hace pull de `/metrics`.
- **Fase 4:** Terraform crea una VM en la nube con k3s y GitHub Actions despliega.
