# A web compilada, o ambiente Python e a imagem final, que roda sem root.

FROM docker.io/library/node:26-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM docker.io/library/python:3.11-slim AS python
RUN pip install --no-cache-dir --root-user-action=ignore uv==0.13.14
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src/ src/
RUN uv sync --frozen --no-dev --no-editable

FROM docker.io/library/python:3.11-slim
RUN useradd --uid 1000 --create-home plataforma \
    && install -d -o plataforma -g plataforma -m 700 /dados
COPY --from=python /app/.venv /app/.venv
COPY --from=web /web/dist /app/web
ENV PATH=/app/.venv/bin:$PATH PLATAFORMA_DADOS=/dados PLATAFORMA_WEB=/app/web
USER plataforma
WORKDIR /app
VOLUME /dados
EXPOSE 8000 8766
HEALTHCHECK --interval=30s --timeout=5s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/saude')"
CMD ["python", "-m", "plataforma", "--host", "0.0.0.0", "--porta", "8000"]
