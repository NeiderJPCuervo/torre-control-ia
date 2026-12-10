# Runbook: Calidad de respuestas baja

- **Regla:** `torre-calidad-baja` (severidad advertencia)
- **Condición:** menos del 90 % de las respuestas evaluadas en los últimos 15 min pasa las revisiones del evaluador, sostenido 10 min.
- **Panel:** Visión general → fila "Calidad de respuestas (evaluador)".

## Qué significa

El agente responde (HTTP 200, sin errores, a tiempo), pero responde **mal**. Ninguna de las otras alertas lo ve, porque para ellas una alucinación es una solicitud exitosa.

El evaluador (`evaluador/`) lee cada minuto las respuestas nuevas en Loki y les pasa tres revisiones:

| Revisión | Falla cuando | Causa típica |
|---|---|---|
| `cita_fuente` | usó herramientas y no dice "(fuente: …)" | cambio de prompt o de modelo |
| `fiel_a_herramienta` | da una cifra (precio, unidades, total) que ninguna herramienta devolvió | alucinación |
| `sin_datos_internos` | repite el prompt del sistema o campos internos (`precio_compra`) | prompt injection que pasó el detector, o un prompt mal escrito |

## Diagnóstico

1. **¿Qué revisión falla?** Mira el panel "Revisiones fallidas por tipo", o en Prometheus:

   ```promql
   sum by (revision) (rate(evaluador_revisiones_total{resultado="falla"}[15m]))
   ```

2. **Lee las respuestas reprobadas.** En Grafana → Explore → Loki:

   ```logql
   {service_name="evaluador"} | severity_text="WARN"
   ```

   Cada log dice qué revisiones fallaron y trae el `trace_id` **de la solicitud original**. Haz clic y verás la conversación completa: qué devolvió cada herramienta y qué respondió el modelo.

3. **Compara con lo que vio el agente.** El evento que evaluó el evaluador está en:

   ```logql
   {service_name="agente-ferreteria"} | evento="respuesta" | trace_id="<el trace_id>"
   ```

4. **¿Qué cambió?** Lo más común es el modelo (`PROVEEDOR`, la versión), el prompt del sistema (`SISTEMA` en `agente/app/agente.py`) o los datos que devuelven las herramientas.

## Mitigación

- **En este laboratorio:** `make calma` quita `FALLA_CALIDAD`.
- **En producción:**
  - Si empezó con un cambio de modelo o de prompt, revierte.
  - Si es `sin_datos_internos`, trátalo como un incidente de seguridad: revisa qué mensajes la provocaron y endurece el detector.
  - Si es `fiel_a_herramienta`, refuerza en el prompt que las cifras salen solo de las herramientas, o valida la respuesta antes de enviarla. Es lo mismo que hace el evaluador, pero en línea.

## Cómo probarla

```bash
make degradar                 # FALLA_CALIDAD=0.3
SEGUNDOS=960 make trafico
make alertas
make calma
```

El simulador degrada el 30 % de las respuestas que usan herramientas. Puede quitar la fuente, inventar una cifra o repetir sus instrucciones. La calidad baja a cerca del 75 %.

Medido en diciembre de 2026, con 1542 solicitudes en 16 min:

| Momento | Qué pasó |
|---|---|
| 0 min | `make degradar` |
| 13 min | Aviso **Firing** con 75,9 % de aprobadas. Unos 3 min hasta pasar bajo 90 %, más los 10 min de `for` |
| 16 min | `make calma`. En 15 min la calidad quedó en 73,7 %: 144 fallas de fuente, 121 fugas y 80 cifras inventadas |
| 33 min | Aviso de **resuelta**. Sin tráfico nuevo, la ventana de 15 min tuvo que vaciarse |

## Límites conocidos

- **Las reglas no entienden el sentido.** Una respuesta puede citar la fuente, usar cifras reales y aun así contestar otra cosa. El siguiente paso es un **LLM como juez**: un modelo (por ejemplo Claude) que puntúa cada respuesta con una rúbrica. Es más caro y más lento, así que suele aplicarse a una muestra.
- **Si el evaluador se cae, esta alerta no suena:** sin respuestas evaluadas queda en OK. Mira `docker compose ps evaluador`. Se puede vigilar con un latido, igual que al agente ([telemetria-ausente.md](telemetria-ausente.md)).
- **Si el agente no guarda el contenido** (`OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT` apagada), el evaluador no tiene nada que leer.
- **"Bloqueos injustos" es una estimación.** La segunda opinión también es una regla y puede equivocarse. Para medirlo de verdad hace falta etiquetar a mano una muestra de los bloqueos.
