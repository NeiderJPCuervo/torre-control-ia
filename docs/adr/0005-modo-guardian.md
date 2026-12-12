# ADR 0005: Modo guardián, una escalera de modelos

- **Estado:** aceptada
- **Fecha:** 2026-12-11

## Contexto

- Con Claude, cada respuesta cuesta dinero y depende de un servicio externo. El tope de gasto diario ya frena el gasto, pero es todo o nada: con 1 USD de tope, Opus lo gasta en unos cientos de respuestas y desde ahí todo sale del simulado.
- Si Anthropic responde 529 (sobrecarga) o la llave deja de servir, el agente devuelve 503 en cada solicitud y quema el error budget, aunque haya un modelo más barato o local que podría responder.
- La alerta de tasa de error avisa a una persona, pero esa persona puede tardar horas en llegar.

## Decisión

- **Una escalera de proveedores**, del mejor al más barato, en `agente/app/guardian.py`. Por defecto: `CLAUDE_MODELO`, `claude-haiku-5-5` y el simulado. `GUARDIAN_CADENA` permite otra (por ejemplo con Ollama).
- **El escalón se decide antes de cada solicitud** y no cambia a mitad del bucle: los bloques de razonamiento de un modelo no sirven en otro.
- **Presupuesto:** al 80 % de `TOPE_DIARIO_USD` baja un escalón (si el siguiente es de pago); al 100 %, al primer escalón gratis. A medianoche (hora de Colombia) vuelve al principal.
- **SLO, como un cortacircuitos:** con al menos 10 de las últimas 20 solicitudes del escalón actual, si fallan más del 25 % o el p95 pasa 3 s, baja un escalón. Tras 5 min vuelve a probar el de arriba. Los umbrales se configuran con `GUARDIAN_MAX_ERRORES`, `GUARDIAN_LATENCIA_S` y `GUARDIAN_ENFRIAMIENTO_S`.
- **Observabilidad de cada cambio:** log `evento=guardian_cambio` con el motivo, gauge `agente.guardian.nivel` con el modelo como etiqueta, atributo `agente.guardian.nivel` en el span `invoke_agent` y la alerta `torre-guardian-degradado` (advertencia), que llega a Telegram.
- **Con el simulado u Ollama solos no hay escalera.** Ollama en CPU no cumple el SLO de latencia ([ADR 0003](0003-ollama-modelo-local.md)) y el guardián lo cambiaría enseguida.

## Alternativas descartadas

- **Reintentar en otro modelo dentro de la misma solicitud.** Duplica la latencia justo cuando el sistema está mal y complica el costo. Para los rechazos de seguridad ya existe `fallbacks="default"` del lado de Anthropic.
- **Decidir con las métricas de Prometheus.** El agente dependería de la observabilidad para funcionar: si Prometheus se cae, el agente no sabría qué hacer. El guardián decide con lo que ve el proceso, y las métricas solo cuentan lo que hizo.
- **Usar el mismo umbral que la alerta (1 % de errores).** Bajar de modelo empeora las respuestas; solo vale ante una emergencia.

## Consecuencias

- Una caída de Anthropic pasa de "503 hasta que alguien despierte" a unas 10 solicitudes con error y luego respuestas más simples, con aviso a Telegram.
- El presupuesto rinde más: el último 20 % lo gasta Haiku.
- Si Opus no cumple los 3 s con el tráfico real, el guardián lo bajará cada vez que lo pruebe. Es una señal para decidir a conciencia: cambiar de modelo principal o subir `GUARDIAN_LATENCIA_S` (y anotar que se cambió un SLO).
- Con varias réplicas (fase 3), cada una decide por su cuenta. Ahí el estado tendría que ser compartido.
