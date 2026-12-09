#!/usr/bin/env bash
# Prueba de humo de punta a punta: con el stack arriba (docker compose up -d --wait),
# verifica que el agente responde y que su telemetría llega a Prometheus, Tempo y Grafana.
set -euo pipefail

AGENTE="http://127.0.0.1:${AGENTE_PUERTO:-8010}"
GRAFANA="http://127.0.0.1:3000"
PROMETHEUS="http://127.0.0.1:9090"

ok() { printf '  \033[32m✔\033[0m %s\n' "$1"; }
falla() { printf '  \033[31m✘\033[0m %s\n' "$1"; exit 1; }

# Reintenta un comando hasta 60 s (la telemetría se exporta cada 10 s).
esperar() {
  local descripcion=$1; shift
  for _ in $(seq 1 30); do
    if "$@" >/dev/null 2>&1; then ok "$descripcion"; return 0; fi
    sleep 2
  done
  falla "$descripcion (no ocurrió en 60 s)"
}

echo "Agente"
curl -sf "$AGENTE/salud" | grep -q '"estado":"ok"' && ok "/salud responde" || falla "/salud no responde"

respuesta=$(curl -sf -X POST "$AGENTE/chat" -H 'Content-Type: application/json' \
  -d '{"mensaje":"¿Hay taladro percutor?","conversacion_id":"humo-1"}')
echo "$respuesta" | grep -q '"herramientas":\["buscar_producto","consultar_stock"\]' \
  && ok "/chat usó las herramientas esperadas" || falla "respuesta inesperada: $respuesta"
trace_id=$(echo "$respuesta" | sed -E 's/.*"trace_id":"([0-9a-f]{32})".*/\1/')

curl -sf "$AGENTE/metrics" | grep -q '^agente_solicitudes_total' && ok "/metrics expone métricas" \
  || falla "/metrics sin agente_solicitudes_total"

echo "Telemetría"
hay_metrica() {
  curl -sf --get "$PROMETHEUS/api/v1/query" \
    --data-urlencode 'query=sum(agente_solicitudes_total{service_name="agente-ferreteria"})' | grep -q '"value"'
}
esperar "las métricas llegaron a Prometheus" hay_metrica
esperar "la traza $trace_id llegó a Tempo" curl -sf "$GRAFANA/api/datasources/proxy/uid/tempo/api/traces/$trace_id"
hay_dashboards() { curl -sf "$GRAFANA/api/search?tag=torre-control-ia" | grep -q torre-vision-general; }
esperar "Grafana cargó los dashboards" hay_dashboards

echo "Todo bien."
