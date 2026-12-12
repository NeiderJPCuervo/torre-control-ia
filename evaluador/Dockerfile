# Imagen del evaluador. Usa las mismas versiones fijadas que el agente
# (agente/requirements.txt), que compose le pasa como contexto adicional "agente".
# Fijada por digest: la etiqueta 3.12-slim se mueve con cada parche, el digest no.
# Dependabot propone el digest nuevo cada semana (ver docs/seguridad.md).
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY --from=agente requirements.txt .
RUN pip install --root-user-action=ignore -r requirements.txt

COPY app ./app

# Usuario sin privilegios.
RUN useradd --create-home --uid 10001 evaluador
USER evaluador

CMD ["python", "-m", "app.main"]
