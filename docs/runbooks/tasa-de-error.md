# Runbook: Tasa de error alta

- **Regla:** `torre-tasa-error` (severidad crítica)
- **Condición:** más del 5 % de las solicitudes a `/chat` terminan en error (HTTP 503). Se mide sobre los últimos 5 min y debe sostenerse 5 min.
- **Panel:** Visión general → "Tasa de error" y "Solicitudes por resultado".

## Qué significa

El agente no pudo responder a una de cada veinte personas o más. Es un síntoma que ve el usuario y consume el error budget del SLO de disponibilidad (99 %): a este ritmo, el presupuesto del mes se acaba en unos días.

Las solicitudes bloqueadas por prompt injection **no** cuentan como error: bloquearlas es lo correcto.

## Diagnóstico

1. **¿Falla una herramienta o el modelo?** En el panel "Llamadas a herramientas", o en Prometheus:

   ```promql
   sum by (gen_ai_tool_name) (rate(agente_herramienta_llamadas_total{estado="error"}[5m]))
   ```

   Si una herramienta concentra los errores, el problema está en ella o en la base de datos.

2. **Lee los logs de error.** En Grafana → Explore → Loki:

   ```logql
   {service_name="agente-ferreteria"} | severity_text="ERROR"
   ```

   - "Falló la herramienta X" apunta a esa herramienta.
   - Una línea "chat error en …" sin un "Falló la herramienta" con el mismo `trace_id` apunta al modelo (proveedor caído o con error).

3. **Abre una traza fallida.** Cada log trae `trace_id`: haz clic y verás en qué span se rompió (en rojo). También puedes buscarlas en Explore → Tempo:

   ```traceql
   { resource.service.name = "agente-ferreteria" && status = error }
   ```

4. **¿Cambió algo?** Revisa el último despliegue o cambio de configuración, sobre todo `PROVEEDOR`, el modelo y las variables `FALLA_*`.

## Mitigación

- **En este laboratorio:** `make calma` quita la inyección de fallas.
- **En producción:**
  - Si una herramienta falla, desactívala o devuelve una respuesta degradada ("no puedo consultar el stock ahora").
  - Si falla el proveedor del modelo, cambia a otro modelo o proveedor de respaldo.
  - Si empezó con un despliegue, revierte.

## Cómo probarla

```bash
make caos && SEGUNDOS=600 make trafico
```

Con 30 % de fallas en herramientas, cerca del 14 % de las solicitudes termina en error. La alerta pasa a *Pending* en un par de minutos y a *Firing* 5 min después.

## Límites conocidos

- Con poco tráfico, pocos errores ya son un porcentaje alto. Si hay falsos positivos de madrugada, se puede exigir un mínimo de solicitudes: `... and sum(rate(agente_solicitudes_total[5m])) > 0.1`.
- **Si el agente se cae del todo, esta alerta no suena**: sin datos queda en OK. Para eso está [telemetria-ausente.md](telemetria-ausente.md).
- Un umbral fijo no dice cuánto del error budget se gasta. Las alertas de [burn rate](burn-rate.md) cubren eso; esta regla se mantiene para comparar.
