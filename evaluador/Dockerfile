# Imagen del evaluador. Usa las mismas versiones fijadas que el agente
# (agente/requirements.txt), que compose le pasa como contexto adicional "agente".
# Fijada por digest: la etiqueta 3.12-slim se mueve con cada parche, el digest no.
# Dependabot propone el digest nuevo cada semana (ver docs/seguridad.md).
FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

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
