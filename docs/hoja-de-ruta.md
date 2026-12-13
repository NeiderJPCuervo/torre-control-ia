# Hoja de ruta

Ritmo pensado: 5 a 10 horas por semana. Las fases 1 y 2 en vacaciones; la 3 y la 4 durante la materia de DevOps, como entregas.

## ✅ Fase 1: MVP local (hecha)

Agente con proveedor simulado y 5 herramientas, telemetría OpenTelemetry (trazas, métricas y logs), Docker Compose con `grafana/otel-lgtm`, dashboards como código (Visión general y Costos), 40 pruebas, prueba de humo y CI.

## Fase 2: operación (semanas 4 a 6), tareas para ti

Haz una tarea por rama y abre un PR para cada una: así el historial de GitHub muestra tu trabajo.

- [x] **Alertas** como código en `observabilidad/grafana/alertas/`: tasa de error > 5 % (5 min), latencia p95 > 3 s (10 min) y gasto mensual proyectado > 50 USD. Probadas con `make caos`, `make lento` y tráfico; ver `docs/aprendizaje.md`, sección 10.
- [x] **Contact point de Telegram:** bot creado y activado con `compose.telegram.yaml`; `make alerta-prueba` llega al celular. El token vive solo en `.env`.
- [x] **Runbooks** en `docs/runbooks/`: uno por alerta, con diagnóstico (PromQL, TraceQL, LogQL) y mitigación.
- [x] **Alerta de telemetría ausente:** gauge `agente.activo` (latido cada 10 s, haya tráfico o no) y regla que se dispara si falta 2 min. Probada con `docker compose stop agente`.
- [x] **Burn rate del SLO:** dos reglas con varias ventanas, del libro de SRE de Google. La rápida (crítica) usa 1 h y 5 min con factor 14,4; la lenta (advertencia), 6 h y 30 min con factor 6. Runbook en `docs/runbooks/burn-rate.md`; teoría en `docs/aprendizaje.md`, sección 10.
- [x] **Evaluador** (`evaluador/`): servicio que cada minuto lee en Loki las respuestas recientes y las puntúa con reglas (cita la fuente, cifras fieles a las herramientas, sin datos internos). Publica `evaluador.respuestas` (SLO de calidad ≥ 90 %, con alerta y runbook) y estima los falsos positivos del detector de injection con una segunda opinión. Se prueba con `make degradar`. Idea para después: un LLM como juez sobre una muestra.
- [x] **Locust** (`carga/locustfile.py`) en lugar de `scripts/trafico.py`, con perfiles normal, pico y ataque (`make trafico`, `make pico`, `make ataque`) e interfaz web (`make locust`). El perfil de ataque falla si algún intento de injection pasa el detector, y la prueba de humo lo corre 20 s en el CI.
- [x] **Proveedor Ollama:** `app/proveedores/ollama.py` con la API HTTP de Ollama, perfil `ollama` en `compose.yaml` y `make ollama` con `qwen2.5:1.5b`. El tiempo al primer token, el prefill y los tokens/s de generación quedan en cada span `chat`. Ver [ADR 0003](adr/0003-ollama-modelo-local.md) y `docs/aprendizaje.md`, sección 13.
- [x] **Proveedor Claude:** `app/proveedores/claude.py` con el SDK oficial `anthropic` y `make claude`. Costo real con las cuatro tarifas (entrada, salida, lectura y escritura de la caché del prompt), reintento en otro modelo si Claude rechaza, y el razonamiento medido en cada span. La llave vive solo en `.env`. Ver [ADR 0004](adr/0004-claude-api.md) y `docs/aprendizaje.md`, sección 14.
  - [ ] Medir con tráfico real: tokens, costo por respuesta, aciertos de la caché, latencia y calidad (tabla de la sección 14).
- [x] **Tope de gasto diario** (`app/guardian.py`): al pasar `TOPE_DIARIO_USD` (1 USD por defecto) en el día, el agente responde con el simulado hasta la medianoche y la alerta `torre-tope-diario` avisa por Telegram. El gasto vive en SQLite, en un volumen, así que un reinicio no salta el tope. Runbook en `docs/runbooks/tope-diario.md`.
  - [ ] Probarlo con tu llave: `TOPE_DIARIO_USD=0.01 make claude` y un minuto de tráfico.
- [x] **Modo guardián** (`app/guardian.py`): escalera de modelos (por defecto Opus, Haiku y simulado; con `GUARDIAN_CADENA` puedes meter Ollama). Baja a Haiku al 80 % del tope y al simulado al 100 %; también baja un escalón si el modelo incumple el SLO (errores o p95) y vuelve a probar el de arriba tras 5 min. La alerta `torre-guardian-degradado` avisa por Telegram. Ver [ADR 0005](adr/0005-modo-guardian.md) y `docs/runbooks/guardian-degradado.md`.

## Fase 3: Kubernetes y cadena de suministro (semanas 7 a 9)

- [x] **Seguridad básica del repositorio:** licencia MIT, acciones fijadas por SHA, imágenes de terceros por digest (Dockerfile, `compose.yaml` y Kubernetes), zizmor en el CI y Dependabot con `cooldown`. Ver [docs/seguridad.md](seguridad.md).
- [x] **k3d local** (`make k8s-arriba`), en modo simulado para que quepa en la RAM.
- [x] **`deploy/k8s/` con Kustomize:** Deployment, Service, ConfigMap, probes (`/salud`), límites de recursos, Pod Security `restricted` y disco de solo lectura. Validado con `kubeconform` y con una prueba de humo en un clúster k3d real en cada PR. Ver [kubernetes.md](kubernetes.md).
- [ ] Observabilidad separada en componentes (OTel Collector, Prometheus, Tempo, Loki, Grafana) o con el chart `k8s-monitoring` de Grafana.
- [ ] Prometheus en modo pull sobre `/metrics` (ServiceMonitor o anotaciones).
- [x] **CI de release** (`release.yml`): al crear un tag `v*`, escaneo con Trivy, SBOM con syft, publicación en GHCR con atestación de procedencia firmada y manifiestos por digest en la release. `kubeconform` valida los manifiestos en cada PR. Ver [release.md](release.md).
  - [ ] Publicar la primera versión (`v0.1.0`) y hacer públicos los paquetes de GHCR.
- [x] **Llave de API y límite de peticiones en `/chat`** (`AGENTE_LLAVE`, `LIMITE_POR_MINUTO`): 401 y 429 antes de llegar al modelo, con métrica de rechazos. Probado en el CI. Ver [seguridad.md](seguridad.md), sección 7.

## Vitrina: consola web propia

Una interfaz propia, más allá de Grafana, para mostrar la Torre en el portafolio. Un PR por paso.

- [x] **Chat con telemetría** (`consola/`): React + Vite + TypeScript, servida por nginx sin privilegios con CSP estricta y disco de solo lectura. nginx solo reenvía `/api/chat` y `/api/salud` al agente. Cada respuesta muestra herramientas, tokens, costo, latencia y un enlace a su traza en Grafana. Pruebas con Vitest y job propio en el CI.
- [x] **Paneles en vivo:** señales doradas con minigráficas, presupuesto de error del SLO, escalera del guardián, gasto frente al tope y la cascada de la traza de cada respuesta. El agente expone `/resumen` (consultas fijas a Prometheus, con 5 s de caché) y `/trazas/{id}` (Tempo): el navegador nunca habla con Prometheus ni con Tempo.
- [x] **Consola en Kubernetes y en el release:** Deployment y Service en `deploy/k8s/base/torre/` (Pod Security `restricted`, uid 101, disco de solo lectura), NodePort 8030 en k3d y la prueba de humo también la verifica allí. El release construye, escanea con Trivy, genera el SBOM, publica y atesta `consola` como las otras dos imágenes.
- [x] **Grafana rediseñado** (`observabilidad/grafana/generar.py`): la paleta de la consola con significado fijo (verde bien, ámbar cuidado, rojo mal, violeta seguridad), indicadores con minigráfica, variables de proveedor y modelo, anotaciones de cada arranque del agente (pasos del game day) y de cada cambio del guardián, top 5 de herramientas, ejes separados para segundos y pasos, y ningún "No data". Tablero nuevo **Guardián y SLO** con medidores de los tres SLO, error budget, burn rate con los umbrales de las alertas y la escalera del guardián; las alertas de burn rate y de guardián enlazan a él. `generar.py` falla si una alerta enlaza un panel que no existe.
- [x] **Modo demo** ([docs/demo.md](demo.md)): la consola compilada con datos grabados de un simulacro real (`scripts/grabar_demo.py`). Las preguntas grabadas, con telemetría y cascada, los paneles en bucle (tráfico, caos y calma) y las capturas de Grafana. Es una página estática, sin servidor ni costo de API. `.github/workflows/demo.yml` la publica en GitHub Pages cuando actives Pages y la variable `PUBLICAR_DEMO`.

## El negocio real

- [x] **Inventario real en solo lectura** ([guía](ferreteria-real.md), [ADR 0006](adr/0006-inventario-real-solo-lectura.md)): `make ferreteria CARPETA=...` conecta el agente a la base de Sistema-de-Inventario-Ferre. Docker `:ro`, SQLite `mode=ro` y sin `crear_pedido`. Tres herramientas del dueño (ventas por periodo, lo más vendido y valor del inventario) que solo existen con la base real, sin nombres de clientes. Probado con el esquema exacto de la app y en Docker como usuario sin privilegios.
  - [ ] Probarlo con tu `ferreteria.db` y anotar qué preguntas te faltan.

## Fase 4: nube con infraestructura como código (semanas 10 a 12)

- [ ] Elegir dónde (verifícalo tú, las ofertas cambian): Oracle Cloud Always Free (ARM), Azure for Students o los créditos del GitHub Student Pack. Crear la cuenta lo haces tú.
- [ ] `deploy/terraform/`: VM, red, firewall (solo 443 abierto) y presupuesto con alerta de gasto.
- [ ] k3s en la VM y despliegue desde GitHub Actions con OIDC (sin llaves guardadas).
- [ ] Grafana público de solo lectura: con login, sin acceso anónimo de administrador y con HTTPS.
- [ ] README con GIF, diagrama y resumen en inglés; post en LinkedIn contando el problema, la arquitectura y lo que aprendiste.
