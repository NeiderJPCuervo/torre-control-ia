# Seguridad de la cadena de suministro

Tu código puede estar impecable y aun así comprometerte por lo que traes de afuera: una librería de PyPI, una imagen de Docker Hub o una acción de GitHub. Esto es la **cadena de suministro** del software, y los ataques recientes más sonados entraron por ahí (por ejemplo, la acción `tj-actions/changed-files`, que en 2025 fue modificada para exponer en los logs los secretos de miles de repositorios que la usaban por etiqueta, y en marzo de 2026 el propio escáner Trivy: alguien movió 76 de las 77 etiquetas de `aquasecurity/trivy-action` a commits maliciosos que robaban los secretos del CI).

Aquí está lo que hace la Torre para defenderse y por qué.

## 1. Acciones de GitHub fijadas por SHA

```yaml
- uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4.4.0
```

Una etiqueta como `@v4` es un puntero que el dueño de la acción (o quien le robe la cuenta) puede mover a otro commit cuando quiera: tu CI correría código nuevo sin que cambie una línea de tu repositorio. Un SHA de commit es inmutable: siempre es el mismo código. El comentario `# v4.4.0` es para humanos, y Dependabot lo actualiza junto con el SHA.

Para encontrar el SHA de una versión:

```bash
git ls-remote --tags https://github.com/actions/checkout.git | grep 'v4.4.0'
```

Si la línea trae `^{}` al final, usa esa: es el commit al que apunta una etiqueta anotada.

## 2. `persist-credentials: false`

Por defecto, `actions/checkout` deja el token del workflow guardado en `.git/config` para que pasos posteriores puedan hacer `git push`. El CI de la Torre nunca hace push, así que el token no tiene por qué quedarse ahí, donde cualquier paso (o un artefacto subido por error) podría leerlo.

## 3. zizmor: auditoría de los workflows

[zizmor](https://docs.zizmor.sh/) es un analizador estático para GitHub Actions: detecta acciones sin fijar, tokens con más permisos de los necesarios, inyección de plantillas (`${{ github.event... }}` dentro de un `run:`) y otros errores comunes. Corre en el CI y en `make pruebas`.

Antes de este cambio encontraba 5 problemas (3 acciones sin fijar y 2 checkouts que guardaban el token). Ahora encuentra 0, y el CI falla si alguien agrega uno nuevo.

En el CI corre con el token del workflow: así también comprueba que cada SHA exista de verdad en el repositorio de la acción y no en un fork (un "impostor commit").

## 4. Dependabot (`.github/dependabot.yml`)

Fijar versiones protege, pero también congela: sin actualizar, acumulas vulnerabilidades conocidas. Dependabot revisa cada lunes a las 7:00 (hora de Bogotá) y abre PRs para:

| Ecosistema | Qué actualiza |
|---|---|
| `github-actions` | Los SHA de las acciones del CI |
| `pip` | `agente/requirements.txt` y `requirements-dev.txt` |
| `docker` | La imagen base `python:3.12-slim` de los Dockerfile |
| `docker-compose` | Las imágenes de `compose.yaml` (otel-lgtm, Ollama, Locust...) |

Decisiones:

- **`cooldown` de 7 días.** No propone una versión hasta que lleve una semana publicada. Los paquetes secuestrados casi siempre se detectan y se retiran antes de eso. Las alertas de seguridad (versiones con CVE) no esperan.
- **Grupos.** Los paquetes de OpenTelemetry se publican juntos y deben ir en la misma versión, así que llegan en un solo PR. Lo mismo las herramientas de desarrollo y las acciones.
- **Tú decides.** Cada PR de Dependabot pasa por el CI completo (pruebas y prueba de humo). Si está verde y el changelog no trae sorpresas, lo fusionas.

## 5. Imágenes por digest

```dockerfile
FROM python:3.12-slim@sha256:5b5fe805...
```

Es la misma idea que el SHA de las acciones, pero para contenedores. La etiqueta `3.12-slim` se mueve cada vez que sale un parche de Python o de Debian; el digest `sha256:...` identifica un contenido exacto. Así, construir hoy o dentro de un mes da la misma imagen, y un cambio de base llega como un PR de Dependabot que pasa por el CI, no como una sorpresa en el siguiente `docker build`.

Lo mismo vale para todas las imágenes de terceros: `compose.yaml` (otel-lgtm, Ollama, Locust y Python), los manifiestos de Kubernetes y el nodo de k3s. Dependabot (ecosistema `docker-compose`) actualiza los de `compose.yaml`.

Para averiguar el digest de una etiqueta:

```bash
docker buildx imagetools inspect python:3.12-slim --format '{{json .Manifest.Digest}}'
```

## 6. Herramientas descargadas con checksum

El CI baja binarios (k3d, kubeconform, Trivy, syft) en lugar de usar sus acciones, y verifica cada descarga contra el checksum publicado en la release:

```bash
echo "${TRIVY_SHA256}  trivy_${TRIVY_VERSION}_Linux-64bit.tar.gz" | sha256sum -c -
```

Si alguien reemplaza el archivo, el hash no coincide y el job se detiene antes de ejecutarlo. Menos acciones de terceros también es menos superficie de ataque: el workflow de release solo usa acciones de la organización `actions` de GitHub.

## 7. Llave de API y límite de peticiones en `/chat`

Con Claude, cada `/chat` cuesta dinero. Si el agente queda expuesto sin protección, cualquiera que encuentre el puerto puede vaciar tu saldo (en inglés lo llaman *denial of wallet*). `app/acceso.py` pone dos barreras antes de que la petición llegue al modelo:

| Barrera | Variable | Qué responde |
|---|---|---|
| Llave de API | `AGENTE_LLAVE` en `.env` (en el agente, `AGENTE_LLAVES`, que acepta varias separadas por comas) | `401` sin llave o con una llave incorrecta |
| Límite por cliente | `LIMITE_POR_MINUTO` | `429` con el header `Retry-After` |

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"   # genera una llave
curl -X POST http://127.0.0.1:8010/chat -H "Authorization: Bearer $AGENTE_LLAVE" \
  -H 'Content-Type: application/json' -d '{"mensaje":"hola"}'
```

Cómo funciona por dentro:

- **Token bucket.** Cada cliente tiene un balde con `LIMITE_POR_MINUTO` fichas que se rellena a ese mismo ritmo; cada petición gasta una. Permite ráfagas cortas (un usuario que pregunta tres cosas seguidas) pero no un abuso sostenido. Con `LIMITE_POR_MINUTO=5`: `200 200 200 200 200 429 429 429`.
- **Por llave, no por IP.** Detrás de un proxy o un Ingress todas las peticiones llegan desde la misma IP; la llave sí identifica al cliente. Sin llaves configuradas, el límite es por IP.
- **`hmac.compare_digest`** compara la llave en tiempo constante: un atacante no puede adivinarla letra por letra midiendo cuánto tarda la respuesta.
- **Varias llaves a la vez** para rotarlas sin cortar el servicio: agregas la nueva, actualizas los clientes y quitas la vieja.
- **Se rechaza antes de leer el cuerpo**, así que un 401 no cuesta ni la validación del JSON, y nunca llega al modelo.
- **Telemetría:** `agente_solicitudes_rechazadas_total{motivo="sin_llave|llave_invalida|limite"}`. No cuenta en el SLO de errores: rechazar a quien no tiene permiso es el comportamiento correcto.
- `/salud` y `/metrics` no piden llave: los usan las probes de Kubernetes y Prometheus.

Las dos barreras vienen **apagadas por defecto**, porque Compose solo escucha en `127.0.0.1` y las pruebas de carga envían muchas peticiones desde una sola IP. El CI sí las prueba: corre la prueba de humo con una llave y verifica el `401` sin ella. Si arrancas con `PROVEEDOR=claude` sin llave, el agente lo advierte en sus logs. En la fase 4, con el agente en internet, son obligatorias.

**Límite conocido:** el balde vive en la memoria del proceso. Con dos réplicas del agente, cada una cuenta por su lado (el límite real se duplica). La solución sería un contador compartido, como Redis, o hacerlo en el Ingress.

## 8. Licencia

El repositorio usa la licencia [MIT](../LICENSE). Sin un archivo de licencia, el código es "todos los derechos reservados" por defecto: nadie puede reutilizarlo legalmente aunque sea público. Con MIT cualquiera puede usarlo, modificarlo y redistribuirlo, siempre que conserve el aviso de copyright.

