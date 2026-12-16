import { useEffect, useState, type ReactNode } from "react";
import {
  AGENTES,
  cadastros,
  execucoes,
  type ArtefatoEntregue,
  type EstadoDaExecucao,
  type EstadoDaFase,
  type Evento,
  type Execucao,
  type FonteLida,
  type PassoDaExecucao,
  type Registro,
  type Resposta,
  type ResumoDaExecucao,
  type TipoDeRegistro,
  type Veredito,
} from "../api";
import { Cabecalho, ComLeitura, mensagem, plural, useLeitura, type Leitura, type Problema } from "../pecas";
import { ArtefatoEntregueNaTela } from "./Artefato";
import { Disparar } from "./Disparo";

// Enquanto uma execução está na fila ou em andamento, a tela lê de novo a cada INTERVALO.
export const INTERVALO = 1000;
const ATIVOS: EstadoDaExecucao[] = ["na_fila", "em_andamento"];
const ativa = (estado: EstadoDaExecucao) => ATIVOS.includes(estado);

// Os estados em que a execução espera o arquiteto, na revisão ou na entrega.
export const NA_REVISAO: EstadoDaExecucao[] = ["esperando_revisao", "em_ajuste", "pronta_para_entrega", "entregando"];
const ESTADOS: Record<EstadoDaExecucao, [string, string]> = {
  na_fila: ["Na fila", "dot"],
  em_andamento: ["Em andamento", "dot"],
  esperando_revisao: ["Aguardando você", "r"],
  em_ajuste: ["Em ajuste", "dot"],
  pronta_para_entrega: ["Pronta para entregar", "r"],
  entregando: ["Entregando", "dot"],
  entregue: ["Entregue", "g"],
  falhou: ["Falhou", "k"],
  interrompida: ["Interrompida", "k"],
};
const FASES: Record<EstadoDaFase, [string, string]> = {
  na_fila: ["Na fila", "espera"],
  rodando: ["Rodando agora", "rodando"],
  feita: ["Concluída", "feita"],
  falhou: ["Parou aqui", "parada"],
  interrompida: ["Interrompida", "parada"],
};
const VEREDITOS: Record<Veredito, [string, string]> = {
  atende: ["Atende", "k"],
  ressalvas: ["Atende com ressalvas", ""],
  nao_atende: ["Não atende", "r"],
  sem_veredito: ["Sem veredito", "ro"],
};
const REGISTROS: Record<TipoDeRegistro, string> = { suposicao: "Suposições", critica: "Críticas", pergunta: "Perguntas ao arquiteto" };
const FONTES: Record<FonteLida["tipo"], string> = { jira: "Jira", confluence: "Confluence", mandate: "Mandates" };
const FILTROS = {
  todas: { rotulo: "Todas", estados: null },
  andamento: { rotulo: "Em andamento", estados: ATIVOS },
  revisao: { rotulo: "Aguardando você", estados: NA_REVISAO },
  paradas: { rotulo: "Paradas", estados: ["falhou", "interrompida"] },
  entregues: { rotulo: "Entregues", estados: ["entregue"] },
} as const satisfies Record<string, { rotulo: string; estados: readonly EstadoDaExecucao[] | null }>;
type Filtro = keyof typeof FILTROS;

const quando = (iso: string) => new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
const hora = (iso: string) => new Date(iso).toLocaleTimeString("pt-BR");
const reais = new Intl.NumberFormat("pt-BR", { minimumFractionDigits: 4, maximumFractionDigits: 4 });
export const tag = (texto: string, classe = "") => <span className={`tag ${classe}`}>{texto}</span>;

export function Estado({ estado, marcada }: { estado: EstadoDaExecucao; marcada: boolean }) {
  const [texto, classe] = ESTADOS[estado];
  return (
    <>
      {tag(texto, classe)} {marcada && tag("Marcada por um portão", "ro")}
    </>
  );
}

// Lê de novo a cada INTERVALO enquanto `seguir` diz que sim, ou depois de uma falha de rede,
// que mantém a última leitura boa na tela.
function useAoVivo<T>(ler: () => Promise<Resposta<T>>, seguir: (t: T) => boolean, chave: unknown) {
  const [leitura, setLeitura] = useState<Leitura<T>>({ tipo: "carregando" });
  useEffect(() => {
    let viva = true;
    let espera: number | undefined;
    const rodar = async () => {
      const r = await ler();
      if (!viva) return;
      setLeitura((antes) => (r.tipo === "ok" || antes.tipo !== "ok" ? r : antes));
      if ((r.tipo === "ok" && seguir(r.corpo)) || r.tipo === "sem-resposta") espera = window.setTimeout(rodar, INTERVALO);
    };
    void rodar();
    return () => {
      viva = false;
      clearTimeout(espera);
    };
    // `ler` e `seguir` são funções novas a cada render; a chave diz quando ler outra coisa.
  }, [chave]);
  return leitura;
}

const faseDoResumo = (r: ResumoDaExecucao) => {
  if (r.fase) return `Fase ${r.fase.numero} de ${r.fase.de}: ${r.fase.nome}`;
  if (r.estado === "na_fila") return "Na fila";
  if (r.estado === "em_andamento") return "Lendo o card";
  if (r.estado === "falhou" || r.estado === "interrompida") return "Antes da primeira fase";
  return "Todas as fases concluídas";
};

export function TelaExecucoes({ avisar }: { avisar: (t: string) => void }) {
  const lista = useAoVivo(execucoes.listar, (rs) => rs.some((r) => ativa(r.estado)), "lista");
  const [filtro, setFiltro] = useState<Filtro>("todas");
  return (
    <>
      <Cabecalho
        eyebrow="Trabalhar"
        titulo="Execuções"
        lead="Cada execução é um workflow rodando sobre um card do Jira. Os agentes seguem sozinhos até o fim; o que não sabem vira suposição para você conferir na revisão."
        acoes={<Disparar avisar={avisar} />}
      />
      <div className="chips" role="group" aria-label="Filtrar execuções">
        {(Object.entries(FILTROS) as [Filtro, (typeof FILTROS)[Filtro]][]).map(([k, f]) => (
          <button key={k} type="button" aria-pressed={filtro === k} onClick={() => setFiltro(k)}>
            {f.rotulo}
          </button>
        ))}
      </div>
      <ComLeitura leitura={lista}>
        {(rs) => {
          const estados: readonly EstadoDaExecucao[] | null = FILTROS[filtro].estados;
          const vistas = rs.filter((r) => estados === null || estados.includes(r.estado));
          return vistas.length ? <TabelaDeExecucoes execucoes={vistas} /> : <p className="vazio">{rs.length ? "Nenhuma execução neste filtro." : "Nenhuma execução ainda. Dispare um workflow sobre um card do Jira."}</p>;
        }}
      </ComLeitura>
    </>
  );
}

function TabelaDeExecucoes({ execucoes: rs }: { execucoes: ResumoDaExecucao[] }) {
  return (
    <table className="stack">
      <thead>
        <tr>
          <th>Execução</th>
          <th>Card</th>
          <th>Workflow</th>
          <th>Fase</th>
          <th>Estado</th>
          <th>Início</th>
        </tr>
      </thead>
      <tbody>
        {rs.map((r) => (
          <tr key={r.id}>
            <td data-l="Execução">
              <a href={`#execucao/${r.id}`}>
                <b>#{r.id}</b>
              </a>
            </td>
            <td data-l="Card">
              <b>{r.card.chave}</b>
              <br />
              <span className="hint">{r.card.titulo ?? "Card ainda não lido"}</span>
            </td>
            <td data-l="Workflow">{r.workflow}</td>
            <td data-l="Fase">{faseDoResumo(r)}</td>
            <td data-l="Estado">
              <Estado estado={r.estado} marcada={r.marcada} />
            </td>
            <td data-l="Início">{quando(r.criada_em)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function TelaExecucao({ param, avisar }: { param: string; avisar: (t: string) => void }) {
  const id = /^\d+$/.test(param) ? Number(param) : null;
  if (id === null) return <p className="vazio">Abra uma execução pela lista de <a href="#execucoes">Execuções</a>.</p>;
  return <ExecucaoAberta id={id} avisar={avisar} />;
}

function ExecucaoAberta({ id, avisar }: { id: number; avisar: (t: string) => void }) {
  // Cada retomada volta a ler a execução ao vivo até ela parar de novo.
  const [rodada, setRodada] = useState(0);
  const leitura = useAoVivo(() => execucoes.ler(id), (x) => ativa(x.estado), `${id}:${rodada}`);
  const [agentes] = useLeitura(() => cadastros.listar(AGENTES));
  const nomes = new Map(agentes.tipo === "ok" ? agentes.corpo.map((a) => [a.numero, a.conteudo.nome]) : []);
  return <ComLeitura leitura={leitura}>{(x) => <Detalhe x={x} nomes={nomes} avisar={avisar} retomada={() => setRodada((r) => r + 1)} />}</ComLeitura>;
}

const custo = (x: Execucao) => {
  const usos = x.passos.flatMap((p) => (p.uso ? [p.uso] : []));
  if (!usos.length || usos.some((u) => u.custo_usd === null)) return null;
  return usos.reduce((s, u) => s + (u.custo_usd ?? 0), 0);
};

type PropsDoDetalhe = { x: Execucao; nomes: Map<number, string>; avisar: (t: string) => void; retomada: () => void };

function Detalhe({ x, nomes, avisar, retomada }: PropsDoDetalhe) {
  const perguntas = x.registros.filter((r) => r.tipo === "pergunta").length;
  const gasto = custo(x);
  const parou = x.estado === "falhou" || x.estado === "interrompida";
  const [recusa, setRecusa] = useState<Problema | null>(null);
  const [retomando, setRetomando] = useState(false);
  const retomar = async () => {
    setRetomando(true);
    const r = await execucoes.retomar(x.id);
    setRetomando(false);
    if (r.tipo !== "ok") return setRecusa(r);
    setRecusa(null);
    avisar(`Execução #${x.id} retomada.`);
    retomada();
  };
  return (
    <>
      <Cabecalho
        eyebrow={
          <>
            <a href="#execucoes">Execuções</a> · #{x.id} · {x.card.chave} · {x.workflow.nome} (versão {x.workflow.versao})
          </>
        }
        titulo={x.card.titulo ?? `Card ${x.card.chave}`}
        lead={
          <>
            <Estado estado={x.estado} marcada={x.marcada} />{" "}
            <span className="hint">
              Início {quando(x.criada_em)}
              {x.card.origem === "colado" ? " · card colado no disparo" : ""}
              {gasto !== null ? ` · US$ ${reais.format(gasto)}` : ""}
            </span>
          </>
        }
        acoes={
          x.estado === "esperando_revisao" ? (
            <a className="b red" href={`#revisao/${x.id}`}>
              Revisar agora{perguntas ? ` (${plural(perguntas, "pergunta", "perguntas")})` : ""}
            </a>
          ) : NA_REVISAO.includes(x.estado) || x.estado === "entregue" ? (
            <a className="b lin" href={`#revisao/${x.id}`}>
              {x.estado === "entregue" ? "Ver a revisão e a entrega" : "Abrir a revisão"}
            </a>
          ) : x.estado === "interrompida" ? (
            <>
              <button type="button" className="b red" disabled={retomando} onClick={() => void retomar()}>
                Retomar
              </button>
              <Disparar avisar={avisar} workflow={x.workflow.numero} card={x.card.chave} rotulo="Disparar de novo" classe="b lin" />
            </>
          ) : parou ? (
            <Disparar avisar={avisar} workflow={x.workflow.numero} card={x.card.chave} rotulo="Disparar de novo" />
          ) : null
        }
      />
      {parou && (
        <div className="alerta" role="alert">
          <h3>{x.estado === "falhou" ? "A execução parou" : "A execução foi interrompida"}</h3>
          <p>{x.motivo}</p>
          {recusa && <p className="erro">{mensagem(recusa)}</p>}
          <p className="hint">
            {x.estado === "falhou"
              ? "Os agentes só param quando é impossível seguir. Resolva o motivo e dispare de novo."
              : "Retomar segue da fase que parou. As fases concluídas, os registros e os artefatos ficam."}
          </p>
        </div>
      )}
      {x.direcionamento && (
        <>
          <h2>Direcionamento do arquiteto</h2>
          <p style={{ maxWidth: "76ch" }}>{x.direcionamento}</p>
        </>
      )}
      <h2>Fases</h2>
      <div className="trilho">
        {x.passos.map((p, i) => (
          <Fase key={i} n={i + 1} p={p} nomes={nomes} />
        ))}
      </div>
      <div className="duasd">
        <section>
          <h2>Diário da atividade</h2>
          <Diario x={x} />
        </section>
        <section>
          <h2>Fontes consultadas</h2>
          <Fontes passos={x.passos} />
          <h2>Suposições, críticas e perguntas</h2>
          <Registros registros={x.registros} passos={x.passos} />
        </section>
      </div>
      <h2>Artefatos</h2>
      <Artefatos passos={x.passos} />
    </>
  );
}

function Fase({ n, p, nomes }: { n: number; p: PassoDaExecucao; nomes: Map<number, string> }) {
  const [texto, classe] = FASES[p.estado];
  return (
    <div className={`fase ${classe}`} role="group" aria-label={`Fase ${n}: ${p.fase.nome}`}>
      <span className="num">{n}</span>
      <h3>{p.fase.nome}</h3>
      <p className="hint">{p.agente?.nome ?? nomes.get(p.fase.agente) ?? `Agente ${p.fase.agente}`}</p>
      <p>{p.estado === "rodando" ? tag(texto, "dot") : texto}</p>
      {p.estado === "rodando" && p.andamento.length > 0 && <p className="hint">{p.andamento[p.andamento.length - 1]}</p>}
      {p.fase.portao && (
        <>
          <p className="portao">
            Portão {p.portao ? tag(...VEREDITOS[p.portao.veredito]) : <span className="hint">veredito no fim da fase</span>}
          </p>
          <p className="hint">{p.portao ? p.portao.motivo : p.fase.portao.criterio}</p>
        </>
      )}
    </div>
  );
}

const CLASSE_DO_EVENTO: Partial<Record<Evento["tipo"], string>> = { portao: "gate", falha: "parada" };

function Diario({ x }: { x: Execucao }) {
  const rodando = x.passos.find((p) => p.estado === "rodando");
  return (
    <ol className="diario" aria-label="Diário da atividade">
      {x.linha_do_tempo.map((e, i) => (
        <li key={i} className={CLASSE_DO_EVENTO[e.tipo]}>
          <time dateTime={e.em}>{hora(e.em)}</time>
          <div>
            <b>{e.quem}</b>
            <span>{e.texto}</span>
          </div>
        </li>
      ))}
      {ativa(x.estado) && (
        <li>
          <time>agora</time>
          <div>
            {tag(x.estado === "na_fila" ? "Na fila" : "Trabalhando", "dot")}
            {rodando?.andamento.length ? <span className="hint"> {rodando.andamento[rodando.andamento.length - 1]}</span> : null}
          </div>
        </li>
      )}
    </ol>
  );
}

function Fontes({ passos }: { passos: PassoDaExecucao[] }) {
  // Cada fonte uma vez, com os agentes que a leram.
  const lidas = new Map<string, { fonte: FonteLida; por: Set<string> }>();
  for (const p of passos)
    for (const f of p.rastro.fontes) {
      const chave = `${f.tipo}:${f.id}`;
      const vista = lidas.get(chave) ?? { fonte: f, por: new Set<string>() };
      vista.por.add(p.agente?.nome ?? "");
      lidas.set(chave, vista);
    }
  const grupos = (Object.keys(FONTES) as FonteLida["tipo"][]).map((t) => [t, [...lidas.values()].filter((v) => v.fonte.tipo === t)] as const).filter(([, l]) => l.length);
  if (!grupos.length) return <p className="hint">Nenhuma fonte lida ainda.</p>;
  return (
    <div className="fontes">
      {grupos.map(([t, l]) => (
        <div key={t}>
          <h3>{FONTES[t]}</h3>
          <ul>
            {l.map(({ fonte, por }) => (
              <li key={fonte.id}>
                <b>{fonte.id}</b> {fonte.titulo}
                <br />
                <span className="hint">lido por {[...por].filter(Boolean).join(", ")}</span>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  );
}

function Registros({ registros, passos }: { registros: Registro[]; passos: PassoDaExecucao[] }) {
  if (!registros.length) return <p className="hint">Nenhum até agora.</p>;
  return (
    <>
      {(Object.keys(REGISTROS) as TipoDeRegistro[]).map((t) => {
        const doTipo = registros.filter((r) => r.tipo === t);
        return (
          doTipo.length > 0 && (
            <section key={t} aria-label={REGISTROS[t]}>
              <h3>
                {REGISTROS[t]} <span className="hint">{doTipo.length}</span>
              </h3>
              {doTipo.map((r) => (
                <div className="sup" key={r.codigo}>
                  <p>
                    {tag(r.codigo)}{" "}
                    <span className="hint">
                      {r.autor} · fase {r.fase}, {passos[r.fase - 1]?.fase.nome}
                    </span>{" "}
                    {t === "pergunta" && tag("Esperando você", "ro")}
                  </p>
                  <p>{r.texto}</p>
                </div>
              ))}
            </section>
          )
        );
      })}
    </>
  );
}

function Artefatos({ passos }: { passos: PassoDaExecucao[] }) {
  // A versão mais nova de cada artefato, com a fase que a entregou.
  const ultimos = new Map<number, { entregue: ArtefatoEntregue; fase: number }>();
  passos.forEach((p, i) => {
    for (const a of p.rastro.artefatos) {
      const antes = ultimos.get(a.id);
      if (!antes || antes.entregue.versao < a.versao) ultimos.set(a.id, { entregue: a, fase: i + 1 });
    }
  });
  if (!ultimos.size) return <p className="vazio">Nenhum artefato entregue ainda.</p>;
  return (
    <>
      {[...ultimos.values()].map(({ entregue, fase }) => (
        <ArtefatoEntregueNaTela key={entregue.id} entregue={entregue} onde={`versão ${entregue.versao}, entregue na fase ${fase}, ${passos[fase - 1].fase.nome}`} />
      ))}
    </>
  );
}

// O Início: o que roda e o que espera o arquiteto.
export function TelaInicio({ avisar }: { avisar: (t: string) => void }) {
  const lista = useAoVivo(execucoes.listar, (rs) => rs.some((r) => ativa(r.estado)), "inicio");
  const dia = new Date().toLocaleDateString("pt-BR", { weekday: "long", day: "numeric", month: "long" });
  return (
    <>
      <Cabecalho
        eyebrow={dia.charAt(0).toUpperCase() + dia.slice(1)}
        titulo="Início"
        lead="O que está rodando, o que espera por você e os atalhos do dia."
        acoes={
          <>
            <Disparar avisar={avisar} />
            <a className="b lin" href="#conversa">
              Conversar com agente
            </a>
          </>
        }
      />
      <ComLeitura leitura={lista}>
        {(rs) => {
          const andamento = rs.filter((r) => ativa(r.estado));
          const revisar = rs.filter((r) => NA_REVISAO.includes(r.estado));
          const paradas = rs.filter((r) => r.estado === "falhou" || r.estado === "interrompida");
          return (
            <>
              <div className="nums">
                <Numero n={andamento.length} rotulo="em andamento" />
                <Numero n={revisar.length} rotulo={revisar.length === 1 ? "execução para revisar" : "execuções para revisar"} destaque />
                <Numero n={paradas.length} rotulo={paradas.length === 1 ? "parada" : "paradas"} />
              </div>
              <Secao titulo="Em andamento" vazio="Nada rodando agora. Dispare um workflow a partir de um card do Jira." itens={andamento} />
              <Secao titulo="Aguardando você" vazio="Nenhuma execução espera revisão." itens={revisar} />
              {paradas.length > 0 && <Secao titulo="Paradas" vazio="" itens={paradas} />}
            </>
          );
        }}
      </ComLeitura>
    </>
  );
}

function Numero({ n, rotulo, destaque }: { n: number; rotulo: string; destaque?: boolean }) {
  return (
    <div>
      <span className={`num${destaque && n ? " r" : ""}`}>{n}</span>
      <p>{rotulo}</p>
    </div>
  );
}

function Secao({ titulo, vazio, itens }: { titulo: string; vazio: ReactNode; itens: ResumoDaExecucao[] }) {
  return (
    <>
      <h2>{titulo}</h2>
      {itens.length ? (
        <div className="lista">
          {itens.map((r) => (
            <a className="item" key={r.id} href={`#execucao/${r.id}`}>
              <span className="id">#{r.id}</span>
              <span>
                <b>{r.card.chave}</b> {r.card.titulo ?? ""}
                <br />
                <span className="hint">
                  {r.workflow} · {faseDoResumo(r)}
                </span>
              </span>
              <span>
                <Estado estado={r.estado} marcada={r.marcada} />
              </span>
            </a>
          ))}
        </div>
      ) : (
        <p className="vazio">{vazio}</p>
      )}
    </>
  );
}
