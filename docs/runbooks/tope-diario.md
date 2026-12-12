# Runbook: Tope de gasto diario superado

- **Regla:** `torre-tope-diario` (severidad crítica)
- **Condición:** el gasto real del día en el proveedor de pago llegó a `TOPE_DIARIO_USD` (por defecto 1 USD). Se dispara en la siguiente evaluación, sin espera.
- **Panel:** Costos (FinOps) → fila "Tope diario".

## Qué significa

El freno de mano ya actuó: desde ahora el agente responde con el **proveedor simulado** hasta la medianoche (hora de Colombia), y al día siguiente vuelve solo al modelo de pago. Los usuarios siguen recibiendo respuesta, pero de plantillas, no de Claude.

Antes de llegar aquí, al 80 % del tope, el [modo guardián](guardian-degradado.md) ya había pasado de Opus a Haiku para estirar el presupuesto. Por eso suele llegar primero la alerta `torre-guardian-degradado` y después esta.

No es una proyección como `torre-gasto-proyectado`: el dinero ya se gastó. Por eso es crítica.

Con el proveedor simulado o con Ollama nunca se dispara: el simulado no gasta dinero real y Ollama cuesta 0 USD por token.

## Diagnóstico

1. **¿Cuánto y desde cuándo?** `curl -s http://127.0.0.1:8010/salud` muestra `tope.gasto_hoy_usd`, `tope.limite_usd` y quién responde ahora (`guardian.responde`).
2. **¿Por qué se gastó tanto?** Sigue el runbook de [gasto proyectado](gasto-proyectado.md): ¿más tráfico, conversaciones más largas, más razonamiento (`claude.razonamiento_tokens` en las trazas) o la caché sin aciertos (`gen_ai.usage.cache_read.input_tokens` en 0)?
3. **¿Fue una prueba de carga?** `make trafico` con Claude gasta de verdad. En Locust, ~35 solicitudes por minuto a ~0,004 USD cada una son unos 8 USD por hora.
4. **En los logs:** en Loki, `{service_name="agente-ferreteria"} | evento="tope_superado"` muestra el momento exacto.

## Mitigación

- **Si fue una prueba o un abuso:** no hagas nada. El tope cumplió su trabajo y mañana vuelve solo.
- **Si el gasto era legítimo y lo necesitas hoy:** sube el tope a conciencia y recrea el agente:

  ```bash
  TOPE_DIARIO_USD=3 make claude
  ```

- **Si quieres volver al simulado ya:** `make calma`.
- **Para gastar menos mañana:** un modelo más barato (`CLAUDE_MODELO=claude-haiku-5-5`), menos razonamiento (`CLAUDE_ESFUERZO=low`) o menos pasos (`MAX_PASOS`).

## Cómo probarla

```bash
TOPE_DIARIO_USD=0.01 make claude
SEGUNDOS=60 make trafico
```

Con 0,01 USD bastan dos o tres respuestas de Opus y unas cuantas de Haiku. `/salud` pasa a `"superado": true`, la alerta llega a Telegram en el siguiente minuto y las respuestas siguientes salen del simulado.

## Límites conocidos

- **El tope se revisa antes de cada solicitud.** Una solicitud que ya empezó termina con el mismo modelo, así que el gasto puede pasar el tope por lo que cuesten las solicitudes en curso.
- **El gasto vive en un volumen** (`gasto-agente`). `make calma`, `make claude` o un reinicio no lo borran; `docker compose down -v` sí.
- **Una sola réplica.** Con varias (fase 3, Kubernetes) cada una llevaría su propia cuenta. Ahí el gasto tendría que salir de un lugar compartido, como Redis o la métrica en Prometheus.
- **Es una estimación con los precios de `agente/costos.toml`.** La factura real está en la consola de Anthropic: ponle también allí un límite de gasto a la cuenta.
