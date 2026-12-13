# Sobe um contêiner improvisado com a plataforma instalada, para rodar o executar_agente pela ponte.
# Uso, na máquina do Podman: sh conteiner.sh <raiz do repositório> <porta MCP>...
# Cada porta MCP é publicada como <porta>:<porta> na máquina do Podman. O WSL repassa o
# 127.0.0.1 do Windows para ela, e é por esse endereço que o claude do host chega ao servidor
# MCP do passo. O script imprime o id do contêiner. Rode o agente com exec.sh e pare com
# sudo -n podman rm -f <id>.
set -e
raiz=$1
shift
portas=""
for p in "$@"; do
  portas="$portas -p $p:$p"
done
montagens=""
for p in src config agents mandates workflows pyproject.toml uv.lock README.md .python-version \
  docs/evidencias/fase-8/provedores/agente.py; do
  montagens="$montagens -v $raiz/$p:/repo/$p:ro"
done
id=$(sudo -n podman run -d $portas $montagens docker.io/library/python:3.11-slim sleep 3600)
sudo -n podman exec "$id" sh -c '
  cp -r /repo /app && cd /app && pip install -q --root-user-action=ignore uv &&
  uv sync -q --frozen --no-dev' >&2
echo "$id"
