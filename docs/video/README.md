# Vídeo da Plataforma de Agentes

[`plataforma-de-agentes-tour.mp4`](plataforma-de-agentes-tour.mp4): 11:22, 1920x1080, narrado em português do Brasil. A legenda está em [`plataforma-de-agentes-tour.srt`](plataforma-de-agentes-tour.srt) e também dentro do MP4, com os capítulos.

O arquiteto Rafael usa a plataforma em dois cards de uma seguradora fictícia, a Horizonte Seguros:

- **SEG-1042, incompleto:** pede para agilizar o endosso de apólice auto, sem meta, volume nem critérios de aceite. O portão da curadoria não atende, e a revisão para em sete perguntas para a área de negócio. Nada é entregue.
- **SEG-1057, completo:** pede o aviso de sinistro auto pelo aplicativo. Rafael responde a oito perguntas, confere seis suposições, pede dois ajustes, aceita os artefatos e entrega.

## O que é real e o que é simulado

| Parte | Situação |
| --- | --- |
| Plataforma | Real: o código deste repositório, com banco novo. |
| Modelo | Real: Claude Code headless desta máquina, pela ponte, no nível forte. Custo registrado pela plataforma: US$ 2,70. |
| Conversa, execuções, perguntas, críticas, ADR, diagramas e ajustes | Reais: escritos pelo modelo durante a gravação. |
| Respostas, correção e pedidos de ajuste do arquiteto | Escritos para o vídeo, depois de ler o que o modelo perguntou. |
| Jira e Confluence | Simulados. A plataforma fala com o transporte falso, e as páginas vistas no vídeo mostram o que ele recebeu. |
| Empresa, pessoas, cards e catálogo de sistemas | Fictícios. |
| Voz | Sintética: Piper, `pt_BR-cadu-medium`. |

As esperas longas estão aceleradas, e a tela mostra quantas vezes. A gravação foi feita em blocos, na mesma sessão da plataforma.

## Capítulos

| 00:00 | Abertura |
| 00:27 | Tema claro e tema escuro |
| 00:38 | Escolher o modelo de linguagem |
| 01:10 | Conectar o Jira e o Confluence |
| 01:28 | Mandates, as regras da casa |
| 01:59 | Uma skill de sinistros |
| 02:21 | Três agentes |
| 02:51 | O workflow |
| 03:16 | O card incompleto |
| 03:39 | Perguntar a um agente |
| 04:02 | Disparar sobre o card incompleto |
| 04:27 | O portão não atende |
| 04:59 | O que falta no card |
| 05:13 | Parar antes de entregar |
| 05:35 | O card completo |
| 06:05 | Disparar sobre o card completo |
| 06:38 | Um card bom, um desenho com falhas |
| 07:15 | Responder às perguntas |
| 07:42 | Conferir as suposições |
| 08:00 | O ADR e o diagrama |
| 08:28 | Pedir um ajuste no ADR |
| 09:02 | Pedir um ajuste no diagrama |
| 09:26 | O que mudou no ADR |
| 09:48 | Aceitar os artefatos |
| 10:11 | Entregar |
| 10:28 | A página e o comentário |
| 10:45 | No celular |
| 10:54 | Encerramento |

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
