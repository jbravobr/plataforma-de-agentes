"""O que a API mostra de cada agente e o que ele manda ao modelo: alias, modelo, esforço,
system prompt e prompt_version do avaliador e, no agente gerador, do gerador; e as versões dos
fakes do gabarito. Nada chama o modelo: o cliente é montado com uma chave falsa e nunca usado.

Uso (na raiz do checkout a medir): uv run python <este arquivo> <saída.json>"""

import json
import sys
from pathlib import Path

from plataforma.config import load_platform_config
from plataforma.generators.catalog import build_generator, generator_sections, input_model
from plataforma.runtime import agent_registry, build_evaluator

ENV = {"LLM_API_KEY": "chave-falsa", "LLM_BASE_URL": ""}


def question(model) -> dict:
    asked = model._question
    return {
        "model": asked._model,
        "max_tokens": asked._max_tokens,
        "effort": asked._effort,
        "system": asked._system,
    }


config = load_platform_config()
agents = {}
for agent in sorted(agent_registry(config), key=lambda a: a.id):
    evaluator = build_evaluator(config, False, ENV, agent)
    fake = build_evaluator(config, True, ENV, agent)
    entry = {
        "view": {
            "name": agent.name,
            "description": agent.description,
            "flow": agent.flow,
            "proposals": agent.proposals,
            "suite": agent.suite,
            "input_schema": input_model(agent).model_json_schema(),
            "sections": list(generator_sections([agent]).get(agent.id, ())),
        },
        "evaluator": {
            "model_alias": evaluator.model_alias,
            "prompt_version": evaluator.prompt_version,
            **question(evaluator),
        },
        "evaluator_fake": {"model_alias": fake.model_alias, "prompt_version": fake.prompt_version},
    }
    try:
        generator = build_generator(config, False, ENV, agent)
    except Exception as exc:  # agente de avaliação no código novo, se recusar
        entry["generator"] = f"{type(exc).__name__}"
    else:
        entry["generator"] = {
            "model_alias": generator.model_alias,
            "prompt_version": generator.prompt_version,
            "artifact": generator.artifact_type.__name__,
            **question(generator),
        }
        fake_generator = build_generator(config, True, ENV, agent)
        entry["generator_fake"] = {
            "model_alias": fake_generator.model_alias,
            "prompt_version": fake_generator.prompt_version,
        }
    agents[agent.id] = entry
Path(sys.argv[1]).write_text(json.dumps(agents, indent=2, ensure_ascii=False), "utf-8")
print("\n".join(f"{k}: {v['evaluator']['prompt_version']}" for k, v in agents.items()))
