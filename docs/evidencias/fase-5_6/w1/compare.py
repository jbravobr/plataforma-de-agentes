"""Compara as medidas de antes e de depois da reescrita dos agentes: as métricas do gate de cada
suite lado a lado, se os resultados caso a caso são iguais, e o que mudou no que cada agente
mostra na API e manda ao modelo.

Uso: uv run python <este arquivo> <pasta com gates-*.json e prompts-*.json>"""

import json
import sys
from pathlib import Path

folder = Path(sys.argv[1])


def read(name: str) -> dict:
    return json.loads((folder / name).read_text("utf-8"))


def differences(before, after, path=""):
    if isinstance(before, dict) and isinstance(after, dict):
        for key in sorted(set(before) | set(after)):
            yield from differences(before.get(key), after.get(key), f"{path}.{key}")
    elif before != after:
        yield f"{path}: {json.dumps(before, ensure_ascii=False)} -> {json.dumps(after)}"


gates_before, gates_after = read("gates-antes.json"), read("gates-depois.json")
print(f"{'suite':<30}{'gate':<16}{'métrica':<24}{'antes':>8}{'depois':>8}")
for suite in sorted(gates_before):
    before, after = gates_before[suite], gates_after[suite]
    gate = f"{before['gate']['passed']} -> {after['gate']['passed']}"
    for old, new in zip(before["gate"]["checks"], after["gate"]["checks"], strict=True):
        print(f"{suite:<30}{gate:<16}{old['name']:<24}{old['value']:>8.3f}{new['value']:>8.3f}")
    same = before["results"] == after["results"]
    print(f"{suite:<30}resultados caso a caso iguais: {same} ({len(before['results'])})")
print()
print("gates: arquivos inteiros iguais:", gates_before == gates_after)
changed = list(differences(read("prompts-antes.json"), read("prompts-depois.json")))
print("API e modelo, o que mudou:", changed or "nada")
