# Vídeo da Plataforma de Agentes

[`@NOME@.mp4`](@NOME@.mp4): @DURACAO@, 1920x1080, narrado em português do Brasil. A legenda está em [`@NOME@.srt`](@NOME@.srt) e também dentro do MP4, com os capítulos.

O arquiteto Rafael usa a plataforma em dois cards de uma seguradora fictícia, a Horizonte Seguros:

- **SEG-1042, incompleto:** pede para agilizar o endosso de apólice auto, sem meta, volume nem critérios de aceite. O portão da curadoria não atende, e a revisão para em nove perguntas. Rafael responde “Não sei” à primeira, que continua aberta. Nada é entregue.
- **SEG-1057, completo:** pede o aviso de sinistro auto pelo aplicativo. O card e uma página do Confluence discordam no valor exato de R$ 8.000, e a plataforma mostra os dois trechos. Rafael decide o choque, as perguntas e as críticas, e o agente atualiza o ADR. Um segundo confronto das regras acha mais quatro pontos. Depois deles, Rafael aceita os artefatos e entrega.

## O que é real e o que é simulado

| Parte | Situação |
| --- | --- |
| Plataforma | Real: o código deste repositório, com banco novo. |
| Modelo | Real: Claude Code headless desta máquina, pela ponte, no nível forte. Custo registrado pela plataforma: US$ @CUSTO@. |
| Conversa, execuções, perguntas, críticas, confrontos, ADR e diagramas | Reais: escritos pelo modelo durante a gravação. |
| Respostas, correção e pedido de ajuste do arquiteto | Escritos para o vídeo, depois de ler o que o modelo perguntou. |
| Choque dos R$ 8.000 | Preparado para o vídeo: a página de alçadas foi escrita para discordar do card. Quem achou o choque foi o modelo. |
| Jira e Confluence | Simulados. A plataforma fala com o transporte falso, e as páginas vistas no vídeo mostram o que ele recebeu. |
| Empresa, pessoas, cards e catálogo de sistemas | Fictícios. |
| Voz | Sintética: Piper, `@VOZ@`. |

As esperas longas estão aceleradas, e a tela mostra quantas vezes. A gravação foi feita em blocos, com o mesmo banco. Algumas cenas da revisão foram gravadas de novo, a partir de cópias do banco, por erros do script e por um defeito visual corrigido na plataforma. O custo não inclui uma tentativa que falhou.

## Capítulos

@CAPITULOS@

## Como refazer

O modelo responde de outro jeito a cada execução. Por isso, as cenas marcadas com `# resultado real` no `roteiro.yaml` precisam ser revistas depois de cada gravação nova. No `gravar.py`, revise também `RESPOSTAS`, que traz o que Rafael responde a cada código, e os trechos procurados na tela.

1. Suba a ponte e a plataforma, com a porta do MCP em 8766:

   ```
   uv run python src/plataforma/modelo/ponte_claude.py --endereco 127.0.0.1 --porta-mcp 8766
   uv run --with pyyaml python scripts/video/servidor.py --limpar
   ```

2. Gere a narração, grave e monte:

   ```
   uv run --no-project --with piper-tts --with pyyaml python scripts/video/narrar.py
   uv run --with pyyaml python scripts/video/gravar.py
   uv run --no-project --with numpy --with pillow --with pyyaml python scripts/video/montar.py
   ```

Para gravar em blocos, use `--desde CENA` e `--ate CENA` no `gravar.py`. `folha.py` monta uma folha com os quadros de cada cena, e `asr.py` transcreve a narração e mede a diferença em relação ao roteiro. Os arquivos intermediários ficam em `data/video/`, fora do Git.
