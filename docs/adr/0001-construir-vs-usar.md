# ADR 0001: construir la plataforma en vez de usar Langfuse o similares

- **Estado:** aceptada
- **Fecha:** 2026-12-09

## Contexto

Ya existen herramientas para observar aplicaciones con LLM:

| Herramienta | Qué es | Fuerte en |
|---|---|---|
| Langfuse | Código abierto, autoalojable o en la nube | Trazas de prompts, costos, evaluaciones, gestión de prompts |
| Arize Phoenix | Código abierto | Trazas y evaluación de agentes y RAG |
| Grafana Cloud (observabilidad de IA) | Servicio gestionado sobre OpenTelemetry | Unir métricas, logs y trazas de IA con el resto de la infraestructura |

Este proyecto es de portafolio y de la materia de DevOps. La pregunta que hará un entrevistador: *"¿por qué no usaste Langfuse?"*.

## Decisión

Construir y operar la cadena completa con piezas estándar (OpenTelemetry, Prometheus, Tempo, Loki, Grafana) y **no** competir con esas herramientas.

## Por qué

1. **El objetivo es aprender a operar**, no solo a mirar: desplegar el collector, decidir la retención, escribir SLO y alertas, empaquetar en Kubernetes y crear la infraestructura con Terraform. Langfuse resuelve "ver qué hace mi LLM"; el trabajo de DevOps es que todo eso esté arriba, sea barato y avise cuando falla.
2. **Estándar abierto, sin encierro**: el agente emite datos con las convenciones `gen_ai.*` de OpenTelemetry. Mandar las mismas trazas a Langfuse o a Grafana Cloud es cambiar `OTEL_EXPORTER_OTLP_ENDPOINT` y sus credenciales, no el código.
3. **Recursos**: Langfuse autoalojado necesita Postgres, ClickHouse, Redis y almacenamiento de objetos; no cabe en un portátil de 5,6 GB junto a todo lo demás.

## Consecuencias

- Hay que mantener dashboards y alertas propias (están como código en `observabilidad/`).
- Faltan funciones que Langfuse trae hechas (gestión de prompts, anotación humana). Si un equipo real las necesita, lo sensato es usar Langfuse **junto** a esta plataforma, no reconstruirlas.
- Respuesta corta para la entrevista: *"Lo construí para aprender a operar toda la cadena. Como usé OpenTelemetry, puedo mandar las mismas trazas a Langfuse o a Grafana Cloud cambiando una variable de entorno. En una empresa evaluaría primero si una de esas herramientas ya resuelve el problema."*
