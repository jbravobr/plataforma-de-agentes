"""Linha do tempo da gravação, comum ao gravar.py e ao montar.py.

A gravação acontece em tempo real, com relógio de parede (`time.time()`). As esperas longas do modelo são
trechos acelerados: no vídeo, cada um encolhe para alguns segundos. `Relogio` converte um instante da gravação
para o tempo do vídeo. O gravar.py usa a mesma conversão para dar o ritmo das cenas pela narração.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

# Um trecho acelerado mira 1/12 da espera, de cerca de 5 a 15 s de vídeo, com fator inteiro de no mínimo 2: uma espera de
# menos de 12 s reais vira menos de 6 s. Menos de 4 s reais fica em tempo real.
MINIMO_S = 4.0
# A fala de cada cena começa este tanto depois do início da cena.
ATRASO_FALA = 0.4


def inicio_natural(frases: list[dict]) -> list[float]:
    """Onde cada frase começa, em segundos desde o início da cena, quando nenhuma ação a atrasa."""
    return [ATRASO_FALA + f["inicio"] for f in frases]


@dataclass
class Acelerado:
    inicio: float
    fim: float
    corte: bool = False  # o intervalo entre dois blocos da gravação, que some do vídeo

    @property
    def fator(self) -> int:
        duracao = self.fim - self.inicio
        if self.corte:
            return 1_000_000
        if duracao < MINIMO_S:
            return 1
        alvo = min(14.0, max(6.0, duracao / 12))
        return max(2, round(duracao / alvo))


@dataclass
class Nota:
    """Texto curto sobreposto ao vídeo pelo montar.py, como "Arquivo baixado: PRC-0001.bpmn"."""

    inicio: float
    texto: str
    duracao: float = 4.0


@dataclass
class Marca:
    id: str
    inicio: float
    fim: float = 0.0
    inicio_das_frases: list[float] | None = None  # None: a cena foi interrompida antes do fim

    @classmethod
    def ler(cls, d: dict) -> Marca:
        # A gravação 3 (2026-12-03) chama o campo de "falas" e grava [] na cena interrompida.
        inicios = d["inicio_das_frases"] if "inicio_das_frases" in d else d.get("falas") or None
        return cls(d["id"], d["inicio"], d["fim"], inicios)


@dataclass
class Quadro:
    t: float
    arquivo: str
    fonte: str  # "tela" (1920x1080) ou "celular" (composto numa moldura pelo montar.py)


@dataclass
class Linha:
    quadros: list[Quadro] = field(default_factory=list)
    cenas: list[Marca] = field(default_factory=list)
    acelerados: list[Acelerado] = field(default_factory=list)
    notas: list[Nota] = field(default_factory=list)

    def salvar(self, caminho: Path) -> None:
        caminho.write_text(json.dumps(asdict(self), ensure_ascii=False), encoding="utf-8")

    @classmethod
    def ler(cls, caminho: Path) -> Linha:
        d = json.loads(caminho.read_text(encoding="utf-8"))
        return cls(
            [Quadro(**q) for q in d["quadros"]],
            [Marca.ler(c) for c in d["cenas"]],
            [Acelerado(**a) for a in d["acelerados"]],
            [Nota(**n) for n in d["notas"]],
        )


class Relogio:
    """Tempo do vídeo a partir do tempo real: cada trecho acelerado conta `duração / fator`."""

    def __init__(self, origem: float, acelerados: list[Acelerado]):
        self.origem = origem
        self.acelerados = sorted(acelerados, key=lambda a: a.inicio)

    def saida(self, t: float) -> float:
        economia = 0.0
        for a in self.acelerados:
            if t <= a.inicio:
                break
            dentro = min(t, a.fim) - a.inicio
            economia += dentro - dentro / a.fator
        return t - self.origem - economia
