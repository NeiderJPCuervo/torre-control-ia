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

## 5. Imagen base por digest

```dockerfile
FROM python:3.12-slim@sha256:5b5fe805...
```

Es la misma idea que el SHA de las acciones, pero para contenedores. La etiqueta `3.12-slim` se mueve cada vez que sale un parche de Python o de Debian; el digest `sha256:...` identifica un contenido exacto. Así, construir hoy o dentro de un mes da la misma imagen, y un cambio de base llega como un PR de Dependabot que pasa por el CI, no como una sorpresa en el siguiente `docker build`.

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

## 7. Licencia

El repositorio usa la licencia [MIT](../LICENSE). Sin un archivo de licencia, el código es "todos los derechos reservados" por defecto: nadie puede reutilizarlo legalmente aunque sea público. Con MIT cualquiera puede usarlo, modificarlo y redistribuirlo, siempre que conserve el aviso de copyright.

## Lo que viene

- Imágenes por digest también en `compose.yaml`.
- Llave de API y límite de peticiones en `/chat`, para que nadie gaste tus créditos de Claude.
