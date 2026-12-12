# Consola web de la Torre: se compila con Node y se sirve con nginx sin privilegios.
# La imagen final no lleva Node ni node_modules: solo HTML, CSS, JS y la config de nginx.

# 1) Compilar. npm ci instala exactamente lo de package-lock.json.
FROM node:24-alpine@sha256:0b019592717d952c939500c73f855a8441f7b6d0b9ad4b4cdcaf086c7de477c4 AS compilar
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
ARG VITE_GRAFANA_URL=http://127.0.0.1:3000
RUN npm run build

# 2) Servir. nginx-unprivileged corre como el usuario 101 y escucha en el 8080.
FROM nginxinc/nginx-unprivileged:1.29-alpine@sha256:0c79d56aee561a1d81c63f00eee5fb5fe29279560cdc55e91425133104c7fbe6
# La imagen pasa las plantillas por envsubst al arrancar: AGENTE_URL se puede cambiar
# sin recompilar (en compose es http://agente:8000; en Kubernetes, el Service).
ENV AGENTE_URL=http://agente:8000
COPY nginx/consola.conf.template /etc/nginx/templates/default.conf.template
COPY nginx/cabeceras.conf /etc/nginx/snippets/cabeceras.conf
COPY --from=compilar /app/dist /usr/share/nginx/html

EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
    CMD wget -qO /dev/null http://127.0.0.1:8080/salud-consola || exit 1
