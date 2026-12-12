from typing import Any

from pydantic import BaseModel

KEEP = {
    "type",
    "description",
    "title",
    "enum",
    "const",
    "$ref",
    "pattern",
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "multipleOf",
    "minItems",
    "maxItems",
}
DROP = {"minLength", "maxLength", "default", "discriminator", "required"}
FORMATOS = {"date-time", "time", "date", "duration", "email", "hostname", "ipv4", "ipv6", "uuid"}


def _estrito(node: dict[str, Any], path: str) -> dict[str, Any]:
    if "$ref" in node and set(node) - DROP != {"$ref"}:
        raise ValueError(f"{path}: $ref com outras chaves")
    if not {"type", "$ref", "anyOf", "oneOf"} & set(node):
        raise ValueError(f"{path}: nó sem type")
    if node.get("type") == "object" and "properties" not in node:
        raise ValueError(f"{path}: objeto sem properties")
    out: dict[str, Any] = {}
    for key, value in node.items():
        if key == "properties":
            out["properties"] = {
                name: _estrito(sub, f"{path}/{name}") for name, sub in value.items()
            }
            out["required"] = list(value)
            out["additionalProperties"] = False
        elif key in ("anyOf", "oneOf"):
            out["anyOf"] = [_estrito(sub, f"{path}/{key}") for sub in value]
        elif key == "items":
            out["items"] = _estrito(value, f"{path}/items")
        elif key == "$defs":
            out["$defs"] = {name: _estrito(sub, f"#/$defs/{name}") for name, sub in value.items()}
        elif (key == "format" and value in FORMATOS) or key in KEEP:
            out[key] = value
        elif (key == "additionalProperties" and value is False) or key in DROP:
            continue
        else:
            raise ValueError(f"{path}: {key}={value!r} fora do schema estrito")
    return out


def esquema_estrito(shape: type[BaseModel]) -> dict[str, Any]:
    schema = shape.model_json_schema()
    if schema.get("type") != "object":
        raise ValueError(f"{shape.__name__}: a raiz não é um objeto")
    return _estrito(schema, shape.__name__)
