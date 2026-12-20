# Vídeo da Plataforma de Agentes

[`@NOME@.mp4`](@NOME@.mp4): @DURACAO@, 1920x1080, narrado em português do Brasil. A legenda está em [`@NOME@.srt`](@NOME@.srt) e também dentro do MP4, com os capítulos.

O arquiteto Rafael usa a plataforma em dois cards de uma seguradora fictícia, a Horizonte Seguros:

- **SEG-1042, incompleto:** pede para agilizar o endosso de apólice auto, sem meta, volume nem critérios de aceite. O portão da curadoria não atende, e a revisão para em sete perguntas para a área de negócio. Nada é entregue.
- **SEG-1057, completo:** pede o aviso de sinistro auto pelo aplicativo. Rafael responde a oito perguntas, confere seis suposições, pede dois ajustes, aceita os artefatos e entrega.

## O que é real e o que é simulado

| Parte | Situação |
| --- | --- |
| Plataforma | Real: o código deste repositório, com banco novo. |
| Modelo | Real: Claude Code headless desta máquina, pela ponte, no nível forte. Custo registrado pela plataforma: US$ @CUSTO@. |
| Conversa, execuções, perguntas, críticas, ADR, diagramas e ajustes | Reais: escritos pelo modelo durante a gravação. |
| Respostas, correção e pedidos de ajuste do arquiteto | Escritos para o vídeo, depois de ler o que o modelo perguntou. |
| Jira e Confluence | Simulados. A plataforma fala com o transporte falso, e as páginas vistas no vídeo mostram o que ele recebeu. |
| Empresa, pessoas, cards e catálogo de sistemas | Fictícios. |
| Voz | Sintética: Piper, `@VOZ@`. |

As esperas longas estão aceleradas, e a tela mostra quantas vezes. A gravação foi feita em blocos, na mesma sessão da plataforma.

## Capítulos

@CAPITULOS@

## Como refazer

O modelo responde de outro jeito a cada execução. Por isso, as cenas marcadas com `# resultado real` no `roteiro.yaml` precisam ser revistas depois de cada gravação nova.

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
