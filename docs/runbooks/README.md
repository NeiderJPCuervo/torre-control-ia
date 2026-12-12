# Runbooks

Un runbook por alerta. Cada notificación trae el enlace al suyo (`runbook_url`), para que quien la reciba a las 3 a. m. sepa qué mirar sin pensar desde cero.

| Alerta | Severidad | Se dispara cuando | Runbook |
|---|---|---|---|
| Tasa de error alta | crítica | errores > 5 % de las solicitudes (ventana de 5 min), durante 5 min | [tasa-de-error.md](tasa-de-error.md) |
| Latencia p95 alta | advertencia | p95 > 3 s (ventana de 5 min), durante 10 min | [latencia-p95.md](latencia-p95.md) |
| Gasto mensual proyectado alto | advertencia | el ritmo de gasto de la última hora proyecta > 50 USD al mes, durante 10 min | [gasto-proyectado.md](gasto-proyectado.md) |
| Tope de gasto diario superado | crítica | el gasto real del día llega a `TOPE_DIARIO_USD`; el agente ya pasó al simulado | [tope-diario.md](tope-diario.md) |
| Modelo degradado por el guardián | advertencia | el agente no responde con su modelo principal (bajó por presupuesto o SLO), durante 1 min | [guardian-degradado.md](guardian-degradado.md) |
| Agente sin telemetría | crítica | el agente no envía su latido en 1 min, durante 2 min | [telemetria-ausente.md](telemetria-ausente.md) |
| Error budget quemándose rápido | crítica | burn rate > 14,4 en 1 h y en 5 min, durante 2 min | [burn-rate.md](burn-rate.md) |
| Error budget quemándose lento | advertencia | burn rate > 6 en 6 h y en 30 min, durante 15 min | [burn-rate.md](burn-rate.md) |
| Calidad de respuestas baja | advertencia | menos del 90 % de respuestas aprobadas por el evaluador (ventana de 15 min), durante 10 min | [calidad.md](calidad.md) |

Las reglas están en [`observabilidad/grafana/alertas/reglas.yaml`](../../observabilidad/grafana/alertas/reglas.yaml).

## Qué hacer con cualquier alerta

1. **Confirma que es real.** Abre el panel enlazado (la alerta lo marca en el dashboard) y corre `make alertas`. Con muy poco tráfico, dos errores ya son un porcentaje alto.
2. **Mide el impacto.** ¿Cuántos usuarios y desde cuándo? Mira "Solicitudes por resultado" en el dashboard Visión general.
3. **Mitiga primero, investiga después.** Lo primero es que el usuario deje de sufrir: revertir el último cambio, apagar la herramienta que falla o cambiar de modelo. La causa raíz se busca con calma.
4. **Silencia mientras trabajas.** En Grafana: Alerting → Silences → New silence, con `alertname` y una duración corta. Así no te llega el mismo aviso cada hora.
5. **Cierra el ciclo.** Si la alerta fue real y consumió parte del error budget, escribe un postmortem sin culpables: qué pasó, cómo se detectó, qué se cambia para que no vuelva.
6. **Si la alerta no sirvió**, porque fue un falso positivo o llegó tarde, ajusta la regla y deja anotado por qué en el commit. Una alerta que nadie atiende es peor que no tener alerta.

## Probar las alertas en local

```bash
make caos          # 30 % de fallas en herramientas y 5 % en el modelo
make lento         # el agente responde 3 veces más lento
make degradar      # el 30 % de las respuestas sale mal (alerta de calidad)
SEGUNDOS=900 make trafico
make alertas       # estado de cada regla y notificaciones recibidas
make calma         # quita todo; las alertas se resuelven solas
```

Para la del guardián, sin gastar: `ANTHROPIC_API_KEY= PROVEEDOR=claude docker compose up -d --wait agente` y 1 min de tráfico (ver [su runbook](guardian-degradado.md)).

Para la alerta de telemetría ausente: `docker compose stop agente` y, al terminar, `docker compose start agente`.

Para el burn rate rápido hacen falta más errores que con `make caos`: `FALLA_LLM=0.2 FALLA_HERRAMIENTA=0.3 docker compose up -d --wait agente` y 8 min de tráfico.

`make caos` y `make lento` se reemplazan entre sí. Para tener fallas y lentitud a la vez:

```bash
FALLA_HERRAMIENTA=0.3 FALLA_LLM=0.05 LATENCIA_FACTOR=3 docker compose up -d --wait agente
```
