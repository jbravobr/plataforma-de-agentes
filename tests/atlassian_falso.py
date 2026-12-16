"""Um site Atlassian falso, local, com estado: Confluence (REST v2, e a v1 dos anexos) e Jira
(REST v3). Ele guarda as páginas, as versões, os anexos e os comentários, e registra cada chamada.
Os testes da entrega o usam no lugar do site; a prova real o sobe sozinho:

    uv run python tests/atlassian_falso.py --porta 8799 --pasta <pasta das evidências>

Fica compatível com a AtlassianFalsa de apoio.py: `respostas` responde a qualquer GET por caminho,
e `conta()` e `espacos()` preparam o Testar conexão e a lista de espaços."""

import argparse
import base64
import json
import re
import threading
from email.parser import BytesParser
from email.policy import HTTP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ESPACO = {"id": "65537", "key": "ARQ", "name": "Arquitetura"}


class AtlassianFalso:
    def __init__(self, espacos=(ESPACO,), pasta: Path | None = None, segredo: str | None = None):
        self.pedidos: list[dict] = []
        self.respostas: dict[str, tuple[int, object]] = {}
        self.espacos_v2 = list(espacos)
        self.paginas: dict[str, dict] = {}
        self.anexos: dict[str, dict[str, dict]] = {}
        self.comentarios: dict[str, list[dict]] = {}
        self.falhas: list[tuple[str, str, int, object]] = []
        """(método, regex do caminho, status, corpo): o próximo pedido que casa recebe a falha."""
        self.pasta = pasta
        self.segredo = segredo
        self._proximo = 1000
        self._trava = threading.Lock()
        falso = self

        class Atende(BaseHTTPRequestHandler):
            def _atender(self):
                with falso._trava:
                    status, corpo = falso._responder(self)
                dados = json.dumps(corpo, ensure_ascii=False).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(dados)))
                self.end_headers()
                self.wfile.write(dados)

            do_GET = do_POST = do_PUT = do_DELETE = _atender

            def log_message(self, *args):
                pass

        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Atende)
        self.url = f"http://127.0.0.1:{self.servidor.server_address[1]}"

    # --- preparo, como a AtlassianFalsa -------------------------------------------------------

    def conta(self, nome="Ana Arquiteta", paginas=42):
        eu = {"accountId": "1", "displayName": nome, "emailAddress": "ana@acme.com"}
        self.respostas["/rest/api/3/myself"] = (200, eu)
        self.respostas["/wiki/rest/api/search"] = (200, {"results": [], "totalSize": paginas})

    def falhar(self, metodo: str, caminho: str, status: int, corpo: object = None):
        self.falhas.append((metodo, caminho, status, corpo or {"message": "falhou"}))

    def chamadas(self, metodo: str | None = None) -> list[tuple[str, str]]:
        return [
            (p["metodo"], p["caminho"])
            for p in self.pedidos
            if metodo is None or p["metodo"] == metodo
        ]

    # --- o atendimento ----------------------------------------------------------------------

    def _id(self) -> str:
        self._proximo += 1
        return str(self._proximo)

    def _registrar(self, pedido: BaseHTTPRequestHandler, corpo: bytes) -> dict:
        partes = urlsplit(pedido.path)
        autorizacao = pedido.headers.get("Authorization", "")
        usuario = (
            base64.b64decode(autorizacao.split()[1]).decode()
            if autorizacao.startswith("Basic")
            else ""
        )
        tipo = pedido.headers.get("Content-Type", "")
        registro = {
            "metodo": pedido.command,
            "caminho": partes.path,
            "busca": parse_qs(partes.query),
            "usuario": usuario,
            "x_atlassian_token": pedido.headers.get("X-Atlassian-Token"),
            "tipo": tipo,
        }
        if tipo.startswith("multipart/form-data"):
            registro["partes"] = _partes(tipo, corpo)
        elif corpo:
            try:
                registro["json"] = json.loads(corpo)
            except ValueError:
                registro["bruto"] = corpo.decode(errors="replace")
        self.pedidos.append(registro)
        return registro

    def _responder(self, pedido: BaseHTTPRequestHandler) -> tuple[int, object]:
        tamanho = int(pedido.headers.get("Content-Length") or 0)
        registro = self._registrar(pedido, pedido.rfile.read(tamanho) if tamanho else b"")
        metodo, caminho = registro["metodo"], registro["caminho"]
        for falha in list(self.falhas):
            if falha[0] == metodo and re.fullmatch(falha[1], caminho):
                self.falhas.remove(falha)
                return falha[2], falha[3]
        resposta = self._rota(metodo, caminho, registro)
        self._guardar()
        return resposta

    def _rota(self, metodo: str, caminho: str, r: dict) -> tuple[int, object]:
        busca = {k: v[0] for k, v in r["busca"].items()}
        if metodo == "GET" and caminho == "/wiki/api/v2/spaces":
            chaves = busca.get("keys")
            achados = [
                e for e in self.espacos_v2 if chaves is None or e["key"] in chaves.split(",")
            ]
            if chaves is None and caminho in self.respostas:
                return self.respostas[caminho]
            return 200, {"results": achados, "_links": {}}
        if m := re.fullmatch(r"/wiki/api/v2/spaces/([^/]+)/pages", caminho):
            doespaco = [p for p in self.paginas.values() if p["spaceId"] == m.group(1)]
            return 200, {"results": [_vista(p) for p in doespaco], "_links": {}}
        if caminho == "/wiki/api/v2/pages" and metodo == "GET":
            achadas = [
                p
                for p in self.paginas.values()
                if p["spaceId"] == busca.get("space-id") and p["title"] == busca.get("title")
            ]
            return 200, {"results": [_vista(p) for p in achadas], "_links": {}}
        if caminho == "/wiki/api/v2/pages" and metodo == "POST":
            return self._criar(r["json"])
        if m := re.fullmatch(r"/wiki/api/v2/pages/(\d+)", caminho):
            pagina = self.paginas.get(m.group(1))
            if pagina is None:
                return 404, {"errors": [{"status": 404, "title": "Not Found"}]}
            if metodo == "GET":
                return 200, _vista(pagina)
            if metodo == "PUT":
                return self._atualizar(pagina, r["json"])
        if m := re.fullmatch(r"/wiki/rest/api/content/(\d+)/child/attachment", caminho):
            if m.group(1) not in self.paginas:
                return 404, {"message": "No content with id"}
            if r.get("x_atlassian_token") != "no-check":
                return 403, {"message": "XSRF check failed"}
            return self._anexar(m.group(1), r["partes"])
        comentar = re.fullmatch(r"/rest/api/3/issue/([^/]+)/comment", caminho)
        if metodo == "POST" and comentar:
            comentario = {"id": self._id(), "body": r["json"]["body"], "versoes": 1}
            self.comentarios.setdefault(comentar.group(1), []).append(comentario)
            return 201, {"id": comentario["id"], "self": f"{self.url}{caminho}/{comentario['id']}"}
        if m := re.fullmatch(r"/rest/api/3/issue/([^/]+)/comment/(\d+)", caminho):
            achado = next(
                (c for c in self.comentarios.get(m.group(1), []) if c["id"] == m.group(2)), None
            )
            if achado is None:
                return 404, {"errorMessages": ["Can not find a comment for the id"]}
            achado["body"] = r["json"]["body"]
            achado["versoes"] += 1
            return 200, {"id": achado["id"], "self": f"{self.url}{caminho}"}
        return self.respostas.get(caminho, (404, {"message": "não achei"}))

    def _criar(self, corpo: dict) -> tuple[int, object]:
        if any(
            p["spaceId"] == corpo["spaceId"] and p["title"] == corpo["title"]
            for p in self.paginas.values()
        ):
            return 400, {
                "errors": [
                    {
                        "status": 400,
                        "title": "A page with this title already exists: A page already exists "
                        "with the same TITLE in this space",
                    }
                ]
            }
        pagina = {
            "id": self._id(),
            "title": corpo["title"],
            "spaceId": corpo["spaceId"],
            "parentId": corpo.get("parentId"),
            "corpo": corpo["body"]["value"],
            "representacao": corpo["body"]["representation"],
            "versao": 1,
        }
        self.paginas[pagina["id"]] = pagina
        return 200, _vista(pagina)

    def _atualizar(self, pagina: dict, corpo: dict) -> tuple[int, object]:
        if corpo["version"]["number"] != pagina["versao"] + 1:
            return 409, {"errors": [{"status": 409, "title": "Version must be incremented"}]}
        pagina.update(
            title=corpo["title"],
            corpo=corpo["body"]["value"],
            representacao=corpo["body"]["representation"],
            versao=corpo["version"]["number"],
        )
        if corpo.get("parentId"):
            pagina["parentId"] = corpo["parentId"]
        return 200, _vista(pagina)

    def _anexar(self, pagina: str, partes: list[dict]) -> tuple[int, object]:
        arquivo = next(p for p in partes if p["nome"] == "file")
        anexos = self.anexos.setdefault(pagina, {})
        antes = anexos.get(arquivo["arquivo"])
        anexos[arquivo["arquivo"]] = {
            "dados": arquivo["dados"],
            "tipo": arquivo["tipo"],
            "versoes": 1 + (antes["versoes"] if antes else 0),
        }
        return 200, {"results": [{"id": f"att{self._id()}", "title": arquivo["arquivo"]}]}

    def _guardar(self) -> None:
        """Na prova real, grava o que o falso recebeu, sem o token."""
        if self.pasta is None:
            return
        self.pasta.mkdir(parents=True, exist_ok=True)
        pedidos = [self._sem_segredo(p) for p in self.pedidos]
        (self.pasta / "pedidos.json").write_text(
            json.dumps(pedidos, ensure_ascii=False, indent=1, default=str), encoding="utf-8"
        )
        for pagina in self.paginas.values():
            nome = f"pagina-{pagina['id']}-v{pagina['versao']}.xhtml"
            (self.pasta / nome).write_text(pagina["corpo"], encoding="utf-8")
            for arquivo, anexo in self.anexos.get(pagina["id"], {}).items():
                (self.pasta / f"anexo-{pagina['id']}-{arquivo}").write_bytes(anexo["dados"])
        for chave, comentarios in self.comentarios.items():
            for c in comentarios:
                (self.pasta / f"comentario-{chave}-{c['id']}.json").write_text(
                    json.dumps(c["body"], ensure_ascii=False, indent=1), encoding="utf-8"
                )

    def _sem_segredo(self, pedido: dict) -> dict:
        texto = json.dumps(
            {
                **pedido,
                "partes": [{**p, "dados": len(p["dados"])} for p in pedido.get("partes", [])],
            },
            ensure_ascii=False,
            default=str,
        )
        if self.segredo:
            texto = texto.replace(self.segredo, "***")
        return json.loads(texto)


def _vista(pagina: dict) -> dict:
    return {
        "id": pagina["id"],
        "title": pagina["title"],
        "spaceId": pagina["spaceId"],
        "parentId": pagina["parentId"],
        "status": "current",
        "version": {"number": pagina["versao"]},
        "_links": {"webui": f"/spaces/ARQ/pages/{pagina['id']}"},
    }


def _partes(tipo: str, corpo: bytes) -> list[dict]:
    mensagem = BytesParser(policy=HTTP).parsebytes(f"Content-Type: {tipo}\r\n\r\n".encode() + corpo)
    return [
        {
            "nome": parte.get_param("name", header="content-disposition"),
            "arquivo": parte.get_filename(),
            "tipo": parte.get_content_type(),
            "dados": parte.get_payload(decode=True),
        }
        for parte in mensagem.iter_parts()
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description="Sobe o Atlassian falso local.")
    parser.add_argument("--porta", type=int, default=0)
    parser.add_argument("--pasta", type=Path, required=True)
    parser.add_argument("--segredo", default=None, help="o token a mascarar nas evidências")
    parser.add_argument(
        "--card", type=Path, action="append", default=[], help="JSON de um card do Jira (v3)"
    )
    opcoes = parser.parse_args()
    falso = AtlassianFalso(pasta=opcoes.pasta, segredo=opcoes.segredo)
    falso.servidor.server_close()
    falso.servidor = ThreadingHTTPServer(
        ("127.0.0.1", opcoes.porta), falso.servidor.RequestHandlerClass
    )
    falso.url = f"http://127.0.0.1:{falso.servidor.server_address[1]}"
    falso.conta()
    for arquivo in opcoes.card:
        card = json.loads(arquivo.read_text(encoding="utf-8"))
        falso.respostas[f"/rest/api/3/issue/{card['key']}"] = (200, card)
    print(f"Atlassian falso em {falso.url}", flush=True)
    falso.servidor.serve_forever()


if __name__ == "__main__":
    main()
