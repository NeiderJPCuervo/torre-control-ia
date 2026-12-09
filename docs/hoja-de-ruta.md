# Hoja de ruta

Ritmo pensado: 5 a 10 horas por semana. Las fases 1 y 2 en vacaciones; la 3 y la 4 durante la materia de DevOps, como entregas.

## ✅ Fase 1: MVP local (hecha)

Agente con proveedor simulado y 5 herramientas, telemetría OpenTelemetry (trazas, métricas y logs), Docker Compose con `grafana/otel-lgtm`, dashboards como código (Visión general y Costos), 40 pruebas, prueba de humo y CI.

## Fase 2: operación (semanas 4 a 6), tareas para ti

Haz una tarea por rama y abre un PR para cada una: así el historial de GitHub muestra tu trabajo.

- [x] **Alertas** como código en `observabilidad/grafana/alertas/`: tasa de error > 5 % (5 min), latencia p95 > 3 s (10 min) y gasto mensual proyectado > 50 USD. Probadas con `make caos`, `make lento` y tráfico; ver `docs/aprendizaje.md`, sección 10.
- [ ] **Contact point de Telegram:** ya está configurado y probado con el receptor local. Te falta crear el bot y activarlo: sigue los pasos de `.env.ejemplo` y confirma con `make alerta-prueba`.
- [x] **Runbooks** en `docs/runbooks/`: uno por alerta, con diagnóstico (PromQL, TraceQL, LogQL) y mitigación.
- [ ] **Alerta de telemetría ausente:** si el agente se cae, las tres alertas quedan en OK por falta de datos. Crea una regla que se dispare cuando el agente deja de enviar métricas por 2 min. Pista: con poco tráfico no hay series nuevas, así que conviene un indicador que el agente exporte siempre (un gauge `agente.activo`, por ejemplo). Pruébala con `docker compose stop agente`.
- [ ] **Burn rate del SLO:** alerta de "error budget consumiéndose rápido" (ventanas de 1 h y 5 min, factor 14,4). Busca "multiwindow multi-burn-rate alerts" del libro de SRE de Google.
- [ ] **Evaluador** (`evaluador/`): job que cada minuto toma respuestas recientes y las puntúa con reglas (¿cita fuente?, ¿filtra datos internos?, ¿la respuesta coincide con la herramienta?). Publica `evaluador.calidad` y mide la tasa de falsos positivos del detector de injection (ver `test_limite_de_las_reglas_simples`).
- [ ] **Locust** en lugar de `scripts/trafico.py`, con perfiles: normal, pico y ataque.
- [ ] **Proveedor Ollama:** `app/proveedores/ollama.py` con la API HTTP de Ollama y un perfil `ollama` en `compose.yaml` con `qwen2.5:1.5b`. Vigila la RAM con `docker stats`.
- [ ] **Proveedor Claude:** `app/proveedores/claude.py` con el SDK oficial `anthropic`.
  - Credenciales: corre tú `ant auth login` (o define `ANTHROPIC_API_KEY` en `.env`).
  - Modelo por `CLAUDE_MODEL` (por defecto `claude-opus-5-5`; para gastar menos puedes elegir `claude-haiku-5-5`).
  - El SDK ya emite spans `anthropic.messages.create` con `gen_ai.usage.*`: no dupliques el conteo de tokens.
  - **Tope de gasto diario:** si se supera, vuelve al simulado y dispara una alerta. Pruébalo con un tope de 0,01 USD.

## Fase 3: Kubernetes y cadena de suministro (semanas 7 a 9)

- [ ] k3d local (`k3d cluster create torre`), en modo simulado para que quepa en la RAM.
- [ ] `deploy/k8s/` con Kustomize: Deployment, Service, ConfigMap, probes (`/salud`) y límites de recursos.
- [ ] Observabilidad separada en componentes (OTel Collector, Prometheus, Tempo, Loki, Grafana) o con el chart `k8s-monitoring` de Grafana.
- [ ] Prometheus en modo pull sobre `/metrics` (ServiceMonitor o anotaciones).
- [ ] CI de release (`release.yml`): escaneo de la imagen con Trivy, SBOM con syft, `kubeconform` para validar manifiestos y publicación en GHCR al crear un tag `v*`.

## Fase 4: nube con infraestructura como código (semanas 10 a 12)

- [ ] Elegir dónde (verifícalo tú, las ofertas cambian): Oracle Cloud Always Free (ARM), Azure for Students o los créditos del GitHub Student Pack. Crear la cuenta lo haces tú.
- [ ] `deploy/terraform/`: VM, red, firewall (solo 443 abierto) y presupuesto con alerta de gasto.
- [ ] k3s en la VM y despliegue desde GitHub Actions con OIDC (sin llaves guardadas).
- [ ] Grafana público de solo lectura: con login, sin acceso anónimo de administrador y con HTTPS.
- [ ] README con GIF, diagrama y resumen en inglés; post en LinkedIn contando el problema, la arquitectura y lo que aprendiste.
