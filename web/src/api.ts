// Cliente da API de configurações. Os tipos repetem o contrato da U1.

export type Formato = "anthropic" | "openai";
export type Modelos = { rapido: string; padrao: string; forte: string };

// O que a API devolve: os segredos nunca vêm, só se estão guardados.
export type HeadlessVisto = { modo: "headless"; url_da_ponte: string; token_guardado: boolean };
export type GatewayVisto = { modo: "gateway"; url: string; chave_guardada: boolean; formato: Formato; modelos: Modelos };
export type ModeloVisto = HeadlessVisto | GatewayVisto | null;
export type AtlassianVisto = { site: string; email: string; token_guardado: boolean } | null;

// O que a web envia: segredo null mantém o guardado.
export type HeadlessEnviado = { modo: "headless"; url_da_ponte: string; token: string | null };
export type GatewayEnviado = { modo: "gateway"; url: string; chave: string | null; formato: Formato; modelos: Modelos };
export type ModeloEnviado = HeadlessEnviado | GatewayEnviado;
export type AtlassianEnviado = { site: string; email: string; token: string | null };

export type ResultadoDoTeste = { ok: boolean; titulo: string; linhas: string[] };
export type ErroDeValidacao = { erro: string; campos: Record<string, string> };

// Desfecho de uma chamada. "sem-resposta" cobre falha de rede (status null),
// status fora do contrato e corpo que não bate com o contrato.
export type Resposta<T> =
  | { tipo: "ok"; corpo: T }
  | { tipo: "invalido"; erro: ErroDeValidacao }
  | { tipo: "sem-resposta"; status: number | null };

type Guarda<T> = (x: unknown) => x is T;

const objeto = (x: unknown): x is Record<string, unknown> => typeof x === "object" && x !== null && !Array.isArray(x);
const texto = (x: unknown): x is string => typeof x === "string";
const formato = (x: unknown): x is Formato => x === "anthropic" || x === "openai";
const modelos = (x: unknown): x is Modelos => objeto(x) && texto(x.rapido) && texto(x.padrao) && texto(x.forte);

const eModeloVisto: Guarda<ModeloVisto> = (x): x is ModeloVisto =>
  x === null ||
  (objeto(x) &&
    ((x.modo === "headless" && texto(x.url_da_ponte) && typeof x.token_guardado === "boolean") ||
      (x.modo === "gateway" && texto(x.url) && typeof x.chave_guardada === "boolean" && formato(x.formato) && modelos(x.modelos))));

const eAtlassianVisto: Guarda<AtlassianVisto> = (x): x is AtlassianVisto =>
  x === null || (objeto(x) && texto(x.site) && texto(x.email) && typeof x.token_guardado === "boolean");

const eResultado: Guarda<ResultadoDoTeste> = (x): x is ResultadoDoTeste =>
  objeto(x) && typeof x.ok === "boolean" && texto(x.titulo) && Array.isArray(x.linhas) && x.linhas.every(texto);

const eErroDeValidacao: Guarda<ErroDeValidacao> = (x): x is ErroDeValidacao =>
  objeto(x) && texto(x.erro) && objeto(x.campos) && Object.values(x.campos).every(texto);

// Sem timeout: o teste do headless chama o claude e pode levar uns 2 minutos.
async function chamar<T>(metodo: "GET" | "PUT" | "POST", caminho: string, guarda: Guarda<T>, corpo?: unknown): Promise<Resposta<T>> {
  let r: Response;
  try {
    r = await fetch(`/api/configuracoes/${caminho}`, {
      method: metodo,
      headers: corpo === undefined ? undefined : { "Content-Type": "application/json" },
      body: corpo === undefined ? undefined : JSON.stringify(corpo),
    });
  } catch {
    return { tipo: "sem-resposta", status: null };
  }
  const json: unknown = await r.json().catch(() => undefined);
  if (r.status === 200 && guarda(json)) return { tipo: "ok", corpo: json };
  if (r.status === 422 && eErroDeValidacao(json)) return { tipo: "invalido", erro: json };
  return { tipo: "sem-resposta", status: r.status };
}

export const api = {
  lerModelo: () => chamar("GET", "modelo", eModeloVisto),
  salvarModelo: (c: ModeloEnviado) => chamar("PUT", "modelo", eModeloVisto, c),
  testarModelo: (c: ModeloEnviado) => chamar("POST", "modelo/teste", eResultado, c),
  lerAtlassian: () => chamar("GET", "atlassian", eAtlassianVisto),
  salvarAtlassian: (c: AtlassianEnviado) => chamar("PUT", "atlassian", eAtlassianVisto, c),
  testarAtlassian: (c: AtlassianEnviado) => chamar("POST", "atlassian/teste", eResultado, c),
};

export const semResposta = (status: number | null) =>
  status === null ? "A plataforma não respondeu. Tente de novo." : `A plataforma não respondeu (status ${status}). Tente de novo.`;
