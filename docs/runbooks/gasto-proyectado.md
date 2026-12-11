# Runbook: Gasto mensual proyectado alto

- **Regla:** `torre-gasto-proyectado` (severidad advertencia)
- **Condición:** si el ritmo de gasto de la última hora siguiera así un mes, superaría 50 USD. Debe sostenerse 10 min.
- **Panel:** Costos (FinOps) → "Proyección mensual" y "Costo por hora (al ritmo actual)".

## Qué significa

Es una alerta de FinOps: avisa **antes** de que llegue la factura. No dice que ya gastaste 50 USD, sino que vas camino a gastarlos.

Con el proveedor simulado no se gasta dinero real. Los precios de `agente/costos.toml` son los de referencia (Opus), así que la alerta muestra lo que costaría ese tráfico con un modelo real. Con el generador de tráfico (unas 35 solicitudes por minuto), la proyección pasa de 1.500 USD al mes: por eso esta alerta se dispara en cualquier prueba de más de unos 3 minutos.

## Diagnóstico

1. **¿Más tráfico o más caro por solicitud?** Compara "Solicitudes/min" (Visión general) con "Costo por solicitud" (Costos).
   - Si sube el tráfico con el mismo costo por solicitud, es más uso, legítimo o no.
   - Si sube el costo por solicitud, algo cambió en cada conversación.
2. **¿Qué modelo gasta?** Panel "Costo por hora", o:

   ```promql
   sum by (gen_ai_response_model) (rate(agente_costo_usd_total[1h])) * 3600 * 24 * 30
   ```

   Un cambio de configuración a un modelo más caro se ve aquí de inmediato.
3. **¿Creció el contexto?** Panel "Tokens de entrada por llamada al modelo". Cada paso del agente reenvía toda la conversación: más pasos o conversaciones más largas multiplican los tokens.
4. **¿Es un abuso?** Muchas solicitudes de pocos clientes, o un pico de intentos de injection en el panel de seguridad. Los ataques bloqueados no llaman al modelo, pero los que pasan sí cuestan.

## Mitigación

- **Si es legítimo y el presupuesto no alcanza:**
  - Usa un modelo más barato para las consultas simples (Haiku cuesta 40 veces menos que Opus por token).
  - Activa prompt caching para el system prompt y las herramientas.
  - Limita `MAX_PASOS`.
- **Si es abuso:** limita las solicitudes por usuario (rate limiting) y revisa el detector de injection.
- **Freno de mano:** el tope de gasto diario (`TOPE_DIARIO_USD`) cambia al simulado cuando se pasa el límite. Ver [tope-diario.md](tope-diario.md).

## Cómo probarla

```bash
SEGUNDOS=300 make trafico
```

Con el tráfico de prueba basta. La alerta pasa a *Firing* unos 10 min después de empezar.

## Límites conocidos

- **Por qué ventana de 1 h:** con 1 min, un pico de 30 s se proyectaría a todo el mes y la alerta saltaría por cualquier ráfaga. El precio es que, cuando el tráfico baja, la alerta tarda hasta una hora en resolverse.
- `rate()` divide por el tiempo que realmente cubren las muestras. Si el agente se reinició hace 10 min, "la última hora" son en realidad 10 min, y la proyección sale más alta.
- Para un presupuesto de verdad, conviene además una alerta sobre el gasto acumulado del día o del mes (`increase(...[1d])`), que no depende de proyecciones.
