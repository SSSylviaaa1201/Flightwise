FROM python:3.12-slim
WORKDIR /app
COPY requirements.lock ./
ARG PIP_FIND_LINKS
ARG PIP_NO_INDEX
ARG PIP_TRUSTED_HOST
RUN --mount=type=cache,target=/root/.cache/pip pip install --disable-pip-version-check -r requirements.lock && useradd --create-home app
COPY platform_core platform_core
COPY services/__init__.py services/__init__.py
COPY services/analytics services/analytics
RUN mkdir -p /app/runtime && chown -R app:app /app
USER app
EXPOSE 8000
CMD ["uvicorn","services.analytics.main:app","--host","0.0.0.0","--port","8000"]
