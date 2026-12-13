# Roda o llm check num contêiner improvisado, pela ponte do host.
# Uso, na máquina do Podman: sh conteiner.sh <raiz do repositório> <arquivo de ambiente>
# O arquivo de ambiente traz LLM_PROVEDOR=ponte, LLM_MODEL, LLM_PONTE_URL e LLM_PONTE_TOKEN.
set -e
montagens=""
for p in src config agents mandates workflows pyproject.toml uv.lock README.md .python-version; do
  montagens="$montagens -v $1/$p:/repo/$p:ro"
done
sudo -n podman run --rm --env-file "$2" $montagens docker.io/library/python:3.11-slim sh -c '
  cp -r /repo /app && cd /app && pip install -q --root-user-action=ignore uv &&
  uv sync -q --frozen --no-dev && . .venv/bin/activate && plataforma llm check'
