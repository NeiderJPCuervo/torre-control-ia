# Runbook: Agente sin telemetría

- **Regla:** `torre-telemetria-ausente` (severidad crítica)
- **Condición:** ninguna instancia del agente envió su latido (`agente_activo`) en el último minuto, sostenido 2 min.
- **Panel:** Visión general → "Solicitudes/min".

## Qué significa

Grafana dejó de recibir métricas del agente. Hay dos posibilidades, y la diferencia importa:

1. **El agente está caído.** Los usuarios no reciben respuestas. Es lo más grave.
2. **El agente está vivo pero su telemetría no llega** (collector caído, red, variable mal puesta). Los usuarios pueden estar bien, pero operas a ciegas: las demás alertas no ven nada.

Sin esta alerta, ninguna de las dos se notaría: las reglas de error, latencia y gasto quedan en OK cuando no les llegan datos.

## Diagnóstico

1. **¿El contenedor está vivo?**

   ```bash
   docker compose ps agente
   docker compose logs --tail 50 agente
   ```

   Si está `Exited` o reiniciándose, mira el final del log: suele ser un error al arrancar (configuración o dependencia).

2. **¿Responde?**

   ```bash
   curl -s http://127.0.0.1:8010/salud
   ```

   Si responde `{"estado":"ok"}`, el agente está vivo y el problema es la telemetría (paso 3). Si no responde, es el caso 1.

3. **¿El collector recibe?**

   ```bash
   docker compose exec observabilidad curl -s http://127.0.0.1:13133/ready
   docker compose exec agente env | grep OTEL_EXPORTER_OTLP_ENDPOINT
   ```

   El endpoint debe ser `http://observabilidad:4318`. Si el collector no está listo, revisa `docker compose logs observabilidad`.

4. **¿Llegan otras métricas?** En Prometheus (http://127.0.0.1:9090), consulta `agente_solicitudes_total`. Si llegan esas pero no `agente_activo`, alguien cambió el código del latido (`telemetria.py`, `_registrar_latido`).

## Mitigación

- **Agente detenido:** `docker compose start agente` (o `make arriba`).
- **Agente que no arranca:** revierte el último cambio y vuelve a levantar.
- **Collector caído:** `docker compose restart observabilidad`.

## Cómo probarla

```bash
docker compose stop agente
make alertas     # Pending al primer minuto, Firing unos 3 a 4 min después
docker compose start agente
```

Tiempos medidos (diciembre 2026): el aviso de disparo llegó **4 min** después de apagar el agente: 1 min de ventana, 2 min de `for`, la evaluación y los 30 s de `group_wait`. El de resuelta llegó **5 min** después de encenderlo. La regla vuelve a OK al minuto, pero la política agrupa los cambios del mismo grupo y espera `group_interval` (5 min) antes de mandar otro mensaje.

## Límites conocidos

- **¿Y si se cae Grafana?** Entonces no hay quien evalúe esta regla ni quien avise. La solución habitual es un *dead man's switch*: una alerta que está **siempre** disparada y le manda un latido a un servicio externo. Si ese servicio deja de recibirlo, te avisa por otro canal. Es una buena tarea para la fase 4, cuando el sistema viva en la nube.
- La alerta cuenta instancias. Con varias réplicas (fase 3), "al menos 1" no detecta que se cayó una de tres. Ahí se compara contra el número esperado de réplicas.
