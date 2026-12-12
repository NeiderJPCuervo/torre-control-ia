# La Torre en Kubernetes (fase 3)

La misma Torre que corre con Docker Compose, ahora en un clúster de Kubernetes local con [k3d](https://k3d.io/) (k3s, la distribución liviana de Rancher, dentro de Docker). Usa el proveedor simulado para que quepa en un portátil con 6 GB de RAM.

## Arranque rápido

Necesitas Docker, [`kubectl`](https://kubernetes.io/docs/tasks/tools/) y [`k3d`](https://k3d.io/stable/#installation) 5.x.

```bash
make abajo          # Compose y k3d usan los mismos puertos: uno a la vez
make k8s-arriba     # crea el clúster "torre", construye las imágenes y despliega (~3 min la 1.ª vez)
make k8s-humo       # la misma prueba de humo del CI, contra el clúster
make k8s-estado     # pods, servicios, volúmenes y consumo de RAM/CPU
make k8s-abajo      # borra el clúster
```

Consola web en http://127.0.0.1:8030, agente en http://127.0.0.1:8010/docs y Grafana en http://127.0.0.1:3000, como con Compose. `make trafico` no sirve aquí (usa la red de Compose); `make k8s-humo` corre 20 s de Locust contra el clúster.

Todos los comandos usan `kubectl --context k3d-torre`: nunca tocan otro clúster que tengas configurado, y k3d no te cambia el contexto actual.

## Qué hay en `deploy/k8s/`

```
deploy/k8s/
├── k3d.yaml                  el clúster: 1 nodo, k3s fijado por digest, puertos en 127.0.0.1
├── base/                     lo común a cualquier entorno
│   ├── torre/                namespace "torre": agente, evaluador y consola web
│   └── observabilidad/       namespace "observabilidad": otel-lgtm y receptor de alertas
└── local/                    overlay para k3d: NodePorts y etiqueta :local de las imágenes
```

**Kustomize** arma los manifiestos finales sin plantillas: `base/` tiene YAML de Kubernetes normal y cada overlay (`local/`, y en la fase 4 la nube) le aplica parches. `kubectl kustomize deploy/k8s/local` muestra el resultado sin aplicar nada.

Los dashboards, las alertas y el script del receptor **no se copian**: `observabilidad/grafana/kustomization.yaml` y `scripts/kustomization.yaml` los convierten en ConfigMaps desde los mismos archivos que monta Compose. Una sola fuente de verdad.

## Decisiones y por qué

| Decisión | Por qué |
|---|---|
| Dos namespaces | Separan la aplicación de la plataforma y permiten políticas distintas para cada una. |
| Pod Security `restricted` en `torre` | Kubernetes rechaza cualquier pod que corra como root, pida privilegios o capacidades extra. El agente y el evaluador cumplen con uid 10001, y la consola (nginx-unprivileged) con uid 101: disco de solo lectura, sin capacidades y con seccomp. |
| `baseline` en `observabilidad` | La imagen otel-lgtm corre como root. `baseline` bloquea lo peligroso (privileged, hostPath, hostNetwork) y `warn: restricted` recuerda lo que falta en cada `apply`. |
| `readOnlyRootFilesystem` | Si alguien compromete el agente, no puede modificar el código ni dejar binarios. Solo `/app/datos` (SQLite) y `/tmp` son escribibles, con volúmenes `emptyDir`. En la consola, solo `/tmp` y `/etc/nginx/conf.d` (la config que genera envsubst al arrancar). |
| La consola solo habla con el agente | nginx reenvía cuatro rutas al Service `agente` del mismo namespace (`AGENTE_URL`). Prometheus y Tempo los consulta el agente (`PROMETHEUS_URL`, `TEMPO_URL` en su ConfigMap), con consultas fijas: el navegador nunca llega a la observabilidad. |
| `automountServiceAccountToken: false` | Ningún pod habla con la API de Kubernetes, así que ninguno recibe un token para hacerlo. |
| Tres probes en el agente | `startupProbe` le da hasta 60 s para arrancar; `readinessProbe` lo saca del Service si deja de responder (sin reiniciarlo); `livenessProbe` lo reinicia si sigue sin responder 1 minuto. |
| `requests` y `limits` | `requests` es lo que el scheduler reserva en el nodo; `limits.memory`, el máximo antes de que el kernel mate el proceso (`OOMKilled`). Sin límite de CPU: con límite, Linux frena el proceso aunque el nodo tenga CPU libre (throttling). |
| ConfigMap con hash | `configMapGenerator` le pone un hash al nombre. Si cambias una variable, el nombre cambia, el Deployment también y los pods se reinician solos. |
| Secret opcional `agente-secretos` | Para usar Claude en el clúster sin poner la llave en el repositorio (ver abajo). Es `optional: true`: sin él, el agente arranca en modo simulado. |
| PVC para el gasto del día | Con Claude, el tope diario (`app/guardian.py`) guarda lo gastado en SQLite. Si viviera en el disco del pod, cada reinicio pondría la cuenta en cero y el tope no serviría. Por eso el agente es una sola réplica. |
| PVC para la observabilidad | Los datos de Prometheus, Tempo, Loki y Grafana sobreviven a un reinicio del pod. k3s trae la clase `local-path`, que los guarda en el disco del nodo. |
| `strategy: Recreate` | El volumen es `ReadWriteOnce` (un pod a la vez) y el evaluador debe ser uno solo para no puntuar dos veces lo mismo. |
| Imágenes de terceros por digest | k3s, otel-lgtm y Python, igual que en los Dockerfile (ver [seguridad.md](seguridad.md)). |

## Claude en el clúster (opcional)

```bash
kubectl --context k3d-torre -n torre create secret generic agente-secretos \
  --from-env-file=<(grep '^ANTHROPIC_API_KEY=' .env)
kubectl --context k3d-torre -n torre set env deployment/agente PROVEEDOR=claude
```

Si el agente va a recibir tráfico de otros, ponle llave: con `AGENTE_LLAVE` en tu `.env`, `make k8s-arriba` crea el Secret `agente-acceso` y `/chat` la exige (ver [seguridad.md](seguridad.md), sección 7).

Para volver al simulado: `kubectl --context k3d-torre -n torre set env deployment/agente PROVEEDOR=simulado`. Un Secret de Kubernetes solo está codificado en base64, no cifrado: en la nube (fase 4) la llave vendrá de un gestor de secretos.

## Comandos útiles

```bash
K="kubectl --context k3d-torre"
$K -n torre get pods -w                         # mira los pods en vivo
$K -n torre logs -f deploy/agente               # logs del agente
$K -n torre describe pod -l app.kubernetes.io/name=agente   # eventos: probes, OOMKilled...
$K -n torre rollout restart deploy/agente       # reinicio sin cortar el servicio
$K -n observabilidad logs -f deploy/receptor-alertas        # notificaciones de Grafana
```

**Ejercicio:** manda peticiones en un bucle desde otra terminal y borra el pod del agente (`$K -n torre delete pod -l app.kubernetes.io/name=agente`). ¿Cuánto tarda Kubernetes en reemplazarlo? ¿Cuántas peticiones fallaron, y cómo lo ves en el dashboard? Después súbelo a 2 réplicas (`$K -n torre scale deploy/agente --replicas=2`) y repite: ¿qué cambió?

## En el CI

Cada PR valida los manifiestos con [kubeconform](https://github.com/yannh/kubeconform) contra el esquema de Kubernetes 1.35 (`make k8s-validar`) y luego crea un clúster k3d real en GitHub Actions, despliega la Torre y corre la prueba de humo completa. Los binarios de k3d y kubeconform se descargan con su checksum verificado.

## Lo que sigue

- Separar la observabilidad en componentes (OTel Collector, Prometheus, Tempo, Loki, Grafana) o usar el chart `k8s-monitoring` de Grafana.
- Prometheus en modo pull sobre `/metrics`.
- Telegram en el clúster (el token como Secret).
- Las imágenes del agente y el evaluador desde GHCR y por digest, con el CI de release.
