# Cómo se publica una versión

Una release convierte un commit en algo que cualquiera puede desplegar y auditar: imágenes en un registro, su lista de ingredientes (SBOM), una prueba firmada de dónde salieron y los manifiestos que las usan.

## Publicar

```bash
git switch main && git pull
git tag v0.1.0            # versionado semántico: MAYOR.MENOR.PARCHE
git push origin v0.1.0
```

El tag dispara `.github/workflows/release.yml`. Para ensayar sin publicar nada, abre **Actions → Release → Run workflow**: construye, escanea y genera los SBOM (quedan como artefacto 7 días), pero no sube imágenes ni crea la release.

## Qué hace, paso a paso

| Paso | Herramienta | Por qué |
|---|---|---|
| 1. Construir | `docker build` | Las mismas imágenes que en local, con etiquetas OCI que enlazan cada una con este repositorio y su commit. |
| 2. Escanear | [Trivy](https://trivy.dev/) | Busca CVE conocidas en los paquetes de Debian, Alpine y Python. **La release se detiene si hay una CRITICAL con arreglo disponible.** Las HIGH quedan en el resumen del job para que las revises. |
| 3. SBOM | [syft](https://github.com/anchore/syft) | La "lista de ingredientes" en formato SPDX: cada paquete y versión dentro de la imagen. Cuando salga la próxima CVE grande, respondes "¿me afecta?" con un `grep`, sin reconstruir nada. |
| 4. Publicar | GHCR | `ghcr.io/neiderjpcuervo/torre-control-ia/{agente,evaluador,consola}`, con el token del propio workflow (sin llaves guardadas). |
| 5. Atestación | `actions/attest-build-provenance` | Una declaración firmada (SLSA) de qué workflow, commit y repositorio produjeron cada digest. La firma usa OIDC: GitHub certifica la identidad del workflow, no hay llave privada que robar. |
| 6. Manifiestos | Kustomize | `torre-k8s.yaml` con el agente, el evaluador y la consola apuntando a GHCR **por digest**: lo que despliegas es exactamente lo que se escaneó. |
| 7. Release | `gh release create` | Notas generadas de los PRs, más los tres SBOM y `torre-k8s.yaml` como archivos adjuntos. |

El workflow no tiene permisos por defecto (`permissions: {}`) y el job pide solo los cuatro que usa.

## Verificar una imagen publicada

```bash
gh attestation verify oci://ghcr.io/neiderjpcuervo/torre-control-ia/agente:0.1.0 \
  --owner NeiderJPCuervo
```

Si alguien sube una imagen con el mismo nombre desde otro lugar, la verificación falla.

## Desplegar una release

```bash
kubectl --context k3d-torre apply -f https://github.com/NeiderJPCuervo/torre-control-ia/releases/download/v0.1.0/torre-k8s.yaml
```

Usa la base, sin los NodePorts del overlay local: para entrar, `kubectl --context k3d-torre -n torre port-forward svc/consola 8030:8080` (consola) o `svc/agente 8010:8000` (API).

## La primera vez

- GHCR crea los paquetes como **privados**. Para que cualquiera pueda bajarlos: en GitHub, tu perfil → Packages → cada paquete → Package settings → Change visibility → Public.
- Lo que encontró Trivy al preparar este workflow (diciembre de 2026): 9 HIGH con arreglo en paquetes de Debian de la imagen base (OpenSSL, zstd...) y ninguna CRITICAL. Se corrigen solas cuando Dependabot proponga el siguiente digest de `python:3.12-slim`.
- La imagen de nginx de la consola traía una CRITICAL con arreglo (brotli) en sus paquetes de Alpine. Por eso su Dockerfile corre `apk upgrade` en la etapa final: aplica los parches publicados después de la imagen base y vuelve al usuario sin privilegios.

**Pregunta:** *¿Por qué la puerta es solo CRITICAL y no también HIGH?* Porque una puerta que falla siempre se termina desactivando. Con HIGH, casi cualquier imagen basada en Debian fallaría la mayoría de las semanas por algo que no depende de ti. La decisión correcta depende del riesgo: un servicio expuesto a internet con datos sensibles debería exigir más.
