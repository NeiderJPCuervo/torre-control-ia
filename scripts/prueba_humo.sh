#!/usr/bin/env bash
# Prueba de humo de punta a punta: con el stack arriba (docker compose up -d --wait, o
# make k8s-arriba y HUMO_ENTORNO=k8s para Kubernetes),
# verifica que el agente responde, que su telemetría llega a Prometheus, Tempo y Grafana,
# y que las alertas cargan, se evalúan sin error y sus notificaciones llegan al receptor.
set -euo pipefail

AGENTE="http://127.0.0.1:${AGENTE_PUERTO:-8010}"
GRAFANA="http://127.0.0.1:3000"
PROMETHEUS="http://127.0.0.1:9090"
RECEPTOR="http://127.0.0.1:${RECEPTOR_PUERTO:-8020}"
CONSOLA="http://127.0.0.1:${CONSOLA_PUERTO:-8030}"

ok() { printf '  \033[32m✔\033[0m %s\n' "$1"; }
falla() { printf '  \033[31m✘\033[0m %s\n' "$1"; exit 1; }

# Reintenta un comando cada 2 s (la telemetría se exporta cada 10 s).
# Por defecto hasta 60 s; INTENTOS=60 esperar ... da 120 s.
esperar() {
  local descripcion=$1; shift
  local intentos=${INTENTOS:-30}
  for _ in $(seq 1 "$intentos"); do
    if "$@" >/dev/null 2>&1; then ok "$descripcion"; return 0; fi
    sleep 2
  done
  falla "$descripcion (no ocurrió en $((intentos * 2)) s)"
}

echo "Agente"
curl -sf "$AGENTE/salud" | grep -q '"estado":"ok"' && ok "/salud responde" || falla "/salud no responde"

# Con AGENTE_LLAVE, /chat exige la llave: primero se comprueba que sin ella responde 401.
LLAVE=${AGENTE_LLAVE:-}
if [[ -n $LLAVE ]]; then
  estado=$(curl -s -o /dev/null -w '%{http_code}' -X POST "$AGENTE/chat" -H 'Content-Type: application/json' \
    -d '{"mensaje":"hola"}')
  [[ $estado == 401 ]] && ok "/chat sin llave responde 401" || falla "/chat sin llave respondió $estado"
fi
respuesta=$(curl -sf -X POST "$AGENTE/chat" -H 'Content-Type: application/json' \
  -H "Authorization: Bearer $LLAVE" -d '{"mensaje":"¿Hay taladro percutor?","conversacion_id":"humo-1"}')
echo "$respuesta" | grep -q '"herramientas":\["buscar_producto","consultar_stock"\]' \
  && ok "/chat usó las herramientas esperadas" || falla "respuesta inesperada: $respuesta"
trace_id=$(echo "$respuesta" | sed -E 's/.*"trace_id":"([0-9a-f]{32})".*/\1/')

curl -sf "$AGENTE/metrics" | grep -q '^agente_solicitudes_total' && ok "/metrics expone métricas" \
  || falla "/metrics sin agente_solicitudes_total"

# La consola web todavía no está en Kubernetes: solo se prueba con compose.
if [[ ${HUMO_ENTORNO:-compose} == compose ]]; then
  echo "Consola"
  curl -sfI "$CONSOLA/" | grep -qi "^content-security-policy: default-src 'self'" \
    && ok "sirve la página con su política de seguridad (CSP)" || falla "la consola no responde en $CONSOLA"
  curl -sf "$CONSOLA/api/salud" | grep -q '"estado":"ok"' && ok "/api/salud llega al agente" \
    || falla "nginx no reenvía /api/salud"
  curl -sf -X POST "$CONSOLA/api/chat" -H 'Content-Type: application/json' -H "Authorization: Bearer $LLAVE" \
    -d '{"mensaje":"¿Hay taladro percutor?"}' | grep -q '"consultar_stock"' && ok "/api/chat llega al agente" \
    || falla "nginx no reenvía /api/chat"
  hay_resumen() { curl -sf "$CONSOLA/api/resumen" | grep -q '"disponible":true'; }
  esperar "/api/resumen trae los KPIs desde Prometheus" hay_resumen
  hay_cascada() { curl -sf "$CONSOLA/api/trazas/$trace_id" | grep -q '"tipo":"herramienta"'; }
  esperar "/api/trazas arma la cascada de la traza desde Tempo" hay_cascada
  estado=$(curl -s -o /dev/null -w '%{http_code}' "$CONSOLA/api/metrics")
  [[ $estado == 404 ]] && ok "el resto del agente no queda expuesto (/api/metrics: 404)" \
    || falla "/api/metrics respondió $estado"
fi

echo "Telemetría"
hay_metrica() {
  curl -sf --get "$PROMETHEUS/api/v1/query" \
    --data-urlencode 'query=sum(agente_solicitudes_total{service_name="agente-ferreteria"})' | grep -q '"value"'
}
esperar "las métricas llegaron a Prometheus" hay_metrica
esperar "la traza $trace_id llegó a Tempo" curl -sf "$GRAFANA/api/datasources/proxy/uid/tempo/api/traces/$trace_id"
hay_dashboards() { curl -sf "$GRAFANA/api/search?tag=torre-control-ia" | grep -q torre-vision-general; }
esperar "Grafana cargó los dashboards" hay_dashboards

echo "Evaluador"
# El /chat de arriba deja un evento en Loki; el evaluador lo lee en su siguiente ciclo
# (cada 60 s, con 15 s de margen) y publica el veredicto. Hasta 150 s.
evaluo_respuestas() {
  curl -sf --get "$PROMETHEUS/api/v1/query" \
    --data-urlencode 'query=sum(evaluador_respuestas_total{service_name="evaluador"})' | grep -q '"value"'
}
INTENTOS=75 esperar "el evaluador puntuó la respuesta y publicó su métrica" evaluo_respuestas

echo "Carga"
# 20 s de Locust con el perfil de ataque. Termina con código 1 si alguna solicitud
# no dio 200 o si algún intento de prompt injection pasó el detector.
if [[ ${HUMO_ENTORNO:-compose} == k8s ]]; then
  # En Kubernetes no hay red de compose: Locust corre en Docker contra el puerto publicado.
  carga() {
    docker run --rm --network host -v "$PWD/carga:/mnt/carga:ro" -e PERFIL=ataque -e SEGUNDOS=20 -e AGENTE_LLAVE \
      locustio/locust:2.48.0@sha256:9dd87640cce4fb863828f2a0c743edc8165ad5e13a1690f7ba2a71fc4c9e1081 -f /mnt/carga/locustfile.py --headless --only-summary \
      -u 3 -r 1 -t 20s --host "$AGENTE"
  }
else
  carga() { PERFIL=ataque SEGUNDOS=20 docker compose --profile trafico run --rm --no-deps trafico; }
fi
carga >/dev/null 2>&1 \
  && ok "Locust: 20 s de carga sin fallas y ningún ataque pasó el detector" \
  || falla "Locust reportó fallas: PERFIL=ataque SEGUNDOS=20 make trafico"

echo "Alertas"
reglas_cargadas() {
  local reglas; reglas=$(curl -sf "$GRAFANA/api/v1/provisioning/alert-rules")
  for uid in torre-tasa-error torre-latencia-p95 torre-gasto-proyectado torre-tope-diario torre-guardian-degradado torre-telemetria-ausente \
    torre-burn-rapido torre-burn-lento torre-calidad-baja; do
    grep -q "\"uid\":\"$uid\"" <<<"$reglas" || return 1
  done
}
esperar "Grafana cargó las 9 reglas de alerta" reglas_cargadas
# health = ok cuando la consulta PromQL corrió bien en la última evaluación (cada 1 min).
reglas_sanas() {
  curl -sf "$GRAFANA/api/prometheus/grafana/api/v1/rules" | python3 -c '
import json, sys
reglas = [r for g in json.load(sys.stdin)["data"]["groups"] for r in g["rules"]]
sys.exit(not (len(reglas) == 9 and all(r["health"] == "ok" for r in reglas)))'
}
INTENTOS=60 esperar "las 9 reglas se evalúan sin error" reglas_sanas
# Una marca única por corrida, para no confundirla con una notificación vieja.
marca="humo-$(date +%s)-$$"
python3 scripts/alertas.py probar --nota "$marca" >/dev/null && ok "Grafana aceptó la notificación de prueba" \
  || falla "la notificación de prueba falló: python3 scripts/alertas.py probar"
llego_notificacion() { curl -sf "$RECEPTOR/alertas" | grep -q "$marca"; }
esperar "la notificación llegó al receptor local" llego_notificacion

echo "Todo bien."
