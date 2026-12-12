# Consola web de la Torre: se compila con Node y se sirve con nginx sin privilegios.
# La imagen final no lleva Node ni node_modules: solo HTML, CSS, JS y la config de nginx.

# 1) Compilar. npm ci instala exactamente lo de package-lock.json.
FROM node:25-alpine@sha256:bdf2cca6fe3dabd014ea60163eca3f0f7015fbd5c7ee1b0e9ccb4ced6eb02ef4 AS compilar
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
ARG VITE_GRAFANA_URL=http://127.0.0.1:3000
RUN npm run build

# 2) Servir. nginx-unprivileged corre como el usuario 101 y escucha en el 8080.
FROM nginxinc/nginx-unprivileged:1.31-alpine@sha256:b5047b9b76845eac124358373c6852377c52e4b05834a47647e955dd91cb8f1e
# La imagen pasa las plantillas por envsubst al arrancar: AGENTE_URL se puede cambiar
# sin recompilar (en compose es http://agente:8000; en Kubernetes, el Service).
ENV AGENTE_URL=http://agente:8000
# Parches de seguridad de Alpine publicados después de la imagen base (Trivy detiene el
# release si queda una CRITICAL con arreglo disponible). Luego vuelve al usuario sin privilegios.
USER root
RUN apk upgrade --no-cache
USER 101
COPY nginx/consola.conf.template /etc/nginx/templates/default.conf.template
COPY nginx/cabeceras.conf /etc/nginx/snippets/cabeceras.conf
COPY --from=compilar /app/dist /usr/share/nginx/html

EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
    CMD wget -qO /dev/null http://127.0.0.1:8080/salud-consola || exit 1
