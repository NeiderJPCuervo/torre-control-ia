# Atajos para el día a día. `make` sin argumentos muestra la ayuda.
.DEFAULT_GOAL := ayuda
VENV := agente/.venv
PY := $(VENV)/bin/python

ayuda: ## Muestra esta ayuda
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-15s %s\n", $$1, $$2}'

venv: ## Crea el entorno virtual local con las dependencias de desarrollo
	python3 -m venv $(VENV) && $(VENV)/bin/pip install -q -r agente/requirements-dev.txt

pruebas: ## Lint, formato, auditoría del CI, tipos y pruebas con cobertura (lo mismo que el CI)
	$(VENV)/bin/ruff check . && $(VENV)/bin/ruff format --check .
	$(VENV)/bin/zizmor --offline --quiet .github/
	cd agente && .venv/bin/mypy
	cd evaluador && $(CURDIR)/$(VENV)/bin/mypy
	cd agente && .venv/bin/python -m pytest -q --cov
	cd evaluador && $(CURDIR)/$(VENV)/bin/python -m pytest -q --cov
	MYPYPATH=agente $(VENV)/bin/mypy --strict evals/correr.py
	$(PY) evals/correr.py

# Con PROVEEDOR=ollama (y OLLAMA_URL=http://127.0.0.1:11434) o PROVEEDOR=claude prueba un
# modelo real; MINIMO=0.8 baja la vara. Con Claude cuesta dinero: el total sale al final.
evals: ## Preguntas doradas: el agente contra evals/preguntas_doradas.toml (PROVEEDOR, MINIMO)
	$(PY) evals/correr.py --minimo $${MINIMO:-1}

# Proveedor con el que se recrea el agente: el de la variable PROVEEDOR si la pasas,
# si no el que el agente ya está usando, y si no está corriendo, el simulado. Así
# `make caos` o `make arriba` no devuelven en silencio un agente con Ollama al simulado.
PROVEEDOR_ACTUAL = $${PROVEEDOR:-$$(docker compose exec -T agente printenv PROVEEDOR 2>/dev/null || echo simulado)}

dashboards: ## Regenera los dashboards JSON desde observabilidad/grafana/generar.py
	python3 observabilidad/grafana/generar.py

consola: ## Consola web con recarga en vivo (Vite) contra el agente de make arriba
	cd consola && npm ci --no-audit --no-fund && npm run dev

consola-pruebas: ## Lint, tipos y pruebas de la consola web (lo mismo que el CI)
	cd consola && npm ci --no-audit --no-fund && npm run verificar

demo: ## La consola en modo demo (datos grabados, sin agente) en http://127.0.0.1:5173
	cd consola && npm ci --no-audit --no-fund && npm run dev:demo

grabar-demo: ## Graba respuestas, trazas y paneles del stack para el demo (ver docs/demo.md)
	python3 scripts/grabar_demo.py

arriba: ## Levanta agente + observabilidad + consola web
	PROVEEDOR=$(PROVEEDOR_ACTUAL) docker compose up -d --build --wait
	@echo "Consola: http://127.0.0.1:8030   Agente: http://127.0.0.1:8010/docs   Grafana: http://127.0.0.1:3000"

trafico: ## Carga con Locust: 2 min, perfil normal (SEGUNDOS=300, PERFIL=pico|ataque, USUARIOS=10)
	@# --no-deps: sin él, compose recrea el agente con la config por defecto y borra lo que puso make caos.
	docker compose --profile trafico run --rm --no-deps trafico

pico: ## Carga en pico: 3 → 15 → 3 usuarios durante 6 min
	PERFIL=pico SEGUNDOS=$${SEGUNDOS:-360} $(MAKE) trafico

ataque: ## Carga con 50 % de intentos de prompt injection durante 3 min
	PERFIL=ataque SEGUNDOS=$${SEGUNDOS:-180} $(MAKE) trafico

locust: ## Interfaz web de Locust en http://127.0.0.1:8089 (Ctrl+C para salir)
	docker compose --profile locust up --no-deps locust

comparar: ## Mide el modelo en uso: 5 min de carga y luego latencia, errores, costo, tokens y calidad
	@# Guarda la hora de inicio para medir solo esta corrida y no la carga de antes.
	@desde=$$(date +%s); \
	SEGUNDOS=$${SEGUNDOS:-300} $(MAKE) --no-print-directory trafico && \
	echo "Esperando 90 s a que el evaluador puntúe las últimas respuestas..." && sleep 90 && \
	python3 scripts/comparar_modelos.py --desde $$desde

humo: ## Prueba de humo de punta a punta con el stack arriba
	bash scripts/prueba_humo.sh

caos: ## Reinicia el agente con 30 % de fallas en herramientas y 5 % en el modelo (con cualquier proveedor)
	FALLA_HERRAMIENTA=0.3 FALLA_LLM=0.05 PROVEEDOR=$(PROVEEDOR_ACTUAL) docker compose up -d --wait agente

# lento y degradar cambian cómo responde el modelo simulado: con Ollama no tendrían efecto.
lento: ## Reinicia el agente con el simulado 3 veces más lento (dispara la alerta de latencia)
	LATENCIA_FACTOR=3 PROVEEDOR=simulado docker compose up -d --wait agente
	@echo "Usa el proveedor simulado: la lentitud se inyecta en él."

degradar: ## Reinicia el agente con el simulado y 30 % de respuestas malas (dispara la alerta de calidad)
	FALLA_CALIDAD=0.3 PROVEEDOR=simulado docker compose up -d --wait agente
	@echo "Usa el proveedor simulado: la mala calidad se inyecta en él."

ollama: ## Modelo local: levanta Ollama, descarga el modelo (~1 GB la 1.ª vez) y usa PROVEEDOR=ollama
	docker compose --profile ollama up -d --wait ollama
	docker compose exec ollama ollama pull $${OLLAMA_MODELO:-qwen2.5:1.5b}
	PROVEEDOR=ollama docker compose up -d --wait agente
	@echo "El agente usa Ollama. 'make ollama-apagar' vuelve al simulado y libera la RAM."

ollama-apagar: ## Vuelve al simulado y detiene Ollama para liberar su RAM (los modelos se conservan)
	@# Primero el agente: si Ollama se apaga mientras el agente lo usa, cada /chat responde 503.
	PROVEEDOR=simulado docker compose up -d --wait agente
	docker compose --profile ollama stop ollama

claude: ## API de Claude: usa PROVEEDOR=claude (necesita ANTHROPIC_API_KEY en .env; cada respuesta cuesta dinero)
	@grep -qs '^ANTHROPIC_API_KEY=..*' .env || { echo "Falta ANTHROPIC_API_KEY en .env (mira .env.ejemplo)."; exit 1; }
	PROVEEDOR=claude docker compose up -d --wait agente
	@echo "El agente usa Claude. Cada respuesta cuesta dinero: 'make calma' vuelve al simulado."

# Guarda FERRETERIA_CARPETA en .env: así make caos, make claude, make calma y los demás siguen
# usando tu inventario real hasta que corras make ejemplo.
ferreteria: ## Conecta el agente a tu inventario real en solo lectura (CARPETA=carpeta de ferreteria.db)
	@test -n "$(CARPETA)" || { echo "Uso: make ferreteria CARPETA=/ruta/a/la/carpeta/donde/está/ferreteria.db"; exit 1; }
	@carpeta=$$(cd "$(CARPETA)" 2>/dev/null && pwd) && test -f "$$carpeta/ferreteria.db" || \
		{ echo "No encuentro ferreteria.db en $(CARPETA). Es la carpeta desde donde abres ferreteria_gui.py."; exit 1; }; \
	touch .env && sed -i '/^FERRETERIA_CARPETA=/d' .env && echo "FERRETERIA_CARPETA=$$carpeta" >> .env && \
	echo "Guardé FERRETERIA_CARPETA=$$carpeta en .env."
	PROVEEDOR=$(PROVEEDOR_ACTUAL) docker compose up -d --wait agente
	@echo "El agente lee tu inventario real en solo lectura. Pregúntale '¿cuánto vendí hoy?' en http://127.0.0.1:8030"
	@echo "'make ejemplo' vuelve a la base de ejemplo."

ejemplo: ## Vuelve a la base de ejemplo (quita FERRETERIA_CARPETA de .env)
	@touch .env && sed -i '/^FERRETERIA_CARPETA=/d' .env
	PROVEEDOR=$(PROVEEDOR_ACTUAL) docker compose up -d --wait agente

calma: ## Quita fallas, lentitud y mala calidad, y vuelve al proveedor simulado
	PROVEEDOR=simulado docker compose up -d --wait agente

alertas: ## Estado de cada alerta y últimas notificaciones recibidas
	python3 scripts/alertas.py estado

alerta-prueba: ## Envía una notificación de prueba (receptor local y Telegram si está activo)
	python3 scripts/alertas.py probar

telegram-chat: ## Muestra tu chat_id de Telegram (lee TELEGRAM_BOT_TOKEN de .env)
	python3 scripts/alertas.py telegram-chat

# Kubernetes local con k3d (fase 3). Siempre con --context k3d-torre: así nunca toca
# otro clúster que tengas configurado en kubectl. Ver docs/kubernetes.md.
K8S := kubectl --context k3d-torre
K8S_IMAGENES := torre-control-ia/agente:local torre-control-ia/evaluador:local torre-control-ia/consola:local

k8s-arriba: ## Crea el clúster k3d "torre" (si no existe), construye las imágenes y despliega la Torre
	@docker compose ps -q 2>/dev/null | grep -q . && { echo "Compose está arriba y usa los mismos puertos: corre 'make abajo' primero."; exit 1; } || true
	k3d cluster list torre >/dev/null 2>&1 || k3d cluster create --config deploy/k8s/k3d.yaml --wait
	docker compose build agente evaluador consola
	k3d image import --cluster torre $(K8S_IMAGENES)
	$(K8S) apply -k deploy/k8s/local
	@# La llave de /chat como Secret (nunca en el repositorio), si definiste AGENTE_LLAVE.
	@llave=$${AGENTE_LLAVE:-$$(grep -s '^AGENTE_LLAVE=' .env | cut -d= -f2-)}; \
	if [ -n "$$llave" ]; then \
	  $(K8S) -n torre create secret generic agente-acceso --from-literal=AGENTE_LLAVES="$$llave" \
	    --dry-run=client -o yaml | $(K8S) apply -f - ; \
	fi
	@# Las imágenes "local" no cambian de nombre al reconstruirlas: reinicia para que se usen.
	$(K8S) -n torre rollout restart deployment
	$(K8S) -n torre rollout status deployment --timeout=180s
	$(K8S) -n observabilidad rollout status deployment --timeout=300s
	@echo "Consola: http://127.0.0.1:8030   Agente: http://127.0.0.1:8010/docs   Grafana: http://127.0.0.1:3000"

k8s-estado: ## Pods, servicios y consumo de recursos del clúster
	$(K8S) get pods,svc,pvc -n torre -o wide
	$(K8S) get pods,svc,pvc -n observabilidad -o wide
	@$(K8S) top pods -A 2>/dev/null || true

k8s-humo: ## Prueba de humo de punta a punta contra el clúster
	HUMO_ENTORNO=k8s bash scripts/prueba_humo.sh

k8s-validar: ## Valida los manifiestos con kubeconform (lo mismo que el CI)
	kubectl kustomize deploy/k8s/local | kubeconform -strict -summary -kubernetes-version 1.35.0

k8s-abajo: ## Borra el clúster k3d "torre" (y todo lo que tenía)
	k3d cluster delete torre

abajo: ## Apaga todo (los datos de observabilidad se conservan)
	docker compose down

limpiar: ## Apaga todo y borra los datos de observabilidad
	docker compose down -v

.PHONY: ayuda venv pruebas evals dashboards consola consola-pruebas demo grabar-demo arriba trafico pico ataque locust comparar ollama ollama-apagar claude humo caos lento calma alertas alerta-prueba telegram-chat k8s-arriba k8s-estado k8s-humo k8s-validar k8s-abajo abajo limpiar
