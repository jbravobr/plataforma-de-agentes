# Roda o agente.py da 8.0M dentro do contêiner do conteiner.sh, pelo provedor ponte.
# Uso, na máquina do Podman: sh exec.sh <id do contêiner> <arquivo de ambiente>
# O arquivo de ambiente traz LLM_PROVEDOR=ponte, LLM_MODEL, LLM_PONTE_URL, LLM_PONTE_TOKEN,
# LLM_MCP_ENDERECO=0.0.0.0 e LLM_MCP_PORTA. O script sai com o código do agente.py.
sudo -n podman exec --env-file "$2" -w /app "$1" sh -c '
  . .venv/bin/activate &&
  echo "contêiner $(hostname): LLM_MCP_ENDERECO=$LLM_MCP_ENDERECO LLM_MCP_PORTA=$LLM_MCP_PORTA" &&
  python docs/evidencias/fase-8/provedores/agente.py'
