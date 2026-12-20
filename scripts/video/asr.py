"""Verificação da narração por reconhecimento de fala local (faster-whisper), sem rede depois do download do modelo.

Dois modos:

- `cenas PASTA`: transcreve cada WAV de uma narração (saída do narrar.py) e compara com o texto do roteiro.
  Mostra a taxa de erro por palavra (WER) e cada trecho em que o ouvido difere do escrito.
- `final MP4 CENAS_JSON`: transcreve o áudio do vídeo montado inteiro e confere, por cena, se a fala começa
  dentro da janela da cena, se não invade a cena seguinte e quanto o texto ouvido bate com o roteiro.

Uso:
    uv run --no-project --with faster-whisper --with numpy --with pyyaml python scripts/video/asr.py cenas data/video/narracao/pt_BR-cadu-medium
    uv run --no-project --with faster-whisper --with numpy --with pyyaml python scripts/video/asr.py final docs/video/plataforma-de-agentes-tour.mp4 data/video/montagem/cenas.json

O relatório vai para asr.json, ao lado da entrada.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

import numpy as np

TAXA = 16000


def carregar(arquivo: Path) -> np.ndarray:
    """Decodifica com o ffmpeg para 16 kHz mono. O av da faster-whisper falha com algumas versões."""
    bruto = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(arquivo),
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(TAXA),
            "-f",
            "s16le",
            "-",
        ],
        capture_output=True,
        check=True,
    ).stdout
    return np.frombuffer(bruto, np.int16).astype(np.float32) / 32768.0


def palavras(texto: str) -> list[str]:
    """Minúsculas, sem acento nem pontuação: compara o que se ouve, não a grafia."""
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFKD", texto.casefold()) if not unicodedata.combining(c)
    )
    return re.findall(r"[a-z0-9]+", sem_acento)


def comparar(esperado: str, ouvido: str) -> dict:
    a, b = palavras(esperado), palavras(ouvido)
    erros = 0
    trechos = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        erros += max(i2 - i1, j2 - j1)
        trechos.append({"escrito": " ".join(a[i1:i2]), "ouvido": " ".join(b[j1:j2])})
    return {"wer": round(erros / max(len(a), 1), 3), "palavras": len(a), "diferencas": trechos}


def modelo(nome: str):
    from faster_whisper import WhisperModel

    return WhisperModel(nome, device="cpu", compute_type="int8")


def transcrever(m, audio: np.ndarray, palavras_ts: bool = False) -> list[dict]:
    segmentos, _ = m.transcribe(
        audio, language="pt", beam_size=5, word_timestamps=palavras_ts, vad_filter=palavras_ts
    )
    saida = []
    for s in segmentos:
        item = {
            "inicio": round(float(s.start), 2),
            "fim": round(float(s.end), 2),
            "texto": s.text.strip(),
        }
        if palavras_ts and s.words:
            item["palavras"] = [
                {
                    "inicio": round(float(w.start), 2),
                    "fim": round(float(w.end), 2),
                    "texto": w.word.strip(),
                }
                for w in s.words
            ]
        saida.append(item)
    return saida


def verificar_cenas(pasta: Path, nome_modelo: str) -> int:
    narracao = json.loads((pasta / "narracao.json").read_text(encoding="utf-8"))
    m = modelo(nome_modelo)
    relatorio = []
    for cena in narracao["cenas"]:
        texto = " ".join(f["texto"] for f in cena["frases"] + cena.get("comentarios", []))
        ouvido = " ".join(s["texto"] for s in transcrever(m, carregar(pasta / cena["arquivo"])))
        r = {"cena": cena["id"], **comparar(texto, ouvido), "ouvido": ouvido}
        relatorio.append(r)
        print(f"{cena['id']:<20} WER {r['wer']:.3f}")
        for d in r["diferencas"]:
            print(f"    escrito: {d['escrito']!r:<40} ouvido: {d['ouvido']!r}")
    total = sum(r["wer"] * r["palavras"] for r in relatorio) / sum(r["palavras"] for r in relatorio)
    print(f"WER total {total:.3f} ({narracao['voz']}, modelo {nome_modelo})")
    (pasta / "asr.json").write_text(
        json.dumps({"voz": narracao["voz"], "modelo": nome_modelo, "wer_total": round(total, 4),
                    "cenas": relatorio}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )  # fmt: skip
    return 0


def verificar_final(mp4: Path, cenas_json: Path, nome_modelo: str) -> int:
    """Para cada cena da montagem: a primeira palavra ouvida cai dentro da janela da cena, a última termina
    antes da próxima cena e o texto ouvido na janela bate com o roteiro."""
    cenas = json.loads(cenas_json.read_text(encoding="utf-8"))["cenas"]
    segmentos = transcrever(modelo(nome_modelo), carregar(mp4), palavras_ts=True)
    todas = [w for s in segmentos for w in s.get("palavras", [])]
    relatorio = []
    falhas = 0
    for c in cenas:
        janela = [w for w in todas if c["inicio"] <= (w["inicio"] + w["fim"]) / 2 < c["fim"]]
        ouvido = " ".join(w["texto"] for w in janela)
        r = {"cena": c["id"], "inicio": c["inicio"], "fim": c["fim"], "fala_inicio": c["fala_inicio"],
             **comparar(c["texto"], ouvido)}  # fmt: skip
        r["primeira_palavra"] = janela[0]["inicio"] if janela else None
        r["ultima_palavra"] = janela[-1]["fim"] if janela else None
        dentro = bool(janela) and abs(r["primeira_palavra"] - c["fala_inicio"]) < 1.5
        cabe = bool(janela) and r["ultima_palavra"] <= c["fim"] + 0.3
        r["ok"] = bool(dentro and cabe and r["wer"] < 0.25)
        falhas += not r["ok"]
        relatorio.append(r)
        marca = "ok" if r["ok"] else "FALHA"
        print(f"{marca:<5} {c['id']:<20} cena {c['inicio']:7.1f}-{c['fim']:7.1f}  fala {r['primeira_palavra']}"
              f"-{r['ultima_palavra']}  WER {r['wer']:.3f}")  # fmt: skip
    total = sum(r["wer"] * r["palavras"] for r in relatorio) / sum(r["palavras"] for r in relatorio)
    print(f"WER total {total:.3f}; {falhas} cena(s) com falha")
    saida = cenas_json.with_name("asr.json")
    saida.write_text(
        json.dumps({"modelo": nome_modelo, "wer_total": round(total, 4), "falhas": falhas, "cenas": relatorio},
                   ensure_ascii=False, indent=1),
        encoding="utf-8",
    )  # fmt: skip
    return 1 if falhas else 0


def main() -> int:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = args.add_subparsers(dest="modo", required=True)
    a = sub.add_parser("cenas")
    a.add_argument("pasta", type=Path)
    a.add_argument("--modelo", default="small")
    b = sub.add_parser("final")
    b.add_argument("mp4", type=Path)
    b.add_argument("cenas_json", type=Path)
    b.add_argument("--modelo", default="medium")
    opcoes = args.parse_args()
    if opcoes.modo == "cenas":
        return verificar_cenas(opcoes.pasta, opcoes.modelo)
    return verificar_final(opcoes.mp4, opcoes.cenas_json, opcoes.modelo)


if __name__ == "__main__":
    sys.exit(main())
