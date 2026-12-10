# Atajos para el día a día. `make` sin argumentos muestra la ayuda.
.DEFAULT_GOAL := ayuda
VENV := agente/.venv
PY := $(VENV)/bin/python

ayuda: ## Muestra esta ayuda
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-15s %s\n", $$1, $$2}'

venv: ## Crea el entorno virtual local con las dependencias de desarrollo
	python3 -m venv $(VENV) && $(VENV)/bin/pip install -q -r agente/requirements-dev.txt

pruebas: ## Lint, formato y pruebas (lo mismo que el CI)
	$(VENV)/bin/ruff check . && $(VENV)/bin/ruff format --check .
	cd agente && .venv/bin/python -m pytest -q
	cd evaluador && $(CURDIR)/$(VENV)/bin/python -m pytest -q

dashboards: ## Regenera los dashboards JSON desde observabilidad/grafana/generar.py
	python3 observabilidad/grafana/generar.py

arriba: ## Levanta agente + observabilidad
	docker compose up -d --build --wait
	@echo "Agente: http://127.0.0.1:8010/docs   Grafana: http://127.0.0.1:3000"

trafico: ## Genera 2 minutos de tráfico (SEGUNDOS=300 make trafico para más)
	@# --no-deps: sin él, compose recrea el agente con la config por defecto y borra lo que puso make caos.
	docker compose --profile trafico run --rm --no-deps trafico

humo: ## Prueba de humo de punta a punta con el stack arriba
	bash scripts/prueba_humo.sh

caos: ## Reinicia el agente con 30 % de fallas en herramientas y 5 % en el modelo
	FALLA_HERRAMIENTA=0.3 FALLA_LLM=0.05 docker compose up -d --wait agente

lento: ## Reinicia el agente 3 veces más lento (dispara la alerta de latencia)
	LATENCIA_FACTOR=3 docker compose up -d --wait agente

degradar: ## Reinicia el agente con 30 % de respuestas de mala calidad (dispara la alerta de calidad)
	FALLA_CALIDAD=0.3 docker compose up -d --wait agente

calma: ## Quita la inyección de fallas, la lentitud y la mala calidad
	docker compose up -d --wait agente

alertas: ## Estado de cada alerta y últimas notificaciones recibidas
	python3 scripts/alertas.py estado

alerta-prueba: ## Envía una notificación de prueba (receptor local y Telegram si está activo)
	python3 scripts/alertas.py probar

telegram-chat: ## Muestra tu chat_id de Telegram (lee TELEGRAM_BOT_TOKEN de .env)
	python3 scripts/alertas.py telegram-chat

abajo: ## Apaga todo (los datos de observabilidad se conservan)
	docker compose down

limpiar: ## Apaga todo y borra los datos de observabilidad
	docker compose down -v

.PHONY: ayuda venv pruebas dashboards arriba trafico humo caos lento calma alertas alerta-prueba telegram-chat abajo limpiar
