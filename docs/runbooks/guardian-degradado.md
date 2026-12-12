# Runbook: Modelo degradado por el guardián

- **Regla:** `torre-guardian-degradado` (severidad advertencia)
- **Condición:** el agente lleva 1 min sin responder con su modelo principal: el guardián bajó uno o más escalones.
- **Panel:** Costos (FinOps) → fila "Modo guardián".

## Qué significa

Con Claude, el agente tiene una escalera de modelos, del mejor al más barato. Por defecto:

```
CLAUDE_MODELO (claude-opus-5-5)  →  claude-haiku-5-5  →  simulado
```

El guardián (`agente/app/guardian.py`) baja de escalón por dos motivos:

| Motivo | Cuándo | Cuándo vuelve |
|---|---|---|
| Presupuesto | El gasto del día pasa el 80 % de `TOPE_DIARIO_USD`: baja a Haiku. Al llegar al 100 %: salta al simulado (y se dispara también `torre-tope-diario`) | A medianoche, hora de Colombia |
| SLO | En las últimas 20 solicitudes del escalón actual fallan más del 25 % (`GUARDIAN_MAX_ERRORES`) o el p95 pasa 3 s (`GUARDIAN_LATENCIA_S`) | Tras 5 min (`GUARDIAN_ENFRIAMIENTO_S`) vuelve a probar el escalón de arriba |

Los usuarios siguen recibiendo respuesta, pero de un modelo más simple. Por eso es advertencia y no crítica: el guardián ya mitigó. Tu trabajo es entender por qué.

## Diagnóstico

1. **¿Quién responde y por qué?** `curl -s http://127.0.0.1:8010/salud` muestra `guardian.escalones`, `guardian.responde` y `guardian.motivo`.
2. **La historia de los cambios:** el dashboard **Guardián y SLO** (al que enlaza la alerta) muestra el escalón en el tiempo y, al lado, los logs de cada cambio. En Loki: `{service_name="agente-ferreteria"} | evento="guardian_cambio"`. Cada línea dice de qué modelo a qué modelo y el motivo.
3. **Si el motivo es presupuesto:** sigue el runbook del [tope diario](tope-diario.md). Bajar a Haiku al 80 % es el plan: el gasto rinde 40 veces más.
4. **Si el motivo son errores:** en Tempo, `{ span.gen_ai.provider.name = "anthropic" && status = error }`. El atributo `error.type` y el mensaje dicen si fue 429 (límite de la cuenta), 529 (Anthropic sobrecargado), 401 (llave) o red. Mira también [status.claude.com](https://status.claude.com).
5. **Si el motivo es latencia:** en el dashboard Visión general elige cada modelo en la variable *Modelo* y compara su p95. Opus razona más que Haiku: si con `CLAUDE_ESFUERZO=low` no cumple los 3 s con tu tráfico, el guardián lo va a notar cada vez que vuelva a probarlo.

## Mitigación

- **Casi siempre: nada.** El guardián vuelve solo al escalón de arriba (5 min por SLO, medianoche por presupuesto).
- **Si un modelo no cumple el SLO de latencia de forma permanente:** decide a conciencia. O cambias el modelo principal (`CLAUDE_MODELO=claude-haiku-5-5 make claude`), o aceptas más latencia con ese modelo (`GUARDIAN_LATENCIA_S=6 make claude`; `0` deja de mirar la latencia). Anota la decisión en el commit: estás cambiando un SLO.
- **Si la llave falla (401):** el guardián baja, pero Haiku usa la misma llave y también fallará. Revisa `ANTHROPIC_API_KEY` en `.env`.
- **Para fijar un modelo sin escalera:** `GUARDIAN_CADENA=claude:claude-opus-5-5 make claude`. Sin escalones de respaldo no hay guardián ni tope: úsalo solo para medir.

## Cómo probarla

Gratis, sin llave: Claude sin credencial falla en cada llamada, y eso es justo lo que el guardián vigila.

```bash
ANTHROPIC_API_KEY= PROVEEDOR=claude docker compose up -d --wait agente
SEGUNDOS=60 make trafico
curl -s http://127.0.0.1:8010/salud    # guardian.responde: simulado; motivo: errores
make alertas                           # torre-guardian-degradado en Firing tras ~2 min
make calma
```

Unas 20 solicitudes fallan con 503 (falta la credencial): 10 con Opus, que lo baja a Haiku, y 10 con Haiku, que lo baja al simulado. Desde ahí el error se detiene. Cada 5 min el guardián vuelve a probar el escalón de arriba: verás 10 errores más y otra bajada. `FALLA_LLM` no sirve para esta prueba: inyecta fallas en todos los escalones, también en el simulado.

Con presupuesto y tu llave (gasta unos centavos): `TOPE_DIARIO_USD=0.01 make claude` y un minuto de tráfico. Opus pasa a Haiku, luego al simulado, y llegan las dos alertas.

## Límites conocidos

- **Una solicitud que ya empezó termina con su modelo.** El escalón se decide al empezar.
- **La ventana es de solicitudes, no de tiempo.** Con muy poco tráfico, 20 solicitudes pueden ser de hace horas.
- **Al recuperarse prueba el escalón de arriba con tráfico real.** Si sigue mal, unas 10 solicitudes lo sufren antes de volver a bajar.
- **Una sola réplica.** Con varias (fase 3), cada una decide por su cuenta.
