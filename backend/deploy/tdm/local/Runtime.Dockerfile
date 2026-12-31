FROM postgres:18.7-trixie
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && python3 -m venv /opt/crystal \
    && useradd --uid 10002 --create-home crystal
ENV PATH="/opt/crystal/bin:/usr/lib/postgresql/18/bin:${PATH}" \
    HOME="/home/crystal" PYTHONUNBUFFERED="1" PYTHONDONTWRITEBYTECODE="1"
WORKDIR /app/backend
COPY pyproject.toml ./
COPY app ./app
COPY migrations_core ./migrations_core
COPY migrations_tenant ./migrations_tenant
COPY alembic-core.ini alembic-tenant.ini ./
COPY deploy/tdm ./deploy/tdm
RUN pip install --no-cache-dir .
USER 10002:10002
ENTRYPOINT []
CMD ["python", "-m", "deploy.tdm.local.inspect_package"]
