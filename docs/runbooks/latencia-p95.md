# Runbook: Latencia p95 alta

- **Regla:** `torre-latencia-p95` (severidad advertencia)
- **Condición:** el percentil 95 de la duración de `/chat` supera 3 s. Se mide sobre los últimos 5 min y debe sostenerse 10 min.
- **Panel:** Visión general → "Latencia p95", "Latencia de punta a punta" y "Latencia del modelo y pasos".

## Qué significa

Al menos 1 de cada 20 personas espera más de 3 s por la respuesta. Viola el SLO de latencia (95 % de las solicitudes en menos de 3 s). No es un error, pero se siente: la gente abandona.

## Diagnóstico

1. **¿El lento es el modelo, las herramientas o hay más pasos?** Compara en Prometheus:

   ```promql
   # p95 de cada llamada al modelo
   histogram_quantile(0.95, sum by (le) (rate(gen_ai_client_operation_duration_seconds_bucket[5m])))
   # p95 de cada herramienta
   histogram_quantile(0.95, sum by (le, gen_ai_tool_name) (rate(agente_herramienta_duracion_seconds_bucket[5m])))
   # pasos promedio por solicitud: más pasos, más llamadas al modelo
   sum(rate(agente_pasos_sum[5m])) / sum(rate(agente_pasos_count[5m]))
   ```

2. **Mira una solicitud lenta por dentro.** En Grafana → Explore → Tempo, con TraceQL:

   ```traceql
   { resource.service.name = "agente-ferreteria" && duration > 3s }
   ```

   La vista de cascada muestra qué span ocupa el tiempo: los `chat ...` son el modelo y los `execute_tool ...` son las herramientas.

3. **¿Subió el tráfico?** Si "Solicitudes/min" creció mucho, puede ser falta de capacidad (CPU del contenedor o límites de la API del proveedor).

## Mitigación

- **En este laboratorio:** `make calma`.
- **En producción:**
  - Si el lento es el modelo, usa uno más rápido (por ejemplo Haiku en vez de Opus) o baja el `effort`, activa streaming para que el usuario vea texto antes y usa prompt caching.
  - Si son los pasos, baja `MAX_PASOS` o mejora las descripciones de las herramientas para que el modelo acierte antes.
  - Si es una herramienta, revisa su consulta (índices en SQLite) o ponle timeout.
  - Si es el tráfico, escala horizontalmente (fase 3: más réplicas en Kubernetes).

## Cómo probarla

```bash
make lento && SEGUNDOS=900 make trafico
```

Con `LATENCIA_FACTOR=3`, el p95 pasa de unos 1,5 s a unos 4 s. En la prueba, la alerta llegó a *Firing* 10,4 min después de empezar la lentitud: menos de 1 min para que la ventana de 5 min cruce los 3 s, más los 10 min de `for`.

## Límites conocidos

- El percentil se calcula con los buckets del histograma (… 1,5 / 2 / 3 / 4 / 5 s …, definidos en `agente/app/telemetria.py`). Entre 3 y 4 s el valor es una interpolación, no una medición exacta.
- Sin tráfico, el p95 no existe (NaN) y la regla queda en OK.
