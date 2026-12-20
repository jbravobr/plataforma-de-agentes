"""Monta uma folha com um quadro de cada instante pedido de cada cena, para conferir a gravação de uma olhada.

Uso: uv run --no-project --with pillow python scripts/video/folha.py SAIDA.png [CENA ...]
"""

import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).parent))
from linha import Linha

PASTA = Path(__file__).resolve().parents[2] / "data" / "video" / "gravacao"
linha = Linha.ler(PASTA / "linha.json")
pedidas = [c for c in linha.cenas if len(sys.argv) < 3 or c.id in sys.argv[2:]]
fotos = []
for cena in pedidas:
    for fracao in (0.45, 0.97):
        t = cena.inicio + (cena.fim - cena.inicio) * fracao
        quadro = max((q for q in linha.quadros if q.t <= t), key=lambda q: q.t)
        foto = Image.open(PASTA / "quadros" / quadro.arquivo).convert("RGB")
        foto.thumbnail((800, 450))
        ImageDraw.Draw(foto).text((8, 432), f"{cena.id} {fracao}", fill="red")
        fotos.append(foto)
COLUNAS = 3
folha = Image.new("RGB", (800 * COLUNAS, 455 * -(-len(fotos) // COLUNAS)), "gray")
for k, foto in enumerate(fotos):
    folha.paste(foto, (800 * (k % COLUNAS), 455 * (k // COLUNAS)))
folha.save(sys.argv[1])
