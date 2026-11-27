"""Compara os gates das 5 suites antes e depois de o gabarito passar a rodar o workflow do TOML
de cada agente: métricas lado a lado e resultados caso a caso.

Uso: uv run python <este arquivo> <pasta com gates-antes.json e gates-depois.json>"""

import json
import sys
from pathlib import Path

folder = Path(sys.argv[1])
before = json.loads((folder / "gates-antes.json").read_text("utf-8"))
after = json.loads((folder / "gates-depois.json").read_text("utf-8"))
print(f"{'suite':<30}{'gate':<16}{'métrica':<24}{'antes':>8}{'depois':>8}")
for suite in sorted(before):
    old, new = before[suite], after[suite]
    gate = f"{old['gate']['passed']} -> {new['gate']['passed']}"
    for a, b in zip(old["gate"]["checks"], new["gate"]["checks"], strict=True):
        print(f"{suite:<30}{gate:<16}{a['name']:<24}{a['value']:>8.3f}{b['value']:>8.3f}")
    print(f"{suite:<30}resultados caso a caso iguais: {old['results'] == new['results']}")
print("arquivos inteiros iguais:", before == after)
