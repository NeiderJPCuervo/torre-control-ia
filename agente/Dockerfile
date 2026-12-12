# Imagen del agente. Python 3.12 por compatibilidad de las librerías de OpenTelemetry.
# Fijada por digest: la etiqueta 3.12-slim se mueve con cada parche, el digest no.
# Dependabot propone el digest nuevo cada semana (ver docs/seguridad.md).
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Primero las dependencias: si solo cambia el código, Docker reutiliza esta capa.
COPY requirements.txt .
RUN pip install --root-user-action=ignore -r requirements.txt

COPY costos.toml .
COPY app ./app

# Usuario sin privilegios: si alguien compromete la app, no es root en el contenedor.
# gasto/ guarda el gasto del día (tope diario); en compose es un volumen y sobrevive a los reinicios.
RUN useradd --create-home --uid 10001 agente && mkdir -p datos gasto && chown agente datos gasto
USER agente

EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/salud', timeout=2)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
