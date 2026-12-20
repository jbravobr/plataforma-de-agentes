// Cliente da API. Os tipos repetem o contrato da U1 (configurações), da U2 (cadastros e pacotes) e da U3 (conversas).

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

// Desfecho de uma chamada. "recusado" é a recusa com uma frase: 404, 409 ou 413.
// "sem-resposta" cobre falha de rede (status null), status fora do contrato e corpo que não
// bate com o contrato.
export type Resposta<T> =
  | { tipo: "ok"; corpo: T }
  | { tipo: "invalido"; erro: ErroDeValidacao }
  | { tipo: "recusado"; erro: string }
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

const eRecusa = (x: unknown): x is { erro: string } => objeto(x) && texto(x.erro);

// Um Blob vai como veio (o arquivo do pacote); o resto vai em JSON.
// Sem timeout: o teste do headless chama o claude e pode levar uns 2 minutos.
async function chamar<T>(metodo: "GET" | "PUT" | "POST" | "DELETE", caminho: string, guarda: Guarda<T>, corpo?: unknown): Promise<Resposta<T>> {
  let r: Response;
  try {
    r = await fetch(`/api/${caminho}`, {
      method: metodo,
      headers: corpo === undefined ? undefined : { "Content-Type": "application/json" },
      body: corpo === undefined ? undefined : corpo instanceof Blob ? corpo : JSON.stringify(corpo),
    });
  } catch {
    return { tipo: "sem-resposta", status: null };
  }
  const json: unknown = r.status === 204 ? null : await r.json().catch(() => undefined);
  if ([200, 201, 204].includes(r.status) && guarda(json)) return { tipo: "ok", corpo: json };
  if (r.status === 422 && eErroDeValidacao(json)) return { tipo: "invalido", erro: json };
  if ([404, 409, 413].includes(r.status) && eRecusa(json)) return { tipo: "recusado", erro: json.erro };
  return { tipo: "sem-resposta", status: r.status };
}

export const api = {
  lerModelo: () => chamar("GET", "configuracoes/modelo", eModeloVisto),
  salvarModelo: (c: ModeloEnviado) => chamar("PUT", "configuracoes/modelo", eModeloVisto, c),
  testarModelo: (c: ModeloEnviado) => chamar("POST", "configuracoes/modelo/teste", eResultado, c),
  lerAtlassian: () => chamar("GET", "configuracoes/atlassian", eAtlassianVisto),
  salvarAtlassian: (c: AtlassianEnviado) => chamar("PUT", "configuracoes/atlassian", eAtlassianVisto, c),
  testarAtlassian: (c: AtlassianEnviado) => chamar("POST", "configuracoes/atlassian/teste", eResultado, c),
};

// Cadastros (U2): mandates, skills e agentes, com o mesmo formato de versões.

export const CATEGORIAS = ["Integração", "Dados", "Segurança", "Resiliência", "Observabilidade", "Plataforma"] as const;
export type Categoria = (typeof CATEGORIAS)[number];
export const NIVEIS = { rapido: "Rápido", padrao: "Padrão", forte: "Forte" } as const;
export type Nivel = keyof typeof NIVEIS;
export const ARTEFATOS = {
  curadoria: "Relatório de curadoria",
  adr: "ADR",
  fluxo: "Diagrama de fluxo",
  c4: "Diagrama C4",
  sequencia: "Diagrama de sequência",
} as const;
export type Artefato = keyof typeof ARTEFATOS;

export type Mandate = { titulo: string; categoria: Categoria; texto: string };
export type Skill = { nome: string; descricao: string; instrucoes: string };
// confluence null: a fonte está desligada; a lista: os espaços que o agente lê.
export type Fontes = { mandates: boolean; jira: boolean; confluence: string[] | null };
export type Agente = {
  nome: string;
  descricao: string;
  instrucoes: string;
  fontes: Fontes;
  escolher_skills: boolean;
  artefatos: Artefato[];
  nivel: Nivel;
  skills: number[];
};
// Workflow (U5): fases em ordem; o portão fica no fim da fase e só marca a execução.
export type Portao = { criterio: string };
export type Fase = { nome: string; agente: number; instrucao: string; artefatos: Artefato[]; portao: Portao | null };
export type Workflow = { nome: string; descricao: string; fases: Fase[] };
// O modelo pronto: a fase pode vir sem agente quando nenhum cadastrado serve.
export type FaseDoRascunho = Omit<Fase, "agente"> & { agente: number | null };
export type Rascunho = { nome: string; descricao: string; fases: FaseDoRascunho[] };
export type Cadastro<C> = { numero: number; codigo: string; versao: number; em: string; conteudo: C };
export type Versao<C> = { versao: number; em: string; nota: string; conteudo: C };
export type Espacos = { espacos: { chave: string; nome: string }[]; erro: string | null };

const numero = (x: unknown): x is number => Number.isInteger(x);
const booleano = (x: unknown): x is boolean => typeof x === "boolean";
const lista =
  <T>(g: Guarda<T>): Guarda<T[]> =>
  (x): x is T[] =>
    Array.isArray(x) && x.every(g);
const umDe =
  <K extends string>(chaves: readonly K[]): Guarda<K> =>
  (x): x is K =>
    chaves.includes(x as K);
const nada: Guarda<null> = (x): x is null => x === null;

const eMandate: Guarda<Mandate> = (x): x is Mandate => objeto(x) && texto(x.titulo) && umDe(CATEGORIAS)(x.categoria) && texto(x.texto);
const eSkill: Guarda<Skill> = (x): x is Skill => objeto(x) && texto(x.nome) && texto(x.descricao) && texto(x.instrucoes);
const eFontes = (x: unknown): x is Fontes =>
  objeto(x) && booleano(x.mandates) && booleano(x.jira) && (x.confluence === null || lista(texto)(x.confluence));
const eAgente: Guarda<Agente> = (x): x is Agente =>
  objeto(x) &&
  texto(x.nome) &&
  texto(x.descricao) &&
  texto(x.instrucoes) &&
  eFontes(x.fontes) &&
  booleano(x.escolher_skills) &&
  lista(umDe(Object.keys(ARTEFATOS) as Artefato[]))(x.artefatos) &&
  umDe(Object.keys(NIVEIS) as Nivel[])(x.nivel) &&
  lista(numero)(x.skills);
const eTipoDeArtefato = umDe(Object.keys(ARTEFATOS) as Artefato[]);
const eFaseSemAgente = (x: unknown): x is Record<string, unknown> =>
  objeto(x) && texto(x.nome) && texto(x.instrucao) && lista(eTipoDeArtefato)(x.artefatos) && (x.portao === null || (objeto(x.portao) && texto(x.portao.criterio)));
const eFase: Guarda<Fase> = (f): f is Fase => eFaseSemAgente(f) && numero(f.agente);
const eWorkflow: Guarda<Workflow> = (x): x is Workflow => objeto(x) && texto(x.nome) && texto(x.descricao) && lista(eFase)(x.fases);
const eRascunho: Guarda<Rascunho> = (x): x is Rascunho =>
  objeto(x) && texto(x.nome) && texto(x.descricao) && lista((f): f is FaseDoRascunho => eFaseSemAgente(f) && (f.agente === null || numero(f.agente)))(x.fases);
const eCadastro =
  <C>(g: Guarda<C>): Guarda<Cadastro<C>> =>
  (x): x is Cadastro<C> =>
    objeto(x) && numero(x.numero) && texto(x.codigo) && numero(x.versao) && texto(x.em) && g(x.conteudo);
const eVersao =
  <C>(g: Guarda<C>): Guarda<Versao<C>> =>
  (x): x is Versao<C> =>
    objeto(x) && numero(x.versao) && texto(x.em) && texto(x.nota) && g(x.conteudo);
const eEspacos: Guarda<Espacos> = (x): x is Espacos =>
  objeto(x) && lista((e): e is { chave: string; nome: string } => objeto(e) && texto(e.chave) && texto(e.nome))(x.espacos) && (x.erro === null || texto(x.erro));

// Um tipo de cadastro: a rota na API e a guarda do conteúdo.
export type Tipo<C> = { rota: "mandates" | "skills" | "agentes" | "workflows"; guarda: Guarda<C> };
export const MANDATES: Tipo<Mandate> = { rota: "mandates", guarda: eMandate };
export const SKILLS: Tipo<Skill> = { rota: "skills", guarda: eSkill };
export const AGENTES: Tipo<Agente> = { rota: "agentes", guarda: eAgente };
export const WORKFLOWS: Tipo<Workflow> = { rota: "workflows", guarda: eWorkflow };

export const cadastros = {
  listar: <C>(t: Tipo<C>) => chamar("GET", t.rota, lista(eCadastro(t.guarda))),
  ler: <C>(t: Tipo<C>, n: number) => chamar("GET", `${t.rota}/${n}`, eCadastro(t.guarda)),
  versoes: <C>(t: Tipo<C>, n: number) => chamar("GET", `${t.rota}/${n}/versoes`, lista(eVersao(t.guarda))),
  criar: <C>(t: Tipo<C>, conteudo: C, nota = "") => chamar("POST", t.rota, eCadastro(t.guarda), { conteudo, nota }),
  editar: <C>(t: Tipo<C>, n: number, conteudo: C, nota = "") => chamar("PUT", `${t.rota}/${n}`, eCadastro(t.guarda), { conteudo, nota }),
  excluir: <C>(t: Tipo<C>, n: number) => chamar("DELETE", `${t.rota}/${n}`, nada),
  espacos: () => chamar("GET", "atlassian/espacos", eEspacos),
  modeloDeWorkflow: () => chamar("GET", "workflows/modelo", eRascunho),
};

// Pacotes (U2, workflows na U5): exportar e importar agentes, skills e workflows.

export type TipoNoPacote = "agente" | "skill" | "workflow";
export type ItemDaPrevia = { tipo: TipoNoPacote; nome: string; existe: boolean };
export type Escolha = "pular" | "substituir" | "manter_os_dois";
export type EscolhaDoItem = { tipo: TipoNoPacote; nome: string; escolha: Escolha };
export type ItemImportado = { tipo: TipoNoPacote; nome: string; desfecho: "novo" | "substituido" | "igual" | "pulado" | "copia"; nome_final: string; codigo: string };
// O pacote baixado: o nome do arquivo, o texto e os nomes que ele leva.
export type Baixado = { arquivo: string; texto: string; agentes: string[]; skills: string[]; workflows: string[] };

const eTipoNoPacote = umDe(["agente", "skill", "workflow"] as const);
const ePrevia = (x: unknown): x is { itens: ItemDaPrevia[] } =>
  objeto(x) && lista((i): i is ItemDaPrevia => objeto(i) && eTipoNoPacote(i.tipo) && texto(i.nome) && booleano(i.existe))(x.itens);
const eImportados = (x: unknown): x is { itens: ItemImportado[] } =>
  objeto(x) &&
  lista(
    (i): i is ItemImportado =>
      objeto(i) && eTipoNoPacote(i.tipo) && texto(i.nome) && umDe(["novo", "substituido", "igual", "pulado", "copia"] as const)(i.desfecho) && texto(i.nome_final) && texto(i.codigo),
  )(x.itens);
const nomes = (x: unknown) => (Array.isArray(x) ? x.map((i) => (objeto(i) && texto(i.nome) ? i.nome : "")) : []);

async function exportar(agentes: number[], skills: number[], workflows: number[]): Promise<Resposta<Baixado>> {
  const busca = new URLSearchParams([
    ...agentes.map((n) => ["agentes", String(n)]),
    ...skills.map((n) => ["skills", String(n)]),
    ...workflows.map((n) => ["workflows", String(n)]),
  ]);
  let r: Response;
  try {
    r = await fetch(`/api/pacotes/exportacao?${busca}`);
  } catch {
    return { tipo: "sem-resposta", status: null };
  }
  const textoDoCorpo = await r.text().catch(() => "");
  let json: unknown;
  try {
    json = JSON.parse(textoDoCorpo);
  } catch {
    return { tipo: "sem-resposta", status: r.status };
  }
  const arquivo = /filename="([^"]+)"/.exec(r.headers.get("Content-Disposition") ?? "")?.[1];
  if (r.status === 200 && arquivo && objeto(json))
    return { tipo: "ok", corpo: { arquivo, texto: textoDoCorpo, agentes: nomes(json.agentes), skills: nomes(json.skills), workflows: nomes(json.workflows) } };
  if (r.status === 422 && eErroDeValidacao(json)) return { tipo: "invalido", erro: json };
  if ([404, 413].includes(r.status) && eRecusa(json)) return { tipo: "recusado", erro: json.erro };
  return { tipo: "sem-resposta", status: r.status };
}

export const pacotes = {
  exportar,
  previa: (arquivo: Blob) => chamar("POST", "pacotes/previa", ePrevia, arquivo),
  importar: (pacote: unknown, escolhas: EscolhaDoItem[]) => chamar("POST", "pacotes/importacao", eImportados, { pacote, escolhas }),
};

export const semResposta = (status: number | null) =>
  status === null ? "A plataforma não respondeu. Tente de novo." : `A plataforma não respondeu (status ${status}). Tente de novo.`;

// Conversas (U3): o arquiteto conversa com um agente isolado. A resposta corre no servidor; a
// tela consulta a conversa até a última mensagem sair de "pensando".

export type Uso = { tokens_entrada: number; tokens_saida: number; custo_usd: number | null };
export type SkillUsada = { codigo: string; nome: string; versao: number; como: "fixa" | "escolhida"; motivo: string | null };
export type FonteLida = { tipo: "mandate" | "jira" | "confluence"; id: string; titulo: string };
export type Recusa = { ferramenta: string; alvo: string; texto: string };
export type ArtefatoEntregue = { id: number; versao: number; tipo: Artefato; titulo: string };
export type Rastro = { skills: SkillUsada[]; fontes: FonteLida[]; recusas: Recusa[]; artefatos: ArtefatoEntregue[] };
// O "tipo" diz quem fala e em que estado: o arquiteto, ou o agente pensando, respondido ou em falha.
export type Mensagem =
  | { tipo: "arquiteto"; texto: string; em: string }
  | { tipo: "pensando"; em: string; andamento: string[]; rastro: Rastro }
  | { tipo: "resposta"; em: string; texto: string; uso: Uso; andamento: string[]; rastro: Rastro }
  | { tipo: "falha"; em: string; titulo: string; linhas: string[]; uso: Uso | null; andamento: string[]; rastro: Rastro };
// versao_atual null: o agente foi excluído e a conversa fica só para leitura.
export type AgenteDaConversa = { numero: number; versao: number; nome: string; versao_atual: number | null };
export type Conversa = { id: number; agente: AgenteDaConversa; titulo: string; criada_em: string; mensagens: Mensagem[] };
export type ResumoDaConversa = { id: number; agente: AgenteDaConversa; titulo: string; atualizada_em: string; mensagens: number; respondendo: boolean };

const ou = <T,>(g: Guarda<T>) => (x: unknown): x is T | null => x === null || g(x);
const eUso: Guarda<Uso> = (x): x is Uso => objeto(x) && numero(x.tokens_entrada) && numero(x.tokens_saida) && (x.custo_usd === null || typeof x.custo_usd === "number");
const eSkillUsada: Guarda<SkillUsada> = (x): x is SkillUsada =>
  objeto(x) && texto(x.codigo) && texto(x.nome) && numero(x.versao) && umDe(["fixa", "escolhida"] as const)(x.como) && ou(texto)(x.motivo);
const eFonteLida: Guarda<FonteLida> = (x): x is FonteLida => objeto(x) && umDe(["mandate", "jira", "confluence"] as const)(x.tipo) && texto(x.id) && texto(x.titulo);
const eRecusaDoRastro: Guarda<Recusa> = (x): x is Recusa => objeto(x) && texto(x.ferramenta) && texto(x.alvo) && texto(x.texto);
const eEntregue: Guarda<ArtefatoEntregue> = (x): x is ArtefatoEntregue =>
  objeto(x) && numero(x.id) && numero(x.versao) && eTipoDeArtefato(x.tipo) && texto(x.titulo);
const eRastro: Guarda<Rastro> = (x): x is Rastro =>
  objeto(x) && lista(eSkillUsada)(x.skills) && lista(eFonteLida)(x.fontes) && lista(eRecusaDoRastro)(x.recusas) && lista(eEntregue)(x.artefatos);
const doAgente = (x: Record<string, unknown>) => texto(x.em) && lista(texto)(x.andamento) && eRastro(x.rastro);
const eMensagem: Guarda<Mensagem> = (x): x is Mensagem =>
  objeto(x) &&
  ((x.tipo === "arquiteto" && texto(x.texto) && texto(x.em)) ||
    (x.tipo === "pensando" && doAgente(x)) ||
    (x.tipo === "resposta" && doAgente(x) && texto(x.texto) && eUso(x.uso)) ||
    (x.tipo === "falha" && doAgente(x) && texto(x.titulo) && lista(texto)(x.linhas) && ou(eUso)(x.uso)));
const eAgenteDaConversa: Guarda<AgenteDaConversa> = (x): x is AgenteDaConversa =>
  objeto(x) && numero(x.numero) && numero(x.versao) && texto(x.nome) && ou(numero)(x.versao_atual);
const eConversa: Guarda<Conversa> = (x): x is Conversa =>
  objeto(x) && numero(x.id) && eAgenteDaConversa(x.agente) && texto(x.titulo) && texto(x.criada_em) && lista(eMensagem)(x.mensagens) && x.mensagens.length > 0;
const eResumo: Guarda<ResumoDaConversa> = (x): x is ResumoDaConversa =>
  objeto(x) && numero(x.id) && eAgenteDaConversa(x.agente) && texto(x.titulo) && texto(x.atualizada_em) && numero(x.mensagens) && booleano(x.respondendo);

export const conversas = {
  listar: () => chamar("GET", "conversas", lista(eResumo)),
  ler: (id: number) => chamar("GET", `conversas/${id}`, eConversa),
  comecar: (agente: number, texto: string) => chamar("POST", "conversas", eConversa, { agente, texto }),
  enviar: (id: number, texto: string) => chamar("POST", `conversas/${id}/mensagens`, eConversa, { texto }),
  testar: (agente: number) => chamar("POST", `agentes/${agente}/teste`, eConversa),
};

// Artefatos (U4): o que o agente entrega, com as versões. Os arquivos de texto vêm prontos do
// servidor; o PNG nasce no navegador, do desenho do Mermaid, e sobe uma vez por versão.

export type FormatoDoArquivo = "md" | "mmd" | "drawio" | "png";
export type ArquivoDoArtefato = { formato: FormatoDoArquivo; nome: string; texto: string | null; pronto: boolean };
export type Autor = { numero: number; versao: number; nome: string };
export type VersaoDoArtefato = { versao: number; em: string; nota: string; autor: Autor; titulo: string; arquivos: ArquivoDoArtefato[] };
export type OrigemDoArtefato = { tipo: "conversa" | "execucao"; id: number };
export type ArtefatoVisto = { id: number; tipo: Artefato; origem: OrigemDoArtefato; criado_em: string; versoes: VersaoDoArtefato[] };

const eArquivo: Guarda<ArquivoDoArtefato> = (x): x is ArquivoDoArtefato =>
  objeto(x) && umDe(["md", "mmd", "drawio", "png"] as const)(x.formato) && texto(x.nome) && ou(texto)(x.texto) && booleano(x.pronto);
const eVersaoDoArtefato: Guarda<VersaoDoArtefato> = (x): x is VersaoDoArtefato =>
  objeto(x) &&
  numero(x.versao) &&
  texto(x.em) &&
  texto(x.nota) &&
  objeto(x.autor) &&
  numero(x.autor.numero) &&
  numero(x.autor.versao) &&
  texto(x.autor.nome) &&
  texto(x.titulo) &&
  lista(eArquivo)(x.arquivos);
const eArtefato: Guarda<ArtefatoVisto> = (x): x is ArtefatoVisto =>
  objeto(x) &&
  numero(x.id) &&
  eTipoDeArtefato(x.tipo) &&
  objeto(x.origem) &&
  umDe(["conversa", "execucao"] as const)(x.origem.tipo) &&
  numero(x.origem.id) &&
  texto(x.criado_em) &&
  lista(eVersaoDoArtefato)(x.versoes) &&
  x.versoes.length > 0;

export const urlDoArquivo = (id: number, versao: number, formato: FormatoDoArquivo) => `/api/artefatos/${id}/versoes/${versao}/${formato}`;

export const artefatos = {
  ler: (id: number) => chamar("GET", `artefatos/${id}`, eArtefato),
  enviarPng: (id: number, versao: number, png: Blob) => chamar("PUT", `artefatos/${id}/versoes/${versao}/png`, nada, png),
};

// Execuções (U5): um workflow rodando sobre um card, em segundo plano. A tela consulta a
// execução até ela sair da fila e do andamento. O portão marca a execução e ela segue.

// A revisão (U6) estende a máquina: em_ajuste enquanto um agente refaz um artefato,
// em_confronto enquanto a plataforma confronta as regras umas com as outras,
// pronta_para_entrega com tudo aceito e respondido, entregando durante um envio e entregue.
export const ESTADOS_DA_EXECUCAO = [
  "na_fila",
  "em_andamento",
  "esperando_revisao",
  "em_ajuste",
  "em_confronto",
  "pronta_para_entrega",
  "entregando",
  "entregue",
  "falhou",
  "interrompida",
] as const;
export type EstadoDaExecucao = (typeof ESTADOS_DA_EXECUCAO)[number];
export type EstadoDaFase = "na_fila" | "rodando" | "feita" | "falhou" | "interrompida";
export type Veredito = "atende" | "ressalvas" | "nao_atende" | "sem_veredito";
export type TipoDeRegistro = "suposicao" | "critica" | "pergunta" | "divergencia";
export type Citacao = { onde: string; trecho: string };
export const TIPOS_DE_EVENTO = ["plataforma", "fase", "andamento", "registro", "portao", "artefato", "falha", "revisao"] as const;
export type TipoDeEvento = (typeof TIPOS_DE_EVENTO)[number];
export type CardDaExecucao = { chave: string; titulo: string | null; origem: "jira" | "colado" };
export type VereditoDoPortao = { veredito: Veredito; motivo: string };
export type PassoDaExecucao = {
  fase: Fase;
  agente: Autor | null;
  estado: EstadoDaFase;
  comecou_em: string | null;
  terminou_em: string | null;
  andamento: string[];
  rastro: Rastro;
  resumo: string | null;
  portao: VereditoDoPortao | null;
  uso: Uso | null;
};
export type Registro = { codigo: string; tipo: TipoDeRegistro; texto: string; fase: number; autor: string; em: string };
export type Evento = { em: string; quem: string; texto: string; tipo: TipoDeEvento };
export type Execucao = {
  id: number;
  workflow: { numero: number; versao: number; nome: string };
  card: CardDaExecucao;
  direcionamento: string;
  estado: EstadoDaExecucao;
  motivo: string | null;
  criada_em: string;
  atualizada_em: string;
  passos: PassoDaExecucao[];
  registros: Registro[];
  linha_do_tempo: Evento[];
  marcada: boolean;
};
export type ResumoDaExecucao = {
  id: number;
  workflow: string;
  card: CardDaExecucao;
  estado: EstadoDaExecucao;
  marcada: boolean;
  fase: { numero: number; de: number; nome: string } | null;
  perguntas: number;
  criada_em: string;
};
export type Contagem = Record<EstadoDaExecucao, number>;
// O disparo: sem a conexão Atlassian, o texto do card vai colado.
export type Disparo = { workflow: number; card: string; direcionamento: string; texto_do_card: string | null };

const eEstadoDaExecucao = umDe(ESTADOS_DA_EXECUCAO);
const eCardDaExecucao: Guarda<CardDaExecucao> = (x): x is CardDaExecucao =>
  objeto(x) && texto(x.chave) && ou(texto)(x.titulo) && umDe(["jira", "colado"] as const)(x.origem);
const eVereditoDoPortao: Guarda<VereditoDoPortao> = (x): x is VereditoDoPortao =>
  objeto(x) && umDe(["atende", "ressalvas", "nao_atende", "sem_veredito"] as const)(x.veredito) && texto(x.motivo);
const eAutor: Guarda<Autor> = (x): x is Autor => objeto(x) && numero(x.numero) && numero(x.versao) && texto(x.nome);
const ePasso: Guarda<PassoDaExecucao> = (x): x is PassoDaExecucao =>
  objeto(x) &&
  eFase(x.fase) &&
  ou(eAutor)(x.agente) &&
  umDe(["na_fila", "rodando", "feita", "falhou", "interrompida"] as const)(x.estado) &&
  ou(texto)(x.comecou_em) &&
  ou(texto)(x.terminou_em) &&
  lista(texto)(x.andamento) &&
  eRastro(x.rastro) &&
  ou(texto)(x.resumo) &&
  ou(eVereditoDoPortao)(x.portao) &&
  ou(eUso)(x.uso);
const eRegistro: Guarda<Registro> = (x): x is Registro =>
  objeto(x) && texto(x.codigo) && umDe(["suposicao", "critica", "pergunta", "divergencia"] as const)(x.tipo) && texto(x.texto) && numero(x.fase) && texto(x.autor) && texto(x.em);
const eEvento: Guarda<Evento> = (x): x is Evento =>
  objeto(x) && texto(x.em) && texto(x.quem) && texto(x.texto) && umDe(TIPOS_DE_EVENTO)(x.tipo);
const eExecucao: Guarda<Execucao> = (x): x is Execucao =>
  objeto(x) &&
  numero(x.id) &&
  objeto(x.workflow) &&
  numero(x.workflow.numero) &&
  numero(x.workflow.versao) &&
  texto(x.workflow.nome) &&
  eCardDaExecucao(x.card) &&
  texto(x.direcionamento) &&
  eEstadoDaExecucao(x.estado) &&
  ou(texto)(x.motivo) &&
  texto(x.criada_em) &&
  texto(x.atualizada_em) &&
  lista(ePasso)(x.passos) &&
  lista(eRegistro)(x.registros) &&
  lista(eEvento)(x.linha_do_tempo) &&
  booleano(x.marcada);
const eResumoDaExecucao: Guarda<ResumoDaExecucao> = (x): x is ResumoDaExecucao =>
  objeto(x) &&
  numero(x.id) &&
  texto(x.workflow) &&
  eCardDaExecucao(x.card) &&
  eEstadoDaExecucao(x.estado) &&
  booleano(x.marcada) &&
  (x.fase === null || (objeto(x.fase) && numero(x.fase.numero) && numero(x.fase.de) && texto(x.fase.nome))) &&
  numero(x.perguntas) &&
  texto(x.criada_em);
const eContagem: Guarda<Contagem> = (x): x is Contagem => objeto(x) && ESTADOS_DA_EXECUCAO.every((e) => numero(x[e]));

export const execucoes = {
  listar: () => chamar("GET", "execucoes", lista(eResumoDaExecucao)),
  ler: (id: number) => chamar("GET", `execucoes/${id}`, eExecucao),
  contagem: () => chamar("GET", "execucoes/contagem", eContagem),
  disparar: (d: Disparo) => chamar("POST", "execucoes", eExecucao, d),
  retomar: (id: number) => chamar("POST", `execucoes/${id}/retomada`, eExecucao),
};

// A revisão e a entrega (U6). A revisão lista as perguntas sem resposta primeiro; cada
// artefato está aceito na versão mais nova, sendo refeito ou para decidir. A entrega tem um
// estado por destino.
export type Situacao = "aceito" | "refazendo" | "para_decidir";
export type RespostaDoArquiteto =
  | { tipo: "resposta"; texto: string; em: string }
  | { tipo: "nao_sei"; em: string }
  | { tipo: "descartada"; motivo: string; em: string };
export type Conferencia = { tipo: "confirmada"; em: string } | { tipo: "corrigida"; correcao: string; em: string };
export type PerguntaNaRevisao = { codigo: string; texto: string; fase: number; nome_da_fase: string; autor: string; resposta: RespostaDoArquiteto | null };
export type DivergenciaNaRevisao = PerguntaNaRevisao & { trechos: Citacao[]; caso: string | null };
export type CriticaNaRevisao = PerguntaNaRevisao & { resolvida: Citacao | null; aberta: boolean };
export type PortaoNaRevisao = { fase: number; nome_da_fase: string; portao: VereditoDoPortao };
export type ConfrontoNaRevisao = { passadas: number; de: number; em: string | null; notas: string[]; mudou: boolean; pode: boolean };
export type SuposicaoNaRevisao = { codigo: string; texto: string; fase: number; nome_da_fase: string; autor: string; conferencia: Conferencia | null };
export type ArtefatoNaRevisao = {
  id: number;
  tipo: Artefato;
  titulo: string;
  versao: number;
  versoes: number;
  autor: string;
  nota: string;
  situacao: Situacao;
  fase: number | null;
  png_pronto: boolean;
  documento: string | null;
  fora: string[];
};
export type VistaDaRevisao = {
  id: number;
  estado: EstadoDaExecucao;
  motivo: string | null;
  card: CardDaExecucao;
  workflow: string;
  marcada: boolean;
  portoes: PortaoNaRevisao[];
  confronto: ConfrontoNaRevisao | null;
  perguntas: PerguntaNaRevisao[];
  divergencias: DivergenciaNaRevisao[];
  criticas: CriticaNaRevisao[];
  suposicoes: SuposicaoNaRevisao[];
  artefatos: ArtefatoNaRevisao[];
  pendencias: string[];
};
export type Destino = "confluence" | "jira" | "download";
export type EstadoDoDestino = { estado: "pendente" } | { estado: "feito"; em: string } | { estado: "falhou"; em: string; motivo: string };
export type PaginaPublicada = { id: string; titulo: string; url: string; versao: number; espaco: string; pai: string | null };
export type DestinoNoConfluence = { espaco: string; pai: string | null };
export type VistaDaEntrega = {
  estado: EstadoDaExecucao;
  motivo: string | null;
  destinos: Destino[];
  so_download: string | null;
  confluence: EstadoDoDestino;
  jira: EstadoDoDestino;
  download: EstadoDoDestino;
  pagina: PaginaPublicada | null;
  comentario: { id: string; url: string } | null;
  titulo_da_pagina: string | null;
  anexos: string[];
  arquivos: string[];
  zip: string;
  comentario_previsto: string | null;
  destino_sugerido: DestinoNoConfluence | null;
};
export type PaginasDoEspaco = { paginas: { id: string; titulo: string }[]; erro: string | null };

const eRespostaDoArquiteto = (x: unknown): x is RespostaDoArquiteto => objeto(x) &&
  texto(x.em) &&
  ((x.tipo === "resposta" && texto(x.texto)) || x.tipo === "nao_sei" || (x.tipo === "descartada" && texto(x.motivo)));
const eCitacao = (x: unknown): x is Citacao => objeto(x) && texto(x.onde) && texto(x.trecho);
const eConferencia = (x: unknown): x is Conferencia =>
  objeto(x) && texto(x.em) && (x.tipo === "confirmada" || (x.tipo === "corrigida" && texto(x.correcao)));
const doRegistro = (x: Record<string, unknown>) => texto(x.codigo) && texto(x.texto) && numero(x.fase) && texto(x.nome_da_fase) && texto(x.autor);
const ePerguntaNaRevisao = (x: unknown): x is PerguntaNaRevisao => objeto(x) && doRegistro(x) && ou(eRespostaDoArquiteto)(x.resposta);
const eDivergenciaNaRevisao = (x: unknown): x is DivergenciaNaRevisao =>
  objeto(x) && ePerguntaNaRevisao(x) && "trechos" in x && lista(eCitacao)(x.trechos) && "caso" in x && ou(texto)(x.caso);
const eCriticaNaRevisao = (x: unknown): x is CriticaNaRevisao =>
  objeto(x) && ePerguntaNaRevisao(x) && "resolvida" in x && ou(eCitacao)(x.resolvida) && "aberta" in x && booleano(x.aberta);
const ePortaoNaRevisao = (x: unknown): x is PortaoNaRevisao => objeto(x) && numero(x.fase) && texto(x.nome_da_fase) && eVereditoDoPortao(x.portao);
const eConfrontoNaRevisao = (x: unknown): x is ConfrontoNaRevisao =>
  objeto(x) && numero(x.passadas) && numero(x.de) && ou(texto)(x.em) && lista(texto)(x.notas) && booleano(x.mudou) && booleano(x.pode);
const eSuposicaoNaRevisao = (x: unknown): x is SuposicaoNaRevisao => objeto(x) && doRegistro(x) && ou(eConferencia)(x.conferencia);
const eArtefatoNaRevisao = (x: unknown): x is ArtefatoNaRevisao =>
  objeto(x) &&
  numero(x.id) &&
  eTipoDeArtefato(x.tipo) &&
  texto(x.titulo) &&
  numero(x.versao) &&
  numero(x.versoes) &&
  texto(x.autor) &&
  texto(x.nota) &&
  umDe(["aceito", "refazendo", "para_decidir"] as const)(x.situacao) &&
  ou(numero)(x.fase) &&
  booleano(x.png_pronto) &&
  ou(texto)(x.documento) &&
  lista(texto)(x.fora);
const eVistaDaRevisao = (x: unknown): x is VistaDaRevisao =>
  objeto(x) &&
  numero(x.id) &&
  eEstadoDaExecucao(x.estado) &&
  ou(texto)(x.motivo) &&
  eCardDaExecucao(x.card) &&
  texto(x.workflow) &&
  booleano(x.marcada) &&
  lista(ePortaoNaRevisao)(x.portoes) &&
  ou(eConfrontoNaRevisao)(x.confronto) &&
  lista(ePerguntaNaRevisao)(x.perguntas) &&
  lista(eDivergenciaNaRevisao)(x.divergencias) &&
  lista(eCriticaNaRevisao)(x.criticas) &&
  lista(eSuposicaoNaRevisao)(x.suposicoes) &&
  lista(eArtefatoNaRevisao)(x.artefatos) &&
  lista(texto)(x.pendencias);
const eDestino = umDe(["confluence", "jira", "download"] as const);
const eEstadoDoDestino = (x: unknown): x is EstadoDoDestino =>
  objeto(x) && (x.estado === "pendente" || (x.estado === "feito" && texto(x.em)) || (x.estado === "falhou" && texto(x.em) && texto(x.motivo)));
const ePaginaPublicada = (x: unknown): x is PaginaPublicada =>
  objeto(x) && texto(x.id) && texto(x.titulo) && texto(x.url) && numero(x.versao) && texto(x.espaco) && ou(texto)(x.pai);
const eDestinoNoConfluence = (x: unknown): x is DestinoNoConfluence => objeto(x) && texto(x.espaco) && ou(texto)(x.pai);
const eVistaDaEntrega = (x: unknown): x is VistaDaEntrega =>
  objeto(x) &&
  eEstadoDaExecucao(x.estado) &&
  ou(texto)(x.motivo) &&
  lista(eDestino)(x.destinos) &&
  ou(texto)(x.so_download) &&
  eEstadoDoDestino(x.confluence) &&
  eEstadoDoDestino(x.jira) &&
  eEstadoDoDestino(x.download) &&
  ou(ePaginaPublicada)(x.pagina) &&
  ou((c): c is { id: string; url: string } => objeto(c) && texto(c.id) && texto(c.url))(x.comentario) &&
  ou(texto)(x.titulo_da_pagina) &&
  lista(texto)(x.anexos) &&
  lista(texto)(x.arquivos) &&
  texto(x.zip) &&
  ou(texto)(x.comentario_previsto) &&
  ou(eDestinoNoConfluence)(x.destino_sugerido);
const ePaginasDoEspaco = (x: unknown): x is PaginasDoEspaco =>
  objeto(x) && lista((p): p is { id: string; titulo: string } => objeto(p) && texto(p.id) && texto(p.titulo))(x.paginas) && ou(texto)(x.erro);

const naRevisao = (id: number) => `execucoes/${id}/revisao`;
const naEntrega = (id: number) => `execucoes/${id}/entrega`;

export const revisoes = {
  ver: (id: number) => chamar("GET", naRevisao(id), eVistaDaRevisao),
  responder: (id: number, codigo: string, resposta: string) => chamar("PUT", `${naRevisao(id)}/perguntas/${codigo}`, eVistaDaRevisao, { texto: resposta }),
  naoSaber: (id: number, codigo: string) => chamar("PUT", `${naRevisao(id)}/perguntas/${codigo}/nao-sei`, eVistaDaRevisao),
  descartar: (id: number, codigo: string, motivo: string) => chamar("PUT", `${naRevisao(id)}/perguntas/${codigo}/descarte`, eVistaDaRevisao, { motivo }),
  confrontar: (id: number) => chamar("POST", `${naRevisao(id)}/confronto`, eVistaDaRevisao),
  conferir: (id: number, codigo: string, correcao: string | null) => chamar("PUT", `${naRevisao(id)}/suposicoes/${codigo}`, eVistaDaRevisao, { correcao }),
  aceitar: (id: number, artefato: number, versao: number) => chamar("PUT", `${naRevisao(id)}/artefatos/${artefato}/aceite`, eVistaDaRevisao, { versao }),
  desfazerAceite: (id: number, artefato: number) => chamar("DELETE", `${naRevisao(id)}/artefatos/${artefato}/aceite`, eVistaDaRevisao),
  pedirAjuste: (id: number, artefato: number, versao: number, comentario: string | null) =>
    chamar("POST", `${naRevisao(id)}/artefatos/${artefato}/ajuste`, eVistaDaRevisao, { versao, comentario }),
};

export const entregas = {
  ver: (id: number) => chamar("GET", naEntrega(id), eVistaDaEntrega),
  publicar: (id: number, destino: DestinoNoConfluence) => chamar("POST", `${naEntrega(id)}/confluence`, eVistaDaEntrega, destino),
  comentar: (id: number) => chamar("POST", `${naEntrega(id)}/jira`, eVistaDaEntrega),
  paginas: (espaco: string) => chamar("GET", `atlassian/paginas?espaco=${encodeURIComponent(espaco)}`, ePaginasDoEspaco),
  // O zip vem como arquivo; uma recusa vem em JSON, com a frase. É POST porque baixar muda o
  // estado da entrega: a checagem de origem da API barra outra página.
  baixar: async (id: number): Promise<{ tipo: "ok"; blob: Blob } | { tipo: "recusado"; erro: string }> => {
    try {
      const r = await fetch(`/api/${naEntrega(id)}/zip`, { method: "POST" });
      if (r.ok) return { tipo: "ok", blob: await r.blob() };
      const json: unknown = await r.json().catch(() => undefined);
      return { tipo: "recusado", erro: eRecusa(json) ? json.erro : semResposta(r.status) };
    } catch {
      return { tipo: "recusado", erro: semResposta(null) };
    }
  },
};
