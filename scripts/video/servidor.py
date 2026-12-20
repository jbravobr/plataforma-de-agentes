"""Sobe a plataforma real para o vídeo, com Jira e Confluence simulados.

O LLM é o Claude Code desta máquina: o gravar.py o escolhe na tela, pela ponte. O simulado atende a mesma API que os
testes usam (tests/atlassian_falso.py), com os cards e as páginas do cards.yaml. Uma segunda porta mostra o card e a
página publicada como um leitor os veria, com o aviso de que são simulados.

Uso: uv run --with pyyaml python scripts/video/servidor.py [--limpar]
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import uvicorn
import yaml

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
sys.path[:0] = [str(RAIZ / "tests"), str(RAIZ / "src")]

from atlassian_falso import AtlassianFalso  # noqa: E402

from plataforma.app import criar_app  # noqa: E402
from plataforma.modelo.servidor_mcp import Escuta  # noqa: E402

PORTA, PORTA_MCP, PORTA_VISTA = 8000, 8766, 8012


class Simulado(AtlassianFalso):
    """O falso dos testes mais a busca e a leitura de páginas do Confluence."""

    def __init__(self, conteudo: dict, pasta: Path):
        super().__init__(
            espacos=({"id": "65537", "key": "ARQ", "name": "Arquitetura"},), pasta=pasta
        )
        self.conteudo = conteudo
        self.conta(nome="Rafael Nunes", paginas=len(conteudo["paginas"]))
        self.respostas["/rest/api/3/myself"][1]["emailAddress"] = "rafael.nunes@horizonte.example"
        for card in conteudo["cards"]:
            self.respostas[f"/rest/api/3/issue/{card['chave']}"] = (200, issue(card))

    def _rota(self, metodo: str, caminho: str, r: dict) -> tuple[int, object]:
        espaco = {"key": "ARQ"}
        if metodo == "GET" and caminho == "/wiki/rest/api/content/search":
            termos = re.search(r'text ~ "([^"]*)"', r["busca"]["cql"][0])
            palavras = [
                p for p in re.findall(r"\w+", (termos[1] if termos else "").lower()) if len(p) > 3
            ]
            achadas = [
                p
                for p in self.conteudo["paginas"]
                if any(t in (p["titulo"] + p["html"]).lower() for t in palavras)
            ]
            return 200, {
                "results": [{"id": p["id"], "title": p["titulo"], "space": espaco} for p in achadas]
            }
        if metodo == "GET" and (m := re.fullmatch(r"/wiki/rest/api/content/(\d+)", caminho)):
            for p in self.conteudo["paginas"]:
                if p["id"] == m[1]:
                    corpo = {"storage": {"value": p["html"]}}
                    return 200, {
                        "id": p["id"],
                        "title": p["titulo"],
                        "space": espaco,
                        "body": corpo,
                    }
        return super()._rota(metodo, caminho, r)


def texto_adf(texto: str) -> dict:
    return {"type": "paragraph", "content": [{"type": "text", "text": texto}]}


def adf(linhas: list[str]) -> dict:
    blocos: list[dict] = []
    for linha in linhas:
        if linha.startswith("## "):
            titulo = [{"type": "text", "text": linha[3:]}]
            blocos.append({"type": "heading", "attrs": {"level": 2}, "content": titulo})
        elif linha.startswith("- "):
            if not blocos or blocos[-1]["type"] != "bulletList":
                blocos.append({"type": "bulletList", "content": []})
            blocos[-1]["content"].append({"type": "listItem", "content": [texto_adf(linha[2:])]})
        else:
            blocos.append(texto_adf(linha))
    return {"type": "doc", "version": 1, "content": blocos}


def issue(card: dict) -> dict:
    comentarios = [
        {
            "author": {"displayName": quem},
            "created": "2026-12-16T10:00:00.000-0300",
            "body": adf([fala]),
        }
        for quem, fala in card["comentarios"]
    ]
    return {
        "key": card["chave"],
        "fields": {
            "summary": card["titulo"],
            "status": {"name": card["estado"]},
            "issuetype": {"name": card["tipo"]},
            "priority": {"name": card["prioridade"]},
            "labels": card["etiquetas"],
            "description": adf(card["corpo"]),
            "comment": {"comments": comentarios},
            "issuelinks": [],
        },
    }


# --- as telas simuladas, só para quem assiste --------------------------------------------------

ESTILO = """body{margin:0;font:18px/1.55 "Segoe UI",system-ui,sans-serif;color:#1d2433;background:#f3f4f7}
.aviso{background:#3b3f4a;color:#fff;padding:10px 40px;font-size:16px}
main{max-width:1180px;margin:32px auto;background:#fff;border:1px solid #d5d9e2;border-radius:6px;padding:36px 48px}
h1{font-size:32px;margin:4px 0 18px}h2{font-size:21px;margin:22px 0 6px}ul{margin:4px 0;padding-left:24px}p{margin:6px 0}
.chave{color:#56607a;font-weight:600}.meta{display:flex;gap:28px;color:#56607a;border-bottom:1px solid #d5d9e2;
padding-bottom:16px}.meta b{color:#1d2433}.com{border-top:1px solid #d5d9e2;padding:12px 0}img{max-width:100%}
table{border-collapse:collapse}td,th{border:1px solid #d5d9e2;padding:6px 10px;text-align:left}"""


def folha(titulo: str, aviso: str, corpo: str) -> bytes:
    return (
        f'<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8"><title>{html.escape(titulo)}</title>'
        f'<style>{ESTILO}</style></head><body><div class="aviso">{aviso}</div><main>{corpo}</main></body></html>'
    ).encode()


def html_do_adf(no: dict) -> str:
    filhos = "".join(html_do_adf(f) for f in no.get("content", []))
    if no["type"] == "text":
        texto = html.escape(no["text"])
        link = next((m["attrs"]["href"] for m in no.get("marks", []) if m["type"] == "link"), None)
        return f'<a href="{html.escape(link)}">{texto}</a>' if link else texto
    tags = {
        "paragraph": "p",
        "heading": "h2",
        "bulletList": "ul",
        "orderedList": "ol",
        "listItem": "li",
    }
    tag = tags.get(no["type"])
    return f"<{tag}>{filhos}</{tag}>" if tag else filhos


def tela_do_card(falso: Simulado, chave: str) -> bytes:
    card = next(c for c in falso.conteudo["cards"] if c["chave"] == chave)
    comentarios = "".join(
        f'<div class="com"><b>{html.escape(q)}</b><p>{html.escape(f)}</p></div>'
        for q, f in card["comentarios"]
    ) + "".join(
        f'<div class="com" id="publicado"><b>Rafael Nunes, pela plataforma</b>{html_do_adf(c["body"])}</div>'
        for c in falso.comentarios.get(chave, [])
    )
    corpo = (
        f'<span class="chave">{chave}</span><h1>{html.escape(card["titulo"])}</h1><div class="meta">'
        f"<span>Tipo <b>{card['tipo']}</b></span><span>Prioridade <b>{card['prioridade']}</b></span>"
        f"<span>Estado <b>{card['estado']}</b></span><span>Relatora <b>{html.escape(card['relator'])}</b></span></div>"
        f'<section id="descricao">{html_do_adf(adf(card["corpo"]))}</section>'
        f'<section id="comentarios"><h2>Comentários</h2>{comentarios}</section>'
    )
    return folha(chave, "Jira simulado para esta gravação. A Horizonte Seguros é fictícia.", corpo)


def tela_da_pagina(falso: Simulado, id_: str) -> bytes:
    pagina = falso.paginas[id_]
    corpo = re.sub(
        r'<ac:image[^>]*>\s*<ri:attachment ri:filename="([^"]+)"\s*/>.*?</ac:image>',
        rf'<img src="/anexo/{id_}/\1" alt="Diagrama">',
        pagina["corpo"],
        flags=re.S,
    )
    cabeca = f'<span class="chave">Arquitetura</span><h1>{html.escape(pagina["title"])}</h1>'
    return folha(pagina["title"], "Confluence simulado para esta gravação.", cabeca + corpo)


def vista(falso: Simulado) -> ThreadingHTTPServer:
    class Vista(BaseHTTPRequestHandler):
        def do_GET(self):
            partes = self.path.strip("/").split("/")
            tipo = "text/html; charset=utf-8"
            try:
                if partes[0] == "browse":
                    dados = tela_do_card(falso, partes[1])
                elif partes[0] == "pagina":
                    dados = tela_da_pagina(
                        falso, partes[1] if len(partes) > 1 else list(falso.paginas)[-1]
                    )
                elif partes[0] == "anexo":
                    tipo, dados = "image/png", falso.anexos[partes[1]][partes[2]]["dados"]
                else:
                    raise KeyError(self.path)
            except (KeyError, IndexError, StopIteration):
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(dados)))
            self.end_headers()
            self.wfile.write(dados)

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer(("127.0.0.1", PORTA_VISTA), Vista)


def main() -> None:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--dados", type=Path, default=RAIZ / "data" / "video" / "dados")
    args.add_argument("--limpar", action="store_true", help="começa com a plataforma vazia")
    o = args.parse_args()
    if o.limpar and o.dados.exists():
        shutil.rmtree(o.dados)
    conteudo = yaml.safe_load((AQUI / "cards.yaml").read_text(encoding="utf-8"))
    falso = Simulado(conteudo, RAIZ / "data" / "video" / "atlassian")
    for servidor in (falso.servidor, vista(falso)):
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
    app = criar_app(
        o.dados,
        RAIZ / "web" / "dist",
        lambda site: falso.url,
        escuta_mcp=Escuta("127.0.0.1", PORTA_MCP),
    )
    print(
        json.dumps({"plataforma": PORTA, "vista": PORTA_VISTA, "atlassian": falso.url}), flush=True
    )
    uvicorn.run(app, host="127.0.0.1", port=PORTA, log_level="warning")


if __name__ == "__main__":
    main()
