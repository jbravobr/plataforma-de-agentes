"""Narração pt-BR do tour: o roteiro.yaml vira um WAV por cena, com o Piper, offline.

Cada frase é sintetizada à parte, para a legenda ter o tempo exato de cada frase. O texto do roteiro é a
legenda; o Piper recebe a forma falada, com os termos de `pronuncia` trocados. Nenhum texto sai da máquina: a
única rede é o download da voz, na primeira vez, do repositório público rhasspy/piper-voices.

Uso:
    uv run --no-project --with piper-tts --with pyyaml python scripts/video/narrar.py [--voz pt_BR-faber-medium]

Saída em data/video/narracao/<voz>/: <cena>.wav e narracao.json, com a duração e o tempo de cada frase.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
import urllib.request
import wave
from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parents[2]
ROTEIRO = Path(__file__).with_name("roteiro.yaml")
VOZES = RAIZ / "data" / "video" / "vozes"
SAIDA = RAIZ / "data" / "video" / "narracao"
URL_VOZ = (
    "https://huggingface.co/rhasspy/piper-voices/resolve/main/pt/pt_BR/{nome}/{qualidade}/{arquivo}"
)
FRASE = re.compile(r"(?<=[.!?:;])\s+(?=[A-ZÁÉÍÓÚÂÊÔÃÕÇ])")


@dataclass
class Frase:
    texto: str
    fala: str
    inicio: float = 0.0
    fim: float = 0.0
    em: float | None = None  # só no comentário: o segundo da cena em que ele entra no vídeo


@dataclass
class Cena:
    id: str
    titulo: str
    arquivo: str
    duracao: float
    frases: list[Frase]
    comentarios: list[Frase] = field(default_factory=list)  # ficam no WAV depois de `duracao`


def ler_roteiro(caminho: Path = ROTEIRO) -> dict:
    return yaml.safe_load(caminho.read_text(encoding="utf-8"))


def frases(texto: str) -> list[str]:
    """Divide em frases. Dois-pontos e ponto e vírgula também cortam, quando a frase seguinte começa em maiúscula."""
    return [f.strip() for f in FRASE.split(" ".join(texto.split())) if f.strip()]


def falada(texto: str, pronuncia: dict[str, str]) -> str:
    """Troca cada termo pela forma falada. O termo casa inteiro: não pega "Git" dentro de "digital"."""
    padrao = re.compile(
        "|".join(
            rf"(?<![\w.]){re.escape(t)}(?![\w])" for t in sorted(pronuncia, key=len, reverse=True)
        )
    )
    return padrao.sub(lambda m: pronuncia[m.group(0)], texto)


def caminho_voz(voz: str) -> Path:
    """Baixa a voz do Piper na primeira vez. `voz` é `pt_BR-<nome>-<qualidade>`."""
    _, nome, qualidade = voz.split("-")
    VOZES.mkdir(parents=True, exist_ok=True)
    for arquivo in (f"{voz}.onnx", f"{voz}.onnx.json"):
        destino = VOZES / arquivo
        if not destino.exists():
            print(f"  baixando {arquivo}")
            url = URL_VOZ.format(nome=nome, qualidade=qualidade, arquivo=arquivo)
            urllib.request.urlretrieve(url, destino)
    return VOZES / f"{voz}.onnx"


def sintetizar(voz, texto: str, config) -> tuple[bytes, int]:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        voz.synthesize_wav(texto, w, syn_config=config)
    buffer.seek(0)
    with wave.open(buffer, "rb") as r:
        return r.readframes(r.getnframes()), r.getframerate()


def narrar(roteiro: dict, voz_nome: str, saida: Path, so: set[str] | None = None) -> list[Cena]:
    """`so`: regera só estas cenas e mantém as outras como estão. O Piper sorteia ruído a cada síntese, então
    regerar tudo muda um pouco a duração de cada cena; depois de gravar, troque só a cena que mudou."""
    from piper import PiperVoice, SynthesisConfig

    anteriores = {}
    if so:
        antigo = json.loads((saida / "narracao.json").read_text(encoding="utf-8"))
        anteriores = {c["id"]: c for c in antigo["cenas"]}

    voz = PiperVoice.load(str(caminho_voz(voz_nome)))
    config = SynthesisConfig(length_scale=float(roteiro.get("ritmo", 1.0)))
    pronuncia = roteiro.get("pronuncia", {})
    saida.mkdir(parents=True, exist_ok=True)
    cenas: list[Cena] = []
    for item in roteiro["cenas"]:
        if so and item["id"] not in so:
            c = anteriores[item["id"]]
            cenas.append(
                Cena(
                    c["id"],
                    c["titulo"],
                    c["arquivo"],
                    c["duracao"],
                    [Frase(**f) for f in c["frases"]],
                    [Frase(**f) for f in c.get("comentarios", [])],
                )
            )
            continue
        pcm = bytearray()
        taxa = 22050
        lista: list[Frase] = []
        for texto in frases(item["texto"]):
            fala = falada(texto, pronuncia)
            dados, taxa = sintetizar(voz, fala, config)
            inicio = len(pcm) / 2 / taxa
            pcm += dados
            lista.append(Frase(texto, fala, round(inicio, 3), round(len(pcm) / 2 / taxa, 3)))
            pcm += b"\x00\x00" * int(taxa * float(roteiro.get("pausa_frase", 0.35)))
        pcm = pcm[: len(pcm) - 2 * int(taxa * float(roteiro.get("pausa_frase", 0.35)))]
        pcm += b"\x00\x00" * int(taxa * float(roteiro.get("pausa_fim", 0.6)))
        duracao = round(len(pcm) / 2 / taxa, 3)
        comentarios: list[Frase] = []
        for c in item.get("comentarios", []):
            fala = falada(c["texto"], pronuncia)
            dados, taxa = sintetizar(voz, fala, config)
            inicio = len(pcm) / 2 / taxa
            pcm += dados
            comentarios.append(
                Frase(c["texto"], fala, round(inicio, 3), round(len(pcm) / 2 / taxa, 3), c["em"])
            )
            pcm += b"\x00\x00" * int(taxa * float(roteiro.get("pausa_fim", 0.6)))
        arquivo = saida / f"{item['id']}.wav"
        with wave.open(str(arquivo), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(taxa)
            w.writeframes(bytes(pcm))
        cena = Cena(item["id"], item["titulo"], arquivo.name, duracao, lista, comentarios)
        cenas.append(cena)
        print(f"  {cena.id}: {cena.duracao:.1f} s, {len(lista)} frases")
    (saida / "narracao.json").write_text(
        json.dumps(
            {"voz": voz_nome, "cenas": [asdict(c) for c in cenas]}, ensure_ascii=False, indent=1
        ),
        encoding="utf-8",
    )
    total = sum(c.duracao for c in cenas)
    print(f"Narração: {len(cenas)} cenas, {total / 60:.1f} min, voz {voz_nome}, em {saida}")
    return cenas


def main() -> int:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--voz", help="voz do Piper; padrão: a do roteiro.yaml")
    args.add_argument(
        "--saida", type=Path, help="pasta de saída; padrão: data/video/narracao/<voz>"
    )
    args.add_argument("--cenas", help="regera só estas cenas, separadas por vírgula")
    opcoes = args.parse_args()
    roteiro = ler_roteiro()
    voz = opcoes.voz or roteiro["voz"]
    narrar(
        roteiro,
        voz,
        opcoes.saida or SAIDA / voz,
        set(opcoes.cenas.split(",")) if opcoes.cenas else None,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
