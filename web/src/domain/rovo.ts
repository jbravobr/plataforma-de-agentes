import { parse } from "yaml";
import type { RovoPrompt } from "../api/types";

export type RovoParse = { ok: true; prompts: RovoPrompt[] } | { ok: false; error: string };

const REQUIRED = ["confluence_url", "page_title", "prompt", "captured_at"] as const;
const SHAPE = "uma lista de prompts, cada um com confluence_url, page_title, prompt e captured_at (id é opcional)";

/** Lê o YAML dos prompts Rovo, colado ou de um arquivo, e confere o formato antes de mandar à
 * API. Datas ficam como texto (o esquema core do YAML 1.2 não as converte). */
export function parseRovoYaml(text: string): RovoParse {
  let data: unknown;
  try {
    data = parse(text);
  } catch (error) {
    return { ok: false, error: `O YAML não pôde ser lido: ${error instanceof Error ? error.message : String(error)}` };
  }
  if (!Array.isArray(data) || data.length === 0) return { ok: false, error: `O YAML precisa ser ${SHAPE}.` };
  const prompts: RovoPrompt[] = [];
  for (const [index, item] of data.entries()) {
    const fields = typeof item === "object" && item !== null ? (item as Record<string, unknown>) : {};
    const missing = REQUIRED.filter((key) => typeof fields[key] !== "string" || !(fields[key] as string).trim());
    if (missing.length) {
      return { ok: false, error: `O prompt ${index + 1} não tem ${missing.join(", ")} como texto. O YAML precisa ser ${SHAPE}.` };
    }
    const prompt: RovoPrompt = {
      confluence_url: fields.confluence_url as string,
      page_title: fields.page_title as string,
      prompt: fields.prompt as string,
      captured_at: fields.captured_at as string,
    };
    if (typeof fields.id === "string" && fields.id.trim()) prompt.id = fields.id.trim();
    prompts.push(prompt);
  }
  return { ok: true, prompts };
}
