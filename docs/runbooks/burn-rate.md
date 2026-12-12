# Runbook: Error budget quemándose (burn rate)

Dos reglas comparten este runbook:

| Regla | Severidad | Condición | A este ritmo, el budget del mes se acaba en |
|---|---|---|---|
| `torre-burn-rapido` | crítica | burn > 14,4 en la última hora **y** en los últimos 5 min, sostenido 2 min | menos de 2 días |
| `torre-burn-lento` | advertencia | burn > 6 en las últimas 6 h **y** en los últimos 30 min, sostenido 15 min | unos 5 días |

- **Panel:** Visión general → "Tasa de error".

## Qué significa

El SLO de disponibilidad es 99 %: en 30 días, como mucho el 1 % de las solicitudes puede terminar en error. Ese 1 % es el **error budget**.

El **burn rate** es la velocidad a la que se gasta el budget, comparada con el ritmo "justo":

```
burn rate = tasa de error / 0,01
```

| Burn rate | Tasa de error | El budget de 30 días dura |
|---|---|---|
| 1 | 1 % | 30 días (justo a tiempo) |
| 6 | 6 % | 5 días |
| 14,4 | 14,4 % | 2 días (en 1 h se gasta el 2 % del budget del mes) |
| 100 | 100 % | 7 h 12 min |

- **Burn rápido (crítica):** algo está roto ahora. Atiéndela de inmediato, como un incidente.
- **Burn lento (advertencia):** un problema moderado que lleva horas. No hace falta despertar a nadie, pero hay que revisarlo hoy: en unos días no queda budget.

Las dos ventanas existen por una razón. La larga (1 h o 6 h) evita disparar por un pico de un par de minutos. La corta (5 min o 30 min) confirma que el problema **sigue ocurriendo** y hace que la alerta se resuelva poco después de arreglarlo.

## Diagnóstico

1. **Las causas son las mismas que en una tasa de error alta.** Sigue los pasos de [tasa-de-error.md](tasa-de-error.md): qué herramienta falla, logs de error, una traza fallida y cambios recientes.

2. **¿Cuánto budget queda?** En Grafana → Explore → Prometheus. La retención de este laboratorio puede ser menor a 30 días: usa la ventana que haya.

   ```promql
   1 - (
     sum(increase(agente_solicitudes_total{service_name="agente-ferreteria",resultado="error"}[30d]))
     / sum(increase(agente_solicitudes_total{service_name="agente-ferreteria"}[30d]))
   ) / 0.01
   ```

   `1` es el budget intacto. `0` es el budget agotado. Un número negativo indica que ya se incumplió el SLO del mes.

3. **¿Desde cuándo?** El panel *Burn rate* del dashboard **Guardián y SLO** (al que enlaza la alerta) grafica las ventanas de 5 min, 1 h y 6 h con los umbrales 6 y 14,4 punteados. La anotación *Game day* marca cada reinicio del agente con sus fallas. La consulta de la ventana corta, por si la quieres en Explore:

   ```promql
   (sum(rate(agente_solicitudes_total{service_name="agente-ferreteria",resultado="error"}[5m])) or vector(0))
   / sum(rate(agente_solicitudes_total{service_name="agente-ferreteria"}[5m])) / 0.01
   ```

## Mitigación

- **En este laboratorio:** `make calma`.
- **En producción:** igual que con la tasa de error. Revierte el último cambio, desactiva la herramienta que falla o cambia de proveedor del modelo.
- **Si el budget se agotó:** la práctica habitual es congelar los despliegues de funciones nuevas hasta recuperarlo y dedicar ese tiempo a confiabilidad. Esa política se acuerda **antes** del incidente, entre producto e ingeniería.

## Cómo probarla

```bash
FALLA_LLM=0.2 FALLA_HERRAMIENTA=0.3 docker compose up -d --wait agente
SEGUNDOS=480 make trafico
make alertas
make calma
```

Con esas fallas, cerca de un tercio de las solicitudes termina en error, con un burn rate cercano a 38. Esto se midió en diciembre de 2026:

| Momento | Qué pasó |
|---|---|
| 0 min | Fallas activadas |
| 5 min | Aviso de **burn rápido**: 20,2 en 1 h y 38,3 en 5 min. Un minuto antes que "Tasa de error alta" |
| 8 min | `make calma` |
| 15 min | Aviso de **burn lento**: 14,7 en 6 h y 37,6 en 30 min |
| 15 min | Resuelta la de burn rápido, 7 min después de la calma: 5 min de ventana más el `group_interval` |

El burn lento sonó por lo poco que se usa el laboratorio. En las 6 h previas casi no hubo tráfico, así que 8 min de fallas dominan la ventana. Después de `make calma` no llegan solicitudes sanas que diluyan los errores, y la ventana de 30 min los sigue viendo hasta que salen de ella, unos 30 min después. Con tráfico constante, 8 min de fallas no moverían la tasa de 6 h por encima del 6 %.

## Límites conocidos

- **Poco tráfico:** con 10 solicitudes por hora, un solo error da un burn de 10. Con tráfico bajo se suele exigir un mínimo de solicitudes, o se alerta sobre el número de errores en lugar del porcentaje.
- **Esta regla y "Tasa de error alta" se solapan.** En un equipo real, la regla fija de 5 % se retiraría a favor de estas dos. Aquí las dos conviven para comparar las ideas (ver `docs/aprendizaje.md`).
- Si el agente se cae, no hay solicitudes ni burn rate: la que avisa es [telemetria-ausente.md](telemetria-ausente.md).
