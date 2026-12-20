"""Monta o vídeo do tour: quadros da gravação, narração por cena, legenda pt-BR e capítulos.

Lê a linha do tempo do gravar.py e a narração do narrar.py. Os trechos acelerados encolhem pelo `Relogio` da
linha.py e ganham o rótulo "acelerado Nx". Cada cena ganha o título no começo. Cada frase da narração entra no
instante da ação que ela descreve, que o linha.json guarda; numa cena interrompida, as frases seguem o tempo da
própria narração. Se a fala passa do fim da cena, o montar avisa. As cenas do celular entram numa moldura de
aparelho, no centro do quadro.

Uso:
    uv run --no-project --with numpy --with pillow --with pyyaml python scripts/video/montar.py

Saída: docs/video/plataforma-de-agentes-tour.mp4 (1920x1080, H.264 e AAC, legenda mov_text e capítulos),
docs/video/plataforma-de-agentes-tour.srt e docs/video/README.md. Os intermediários ficam em data/video/montagem/,
com o cenas.json que o asr.py usa na verificação final.
"""

from __future__ import annotations

import argparse
import json
import struct
import subprocess
import sys
import textwrap
import wave
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cache
from itertools import pairwise
from pathlib import Path

import numpy as np
import yaml
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).parent))
from linha import Linha, Relogio, inicio_natural

RAIZ = Path(__file__).resolve().parents[2]
ROTEIRO = Path(__file__).with_name("roteiro.yaml")
LARGURA, ALTURA, FPS = 1920, 1080, 30
NOME = "plataforma-de-agentes-tour"
FONTES = Path("C:/Windows/Fonts")
ANTES_S, DEPOIS_S = 0.6, 1.2  # respiro antes da primeira cena e depois da última
TITULO_S = 3.4
LINHA = 42  # caracteres por linha de legenda, até duas linhas
CURTA = 16  # legenda com menos caracteres que isto some antes de dar tempo de ler


@dataclass(frozen=True)
class Sobreposicao:
    """Um rótulo desenhado sobre os quadros num intervalo do vídeo."""

    inicio: float
    fim: float
    tipo: str  # "titulo", "acelerado" ou "nota"
    texto: str


# ---------------------------------------------------------------------------------------------------------------
# Desenho: rótulos e a moldura do celular.
# ---------------------------------------------------------------------------------------------------------------


@cache
def fonte(peso: str, tamanho: int) -> ImageFont.FreeTypeFont:
    arquivo = {"normal": "segoeui.ttf", "negrito": "segoeuib.ttf", "semi": "seguisb.ttf"}[peso]
    caminho = FONTES / arquivo
    if not caminho.exists():
        caminho = FONTES / "segoeuib.ttf" if peso != "normal" else FONTES / "segoeui.ttf"
    return ImageFont.truetype(str(caminho), tamanho)


def pilula(img: Image.Image, texto: str, xy: tuple[int, int], ancora: str, *, fonte_: ImageFont.FreeTypeFont,
           fundo: tuple[int, int, int, int], cor: tuple[int, int, int], prefixo: str = "",
           pad: tuple[int, int] = (26, 14)) -> None:  # fmt: skip
    """Rótulo arredondado com sombra. `ancora`: "centro", "esquerda" ou "direita" do ponto `xy` (topo)."""
    desenho = ImageDraw.Draw(img)
    pad_x, pad_y = pad
    caixa = desenho.textbbox((0, 0), prefixo + texto, font=fonte_)
    largura, altura = caixa[2] - caixa[0] + 2 * pad_x, caixa[3] - caixa[1] + 2 * pad_y
    x, y = xy
    if ancora == "centro":
        x -= largura // 2
    elif ancora == "direita":
        x -= largura
    camada = Image.new("RGBA", img.size, (0, 0, 0, 0))
    sombra = ImageDraw.Draw(camada)
    sombra.rounded_rectangle(
        (x + 2, y + 6, x + largura + 2, y + altura + 6), radius=altura // 2, fill=(0, 0, 0, 90)
    )
    camada = camada.filter(ImageFilter.GaussianBlur(8))
    ImageDraw.Draw(camada).rounded_rectangle(
        (x, y, x + largura, y + altura), radius=altura // 2, fill=fundo
    )
    img.alpha_composite(camada)
    ImageDraw.Draw(img).text(
        (x + pad_x - caixa[0], y + pad_y - caixa[1]), prefixo + texto, font=fonte_, fill=cor
    )


def desenhar(base: Image.Image, sobre: tuple[Sobreposicao, ...]) -> Image.Image:
    img = base.convert("RGBA")
    notas = 0
    for s in sobre:
        # O título vai na faixa vazia da barra do topo, entre as migalhas e a conta; o acelerado, embaixo, no
        # centro; as notas, embaixo, à esquerda. Nenhum dos três cobre o título da página.
        if s.tipo == "titulo":
            pilula(img, s.texto, (LARGURA - 300, 7), "direita", fonte_=fonte("semi", 25),
                   fundo=(15, 23, 42, 235), cor=(255, 255, 255), pad=(22, 10))  # fmt: skip
        elif s.tipo == "acelerado":
            pilula(img, s.texto, (LARGURA // 2 + 130, ALTURA - 118), "centro", fonte_=fonte("negrito", 32),
                   fundo=(180, 83, 9, 240), cor=(255, 255, 255), prefixo="» ")  # fmt: skip
        else:
            pilula(img, s.texto, (300, ALTURA - 118 - 74 * notas), "esquerda", fonte_=fonte("semi", 28),
                   fundo=(30, 41, 59, 236), cor=(255, 255, 255))  # fmt: skip
            notas += 1
    return img.convert("RGB")


@cache
def fundo_celular() -> Image.Image:
    """Fundo escuro com a legenda "No celular" à esquerda; o aparelho entra no centro."""
    img = Image.new("RGB", (LARGURA, ALTURA), (15, 23, 42))
    gradiente = np.linspace(0, 1, ALTURA)[:, None] * np.ones((1, LARGURA))
    cor = (
        np.array([15, 23, 42]) * (1 - gradiente[..., None])
        + np.array([30, 58, 138]) * gradiente[..., None]
    )
    img = Image.fromarray(cor.astype(np.uint8))
    d = ImageDraw.Draw(img)
    d.text((150, 430), "No celular", font=fonte("negrito", 64), fill=(255, 255, 255))
    d.text(
        (150, 520),
        "390 px de largura, toque e gaveta",
        font=fonte("normal", 34),
        fill=(191, 219, 254),
    )
    d.text(
        (150, 568),
        "a mesma aplicação, em uma coluna",
        font=fonte("normal", 34),
        fill=(191, 219, 254),
    )
    return img


def no_celular(quadro: Image.Image) -> Image.Image:
    img = fundo_celular().copy().convert("RGBA")
    tela = quadro.convert("RGB")
    escala = 960 / tela.height
    tela = tela.resize((round(tela.width * escala), 960), Image.LANCZOS)
    borda = 16
    largura, altura = tela.width + 2 * borda, tela.height + 2 * borda
    x, y = (LARGURA - largura) // 2 + 180, (ALTURA - altura) // 2
    sombra = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sombra).rounded_rectangle(
        (x + 8, y + 18, x + largura + 8, y + altura + 18), 64, fill=(0, 0, 0, 140)
    )
    img.alpha_composite(sombra.filter(ImageFilter.GaussianBlur(18)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(
        (x, y, x + largura, y + altura), 62, fill=(17, 24, 39), outline=(71, 85, 105), width=3
    )
    mascara = Image.new("L", tela.size, 0)
    ImageDraw.Draw(mascara).rounded_rectangle((0, 0, tela.width - 1, tela.height - 1), 48, fill=255)
    img.paste(tela, (x + borda, y + borda), mascara)
    return img.convert("RGB")


# ---------------------------------------------------------------------------------------------------------------
# Montagem.
# ---------------------------------------------------------------------------------------------------------------


def tempo_srt(s: float) -> str:
    ms = round(s * 1000)
    return f"{ms // 3_600_000:02d}:{ms // 60_000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def tempo_curto(s: float) -> str:
    s = round(s)
    return f"{s // 60:02d}:{s % 60:02d}"


def cabe(texto: str) -> bool:
    return len(textwrap.wrap(texto, LINHA)) <= 2


def pedacos(frase: str) -> list[str]:
    """Corta a frase em legendas de no máximo duas linhas. Na ordem, o corte evita legenda curta, prefere cortar
    depois de vírgula, ponto e vírgula ou dois-pontos, usa menos legendas e deixa as legendas de tamanho parecido."""
    palavras = frase.split()
    n = len(palavras)
    melhor: dict[int, tuple[tuple[int, int, int, int], list[str]]] = {n: ((0, 0, 0, 0), [])}
    for i in range(n - 1, -1, -1):
        opcoes = []
        for j in range(i + 1, n + 1):
            texto = " ".join(palavras[i:j])
            if j > i + 1 and not cabe(texto):
                break
            (curtas, fora, total, quadrados), resto = melhor[j]
            sem_pontuacao = j < n and texto[-1] not in ",;:"
            custo = (
                curtas + (len(texto) < CURTA),
                fora + sem_pontuacao,
                total + 1,
                quadrados + len(texto) ** 2,
            )
            opcoes.append((custo, [texto, *resto]))
        melhor[i] = min(opcoes, key=lambda o: o[0])
    return melhor[0][1]


def legenda(texto: str) -> str:
    return "\n".join(textwrap.wrap(texto, LINHA))


def montar(gravacao: Path, narr_dir: Path, saida: Path, docs: Path) -> int:
    roteiro = yaml.safe_load(ROTEIRO.read_text(encoding="utf-8"))
    narracao = {
        c["id"]: c
        for c in json.loads((narr_dir / "narracao.json").read_text(encoding="utf-8"))["cenas"]
    }
    linha = Linha.ler(gravacao / "linha.json")
    custos = json.loads((gravacao / "custo.json").read_text(encoding="utf-8"))
    custo = custos["custo_usd"]
    if not linha.cenas or not linha.quadros:
        raise SystemExit("linha.json sem cenas ou sem quadros")
    origem = linha.cenas[0].inicio - ANTES_S
    rel = Relogio(origem, linha.acelerados)
    fim_video = (
        rel.saida(linha.cenas[-1].fim or max(q.t for q in linha.quadros)) + DEPOIS_S
    )  # gravação interrompida: até o último quadro

    # cenas no tempo do vídeo
    cenas = []
    for k, c in enumerate(linha.cenas):
        inicio = rel.saida(c.inicio)
        fim = rel.saida(linha.cenas[k + 1].inicio) if k + 1 < len(linha.cenas) else fim_video
        n = narracao[c.id]
        relativos = (
            inicio_natural(n["frases"]) if c.inicio_das_frases is None else c.inicio_das_frases
        )
        falas = sorted(
            [
                *zip(relativos, n["frases"], strict=True),
                *((f["em"], f) for f in n.get("comentarios", [])),
            ],
            key=lambda f: f[0],
        )
        for (t0, f0), (t1, f1) in pairwise(falas):
            if t0 + f0["fim"] - f0["inicio"] > t1 + 0.05:
                print(
                    f"AVISO: em {c.id}, a fala de {t0:.1f} s invade a de {t1:.1f} s: {f1['texto'][:50]}"
                )
        frases = [round(inicio + t, 3) for t, _ in falas]
        ultima = falas[-1][1]
        cenas.append({"id": c.id, "titulo": n["titulo"], "inicio": round(inicio, 3), "fim": round(fim, 3),
                      "inicio_das_frases": frases, "fala_inicio": frases[0],
                      "fala_fim": round(frases[-1] + ultima["fim"] - ultima["inicio"], 3),
                      "falas": [f for _, f in falas],
                      "texto": " ".join(f["texto"] for _, f in falas)})  # fmt: skip
    sobreposicoes = [
        Sobreposicao(c["inicio"], c["inicio"] + TITULO_S, "titulo", f"{k + 1} · {c['titulo']}")
        for k, c in enumerate(cenas)
    ]
    for a in linha.acelerados:
        if a.fator > 1 and not a.corte:
            sobreposicoes.append(
                Sobreposicao(
                    rel.saida(a.inicio), rel.saida(a.fim), "acelerado", f"acelerado {a.fator}x"
                )
            )
    for n in linha.notas:
        ini = rel.saida(n.inicio)
        sobreposicoes.append(Sobreposicao(ini, ini + n.duracao, "nota", n.texto))

    # quadros no tempo do vídeo, cortados nas bordas das sobreposições
    quadros = sorted(linha.quadros, key=lambda q: q.t)
    pontos = sorted(
        {0.0, fim_video, *(s.inicio for s in sobreposicoes), *(s.fim for s in sobreposicoes)}
    )
    tempos = [max(0.0, rel.saida(q.t)) for q in quadros]
    eventos = sorted([(t, "q", i) for i, t in enumerate(tempos)] + [(p, "p", -1) for p in pontos])
    compostos = saida / "compostos"
    compostos.mkdir(parents=True, exist_ok=True)
    trechos: list[tuple[Path, float]] = []
    atual = -1
    marca = 0.0
    feitos: dict[tuple[int, tuple[Sobreposicao, ...]], Path] = {}

    def imagem(i: int, ativas: tuple[Sobreposicao, ...]) -> Path:
        q = quadros[i]
        original = gravacao / "quadros" / q.arquivo
        if not ativas and q.fonte == "tela":
            return original
        chave = (i, ativas)
        if chave not in feitos:
            base = Image.open(original)
            if q.fonte == "celular":
                base = no_celular(base)
            elif base.size != (LARGURA, ALTURA):
                base = base.resize((LARGURA, ALTURA), Image.LANCZOS)
            destino = compostos / f"{len(feitos):06d}.jpg"
            desenhar(base, ativas).save(destino, quality=94)
            feitos[chave] = destino
        return feitos[chave]

    for t, tipo, i in eventos:
        t = min(t, fim_video)
        if atual >= 0 and t > marca:
            ativas = tuple(s for s in sobreposicoes if s.inicio <= marca < s.fim)
            trechos.append((imagem(atual, ativas), t - marca))
            marca = t
        if tipo == "q":
            if atual < 0:
                marca = t if t > 0 else 0.0
            atual = i
    lista = saida / "lista.txt"
    with lista.open("w", encoding="utf-8") as f:
        f.write("ffconcat version 1.0\n")
        for caminho, duracao in trechos:
            if duracao > 0.0005:
                f.write(f"file '{caminho.resolve().as_posix()}'\nduration {duracao:.4f}\n")
        f.write(f"file '{trechos[-1][0].resolve().as_posix()}'\n")
    print(
        f"Quadros: {len(trechos)} trechos, {len(feitos)} compostos, vídeo de {fim_video / 60:.1f} min"
    )

    taxa = 22050
    audio = np.zeros(int((fim_video + 1) * taxa), dtype=np.int16)
    for c in cenas:
        with wave.open(str(narr_dir / narracao[c["id"]]["arquivo"]), "rb") as w:
            taxa = w.getframerate()
            pcm = np.frombuffer(w.readframes(w.getnframes()), np.int16)
        if c["fala_fim"] > c["fim"] + 0.05:
            print(
                f"AVISO: a fala de {c['id']} passa {c['fala_fim'] - c['fim']:.1f} s do fim da cena"
            )
        for frase, t in zip(c["falas"], c["inicio_das_frases"], strict=True):
            trecho = pcm[int(frase["inicio"] * taxa) : int(frase["fim"] * taxa)]
            inicio = int(t * taxa)
            audio[inicio : inicio + len(trecho)] = trecho[: max(0, len(audio) - inicio)]
    trilha = saida / "narracao.wav"
    with wave.open(str(trilha), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(taxa)
        w.writeframes(audio[: int(fim_video * taxa)].tobytes())

    # legenda
    srt, n = [], 0
    for c in cenas:
        for frase, t0 in zip(c["falas"], c["inicio_das_frases"], strict=True):
            partes = pedacos(frase["texto"])
            total = sum(len(p) for p in partes)
            duracao = frase["fim"] - frase["inicio"]
            for p in partes:
                t1 = t0 + duracao * len(p) / total
                n += 1
                srt.append(f"{n}\n{tempo_srt(t0)} --> {tempo_srt(t1)}\n{legenda(p)}\n")
                t0 = t1
    arquivo_srt = saida / f"{NOME}.srt"
    arquivo_srt.write_text("\n".join(srt), encoding="utf-8")

    # capítulos
    meta = [";FFMETADATA1", "title=Plataforma de agentes: do card à entrega", "language=por"]
    for k, c in enumerate(cenas):
        ini = 0 if k == 0 else round(c["inicio"] * 1000)
        meta += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={ini}", f"END={round(c['fim'] * 1000)}",
                 f"title={c['titulo']}"]  # fmt: skip
    capitulos = saida / "capitulos.txt"
    capitulos.write_text("\n".join(meta) + "\n", encoding="utf-8")
    (saida / "cenas.json").write_text(
        json.dumps({"duracao": round(fim_video, 3), "cenas": cenas}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )

    # vídeo e mux
    video = saida / "video.mp4"
    rodar(["ffmpeg", "-y", "-v", "error", "-stats", "-f", "concat", "-safe", "0", "-i", str(lista),
           "-vf", f"fps={FPS},scale={LARGURA}:{ALTURA}:flags=lanczos,setsar=1,format=yuv420p",
           "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-profile:v", "high", "-r", str(FPS),
           "-movflags", "+faststart", str(video)])  # fmt: skip
    docs.mkdir(parents=True, exist_ok=True)
    final = docs / f"{NOME}.mp4"
    rodar(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-i", str(trilha), "-i", str(arquivo_srt),
           "-i", str(capitulos), "-map", "0:v", "-map", "1:a", "-map", "2:s", "-map_metadata", "3",
           "-map_chapters", "3", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
           "-c:s", "mov_text", "-metadata:s:a:0", "language=por", "-metadata:s:s:0", "language=por",
           "-metadata:s:s:0", "title=Português (Brasil)", "-metadata:s:s:0", "handler_name=Português (Brasil)",
           "-t", f"{fim_video:.3f}", "-movflags", "+faststart", str(final)])  # fmt: skip
    desligar_legenda(final)
    (docs / f"{NOME}.srt").write_text(arquivo_srt.read_text(encoding="utf-8"), encoding="utf-8")
    readme(docs, cenas, fim_video, roteiro["voz"], custo)
    print(f"Vídeo: {final} ({fim_video / 60:.1f} min, {len(cenas)} capítulos)")
    return 0


def rodar(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


def caixas(dados: bytes, inicio: int, fim: int) -> Iterator[tuple[bytes, int, int]]:
    while inicio < fim:
        tamanho, tipo = struct.unpack(">I4s", dados[inicio : inicio + 8])
        yield tipo, inicio, inicio + tamanho
        inicio += tamanho


def desligar_legenda(mp4: Path) -> None:
    """Limpa o bit "habilitada" do tkhd da faixa de legenda. O muxer MP4 do ffmpeg liga a primeira faixa de cada
    tipo quando nenhuma é padrão, e `-disposition:s:0 0` não desliga a legenda."""
    with mp4.open("r+b") as f:
        inicio = 0
        while True:
            f.seek(inicio)
            tamanho, tipo = struct.unpack(">I4s", f.read(8))
            if tipo == b"moov":
                break
            inicio += tamanho
        f.seek(inicio)
        moov = f.read(tamanho)
        for tipo, a, b in caixas(moov, 8, len(moov)):
            if tipo != b"trak":
                continue
            trak = {t: (x, y) for t, x, y in caixas(moov, a + 8, b)}
            mdia = {t: x for t, x, _ in caixas(moov, trak[b"mdia"][0] + 8, trak[b"mdia"][1])}
            if moov[mdia[b"hdlr"] + 16 : mdia[b"hdlr"] + 20] == b"sbtl":
                bandeiras = trak[b"tkhd"][0] + 11
                f.seek(inicio + bandeiras)
                f.write(bytes([moov[bandeiras] & 0xFE]))


def readme(docs: Path, cenas: list[dict], duracao: float, voz: str, custo: float) -> None:
    modelo = Path(__file__).with_name("readme.md").read_text(encoding="utf-8")
    capitulos = "\n".join(
        f"| {tempo_curto(c['inicio'] if k else 0)} | {c['titulo']} |" for k, c in enumerate(cenas)
    )
    valores = {
        "NOME": NOME,
        "DURACAO": tempo_curto(duracao),
        "VOZ": voz,
        "CUSTO": f"{custo:.2f}".replace(".", ","),
        "CAPITULOS": capitulos,
    }
    for chave, valor in valores.items():
        modelo = modelo.replace(f"@{chave}@", valor)
    (docs / "README.md").write_text(modelo, encoding="utf-8")


def main() -> int:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--gravacao", type=Path, default=RAIZ / "data" / "video" / "gravacao")
    args.add_argument(
        "--narracao", type=Path, help="pasta da narração (padrão: a da voz do roteiro)"
    )
    args.add_argument("--saida", type=Path, default=RAIZ / "data" / "video" / "montagem")
    args.add_argument("--docs", type=Path, default=RAIZ / "docs" / "video")
    o = args.parse_args()
    voz = yaml.safe_load(ROTEIRO.read_text(encoding="utf-8"))["voz"]
    o.saida.mkdir(parents=True, exist_ok=True)
    return montar(
        o.gravacao, o.narracao or RAIZ / "data" / "video" / "narracao" / voz, o.saida, o.docs
    )


if __name__ == "__main__":
    sys.exit(main())
