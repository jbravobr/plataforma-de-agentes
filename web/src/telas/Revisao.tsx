import {
  useCallback,
  useEffect,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import {
  ARTEFATOS,
  artefatos as osArtefatos,
  cadastros,
  entregas,
  revisoes,
  type ArtefatoNaRevisao,
  type ArtefatoVisto,
  type Citacao,
  type ConfrontoNaRevisao,
  type CriticaNaRevisao,
  type DestinoNoConfluence,
  type DivergenciaNaRevisao,
  type EstadoDaExecucao,
  type EstadoDoDestino,
  type Espacos,
  type PaginasDoEspaco,
  type PerguntaNaRevisao,
  type Resposta,
  type SuposicaoNaRevisao,
  type VistaDaEntrega,
  type VistaDaRevisao,
} from "../api";
import { desenhar, emTamanhoNatural, pngDoSvg } from "../mermaid";
import {
  Cabecalho,
  ComLeitura,
  mensagem,
  plural,
  setasNasAbas,
  type Leitura,
  type Problema,
} from "../pecas";
import { VisorDoArtefato } from "./Artefato";
import { Estado, INTERVALO, tag, VEREDITOS } from "./Execucoes";

const ESPERANDO: EstadoDaExecucao[] = [
  "em_ajuste",
  "em_confronto",
  "entregando",
];
const ANTES: EstadoDaExecucao[] = [
  "na_fila",
  "em_andamento",
  "falhou",
  "interrompida",
];

type Aplicar = (r: Resposta<VistaDaRevisao>) => Problema | null;

export function TelaRevisao({
  param,
  avisar,
}: {
  param: string;
  avisar: (t: string) => void;
}) {
  const id = /^\d+$/.test(param) ? Number(param) : null;
  if (id === null)
    return <p className="vazio">Abra a revisão pela execução.</p>;
  return <Revisao id={id} avisar={avisar} />;
}

function Revisao({ id, avisar }: { id: number; avisar: (t: string) => void }) {
  const [leitura, setLeitura] = useState<Leitura<VistaDaRevisao>>({
    tipo: "carregando",
  });
  const [entrega, setEntrega] = useState<VistaDaEntrega | null>(null);
  const [rodada, setRodada] = useState(0);
  const ler = useCallback(async () => {
    const [r, e] = await Promise.all([revisoes.ver(id), entregas.ver(id)]);
    setLeitura((antes) => (r.tipo === "ok" || antes.tipo !== "ok" ? r : antes));
    if (e.tipo === "ok") setEntrega(e.corpo);
    return r;
  }, [id]);
  useEffect(() => {
    let viva = true;
    let espera: number | undefined;
    const rodar = async () => {
      const r = await ler();
      if (
        viva &&
        ((r.tipo === "ok" && ESPERANDO.includes(r.corpo.estado)) ||
          r.tipo === "sem-resposta")
      )
        espera = window.setTimeout(rodar, INTERVALO);
    };
    void rodar();
    return () => {
      viva = false;
      clearTimeout(espera);
    };
  }, [ler, rodada]);
  // Toda ação devolve a revisão; a entrega e a leitura ao vivo vêm na rodada seguinte.
  const aplicar: Aplicar = (r) => {
    if (r.tipo !== "ok") return r;
    setLeitura(r);
    setRodada((n) => n + 1);
    return null;
  };
  const recarregar = () => setRodada((n) => n + 1);
  return (
    <ComLeitura leitura={leitura}>
      {(v) => (
        <>
          <Cabecalho
            eyebrow={
              <>
                <a href="#execucoes">Execuções</a> ·{" "}
                <a href={`#execucao/${v.id}`}>#{v.id}</a> · {v.card.chave} ·
                Revisão
              </>
            }
            titulo={v.card.titulo ?? `Card ${v.card.chave}`}
            lead="Responda às perguntas e decida cada artefato. As respostas entram no ADR, que o agente refaz com elas."
            acoes={<Estado estado={v.estado} marcada={v.marcada} />}
          />
          {ANTES.includes(v.estado) ? (
            <div className="alerta" role="status">
              <h3>
                {v.estado === "falhou" || v.estado === "interrompida"
                  ? "Esta execução parou antes da revisão"
                  : "Os agentes ainda estão trabalhando"}
              </h3>
              <p>
                {v.motivo ??
                  "A revisão abre quando a última fase terminar. Acompanhe na execução."}
              </p>
              <p>
                <a className="b" href={`#execucao/${v.id}`}>
                  Ver a execução
                </a>
              </p>
            </div>
          ) : (
            <>
              {v.motivo && v.estado === "esperando_revisao" && (
                <div className="alerta falha" role="alert">
                  <h3>O último pedido não saiu</h3>
                  <p>{v.motivo}</p>
                </div>
              )}
              <Partes v={v} />
              <GerarPngs vista={v} aoGerar={recarregar} />
              <Divergencias v={v} aplicar={aplicar} avisar={avisar} />
              <Perguntas v={v} aplicar={aplicar} avisar={avisar} />
              <Criticas v={v} aplicar={aplicar} avisar={avisar} />
              <Suposicoes v={v} aplicar={aplicar} avisar={avisar} />
              <Artefatos
                v={v}
                aplicar={aplicar}
                avisar={avisar}
                aoGerarPng={recarregar}
              />
              {v.confronto && (
                <Confronto
                  id={v.id}
                  c={v.confronto}
                  confrontando={v.estado === "em_confronto"}
                  aplicar={aplicar}
                  avisar={avisar}
                />
              )}
              <Entrega
                v={v}
                entrega={entrega}
                setEntrega={setEntrega}
                recarregar={recarregar}
                avisar={avisar}
              />
            </>
          )}
        </>
      )}
    </ComLeitura>
  );
}

function irPara(id: string) {
  const titulo = document.getElementById(id);
  titulo?.scrollIntoView();
  titulo?.focus({ preventScroll: true });
}

function Partes({ v }: { v: VistaDaRevisao }) {
  const semResposta = v.perguntas.filter((p) => !fechada(p)).length;
  const semDecisao = v.divergencias.filter((d) => !fechada(d)).length;
  const criticasAbertas = v.criticas.filter((c) => c.aberta).length;
  const paraConferir = v.suposicoes.filter((s) => !s.conferencia).length;
  const paraDecidir = v.artefatos.filter((a) => a.situacao !== "aceito").length;
  return (
    <nav className="nums" aria-label="Partes da revisão">
      {v.divergencias.length > 0 && (
        <Parte
          id="divergencias"
          espera={semDecisao > 0}
          valor={semDecisao}
          rotulo={semDecisao === 1 ? "choque de regras" : "choques de regras"}
        />
      )}
      <Parte
        id="perguntas"
        espera={semResposta > 0}
        valor={semResposta}
        rotulo={
          semResposta === 1 ? "pergunta sem resposta" : "perguntas sem resposta"
        }
      />
      {v.criticas.length > 0 && (
        <Parte
          id="criticas"
          espera={criticasAbertas > 0}
          valor={criticasAbertas}
          rotulo={criticasAbertas === 1 ? "crítica aberta" : "críticas abertas"}
        />
      )}
      {v.suposicoes.length > 0 && (
        <Parte
          id="suposicoes"
          valor={paraConferir}
          rotulo={
            paraConferir === 1
              ? "suposição para conferir"
              : "suposições para conferir"
          }
        />
      )}
      {v.artefatos.length > 0 && (
        <Parte
          id="artefatos"
          espera={paraDecidir > 0}
          valor={paraDecidir}
          rotulo={
            paraDecidir === 1
              ? "artefato para decidir"
              : "artefatos para decidir"
          }
        />
      )}
      <Parte
        id="entrega"
        valor="Entrega"
        rotulo={
          v.estado === "entregue"
            ? "feita"
            : v.pendencias.length
              ? "abre no fim da revisão"
              : "aberta"
        }
      />
    </nav>
  );
}

function Parte({
  id,
  valor,
  rotulo,
  espera = false,
}: {
  id: string;
  valor: ReactNode;
  rotulo: string;
  espera?: boolean;
}) {
  return (
    <button
      type="button"
      className={espera ? "espera" : undefined}
      onClick={() => irPara(id)}
    >
      <b>{valor}</b> <span>{rotulo}</span>
    </button>
  );
}

const travada = (v: VistaDaRevisao) => ESPERANDO.includes(v.estado);

const fechada = (p: PerguntaNaRevisao) =>
  p.resposta !== null && p.resposta.tipo !== "nao_sei";

function origemDo(onde: string, v: VistaDaRevisao): string {
  if (onde === "card") return `Card ${v.card.chave}`;
  if (onde === "direcionamento") return "Seu direcionamento";
  if (/^\d+$/.test(onde)) return `Página ${onde} do Confluence`;
  if (/^[PSCD]\d+$/.test(onde)) return `Sua decisão em ${onde}`;
  const artefato = /^artefato (\d+)$/.exec(onde);
  if (artefato) {
    const a = v.artefatos.find((x) => x.id === Number(artefato[1]));
    if (a) return `${ARTEFATOS[a.tipo]} · ${a.titulo}`;
  }
  return onde;
}

function Trechos({ de, v }: { de: Citacao[]; v: VistaDaRevisao }) {
  return (
    <div className="trechos">
      {de.map((t) => (
        <figure key={`${t.onde}-${t.trecho}`}>
          <blockquote>{t.trecho}</blockquote>
          <figcaption>{origemDo(t.onde, v)}</figcaption>
        </figure>
      ))}
    </div>
  );
}

function Divergencias({
  v,
  aplicar,
  avisar,
}: {
  v: VistaDaRevisao;
  aplicar: Aplicar;
  avisar: (t: string) => void;
}) {
  if (!v.divergencias.length) return null;
  const trechos = (d: DivergenciaNaRevisao) => (
    <>
      <Trechos de={d.trechos} v={v} />
      {d.caso && (
        <p>
          <b>Um caso:</b> {d.caso}
        </p>
      )}
    </>
  );
  return (
    <section aria-labelledby="divergencias">
      <h2 id="divergencias" tabIndex={-1}>
        Regras que se chocam
      </h2>
      <p className="hint">
        Estes trechos dão respostas diferentes para o mesmo caso. Diga qual
        vale. Nenhum agente escolheu por você.
      </p>
      {v.divergencias.map((d) => (
        <Pergunta
          key={d.codigo}
          id={v.id}
          p={d}
          travada={travada(v)}
          aplicar={aplicar}
          avisar={avisar}
          descarte="Não há choque"
        >
          {trechos(d)}
        </Pergunta>
      ))}
    </section>
  );
}

function Criticas({
  v,
  aplicar,
  avisar,
}: {
  v: VistaDaRevisao;
  aplicar: Aplicar;
  avisar: (t: string) => void;
}) {
  if (!v.criticas.length && !v.portoes.length) return null;
  const paraDecidir = (c: CriticaNaRevisao) => c.aberta || c.resposta !== null;
  const tratadas = v.criticas.filter((c) => c.resolvida && !paraDecidir(c));
  const avisos = v.criticas.filter((c) => !c.resolvida && !paraDecidir(c));
  return (
    <section aria-labelledby="criticas">
      <h2 id="criticas" tabIndex={-1}>
        Críticas e portões
      </h2>
      {v.portoes.map((p) => (
        <p key={p.fase} className="portao-na-revisao">
          {tag(...VEREDITOS[p.portao.veredito])}{" "}
          <span>
            <b>Portão da fase {p.nome_da_fase}.</b> {p.portao.motivo}
          </span>
        </p>
      ))}
      {v.criticas.filter(paraDecidir).map((c) => (
        <Pergunta
          key={c.codigo}
          id={v.id}
          p={c}
          travada={travada(v)}
          aplicar={aplicar}
          avisar={avisar}
          descarte="Não muda nada"
        />
      ))}
      {avisos.map((c) => (
        <div className="q" key={c.codigo}>
          <p>
            {tag(c.codigo)} {c.texto}
          </p>
        </div>
      ))}
      {tratadas.length > 0 && (
        <details>
          <summary>
            {plural(
              tratadas.length,
              "crítica já tratada",
              "críticas já tratadas",
            )}
          </summary>
          {tratadas.map((c) => (
            <div className="q" key={c.codigo}>
              <p>
                {tag(c.codigo)} {c.texto}
              </p>
              {c.resolvida && <Trechos de={[c.resolvida]} v={v} />}
            </div>
          ))}
        </details>
      )}
    </section>
  );
}

function Confronto({
  id,
  c,
  confrontando,
  aplicar,
  avisar,
}: {
  id: number;
  c: ConfrontoNaRevisao;
  confrontando: boolean;
  aplicar: Aplicar;
  avisar: (t: string) => void;
}) {
  const [problema, setProblema] = useState<Problema | null>(null);
  const pedir = async () => {
    const falhou = aplicar(await revisoes.confrontar(id));
    setProblema(falhou);
    if (!falhou) avisar("Confronto das regras pedido.");
  };
  const situacao = confrontando
    ? "Comparando o card, as fontes, as suas respostas e os artefatos. Leva alguns minutos."
    : c.passadas === 0
      ? "O confronto do fim das fases não saiu. Peça de novo: sem ele, uma contradição entre as fontes pode passar sem aviso."
      : !c.mudou
        ? "O card, as fontes, as suas respostas e os artefatos foram comparados na versão atual."
        : c.passadas < c.de
          ? "Houve mudança depois da última comparação. Termine a revisão e compare de novo antes de entregar."
          : "Houve mudança depois da última comparação, e ela não se repete mais. Confira você o que mudou antes de entregar.";
  return (
    <section aria-labelledby="confronto">
      <h2 id="confronto" tabIndex={-1}>
        Confronto das regras
      </h2>
      <p role="status">
        {confrontando && tag("Confrontando", "dot")} {situacao}
      </p>
      {c.notas.length > 0 && (
        <details>
          <summary>O que o modelo deu por certo ou deixou de fora</summary>
          <ul>
            {c.notas.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </details>
      )}
      {c.pode && (
        <div className="acoes">
          <button type="button" className="b pri" onClick={() => void pedir()}>
            Confrontar as regras
          </button>
        </div>
      )}
      {problema && (
        <p className="erro" role="alert">
          {mensagem(problema)}
        </p>
      )}
    </section>
  );
}

function Perguntas({
  v,
  aplicar,
  avisar,
}: {
  v: VistaDaRevisao;
  aplicar: Aplicar;
  avisar: (t: string) => void;
}) {
  const pendentes = v.perguntas.filter((p) => !fechada(p));
  const respondidas = v.perguntas.filter(fechada);
  const fases = [
    ...new Map(pendentes.map((p) => [p.fase, p.nome_da_fase])).entries(),
  ];
  return (
    <section aria-labelledby="perguntas">
      <h2 id="perguntas" tabIndex={-1}>
        Perguntas ao arquiteto
      </h2>
      {!v.perguntas.length && (
        <p className="vazio">
          Os agentes não fizeram perguntas nesta execução.
        </p>
      )}
      {fases.map(([fase, nome]) => (
        <div key={fase}>
          <h3>
            Fase {fase} · {nome}{" "}
            <span className="hint">
              {plural(
                pendentes.filter((p) => p.fase === fase).length,
                "esperando você",
                "esperando você",
              )}
            </span>
          </h3>
          {pendentes
            .filter((p) => p.fase === fase)
            .map((p) => (
              <Pergunta
                key={p.codigo}
                id={v.id}
                p={p}
                travada={travada(v)}
                aplicar={aplicar}
                avisar={avisar}
              />
            ))}
        </div>
      ))}
      {respondidas.length > 0 && (
        <div>
          <h3>Respondidas</h3>
          {respondidas.map((p) => (
            <Pergunta
              key={p.codigo}
              id={v.id}
              p={p}
              travada={travada(v)}
              aplicar={aplicar}
              avisar={avisar}
            />
          ))}
        </div>
      )}
    </section>
  );
}

function Pergunta({
  id,
  p,
  travada,
  aplicar,
  avisar,
  descarte,
  children,
}: {
  id: number;
  p: PerguntaNaRevisao;
  travada: boolean;
  aplicar: Aplicar;
  avisar: (t: string) => void;
  descarte?: string;
  children?: ReactNode;
}) {
  const [editando, setEditando] = useState(false);
  const [texto, setTexto] = useState(
    p.resposta?.tipo === "resposta" ? p.resposta.texto : "",
  );
  const [problema, setProblema] = useState<Problema | null>(null);
  const [enviando, setEnviando] = useState(false);
  const enviar = async (
    pedido: Promise<Resposta<VistaDaRevisao>>,
    aviso: string,
  ) => {
    setEnviando(true);
    const falhou = aplicar(await pedido);
    setEnviando(false);
    setProblema(falhou);
    if (!falhou) {
      setEditando(false);
      avisar(aviso);
    }
  };
  const campo = `resposta-${p.codigo}`;
  const decidida = fechada(p) && !editando;
  return (
    <div className="q">
      <p>
        {tag(p.codigo)} <span className="hint">registro do {p.autor}</span>{" "}
        {p.resposta?.tipo === "nao_sei" && tag("Você não sabe", "ressalva")}
      </p>
      <p className="perg">{p.texto}</p>
      {children}
      {p.resposta?.tipo === "nao_sei" && (
        <p className="hint">
          Continua aberta e segura a entrega. Leve a quem sabe e registre a
          resposta aqui.
        </p>
      )}
      {decidida ? (
        <div className="resp">
          <b>
            {p.resposta?.tipo === "descartada"
              ? `${descarte ?? "Descartada"}`
              : "Sua resposta"}
          </b>
          <p>
            {p.resposta?.tipo === "resposta" && p.resposta.texto}
            {p.resposta?.tipo === "descartada" && p.resposta.motivo}
          </p>
          <button
            type="button"
            className="b txt"
            disabled={travada}
            onClick={() => setEditando(true)}
          >
            Editar a resposta
          </button>
        </div>
      ) : (
        <form
          className="ctl"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            void enviar(
              revisoes.responder(id, p.codigo, texto),
              `Resposta de ${p.codigo} registrada. Ela entra no ADR.`,
            );
          }}
        >
          <label className="f" htmlFor={campo}>
            Sua resposta
          </label>
          <textarea
            id={campo}
            rows={2}
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
            placeholder={
              descarte
                ? `Diga o que vale, ou por que “${descarte.toLowerCase()}”.`
                : "Responda em uma ou duas frases. A resposta entra no ADR."
            }
          />
          {problema && (
            <p className="erro" role="alert">
              {problema.tipo === "invalido"
                ? (problema.erro.campos.texto ??
                  problema.erro.campos.motivo ??
                  problema.erro.erro)
                : mensagem(problema)}
            </p>
          )}
          <div className="acoes">
            <button className="b" disabled={travada || enviando}>
              Registrar resposta
            </button>
            {descarte && (
              <button
                type="button"
                className="b"
                disabled={travada || enviando}
                onClick={() =>
                  void enviar(
                    revisoes.descartar(id, p.codigo, texto),
                    `${p.codigo} descartada. O motivo entra no ADR.`,
                  )
                }
              >
                {descarte}
              </button>
            )}
            {p.resposta?.tipo !== "nao_sei" && (
              <button
                type="button"
                className="b txt"
                disabled={travada || enviando}
                onClick={() =>
                  void enviar(
                    revisoes.naoSaber(id, p.codigo),
                    `${p.codigo} continua aberta até alguém responder.`,
                  )
                }
              >
                Não sei
              </button>
            )}
            {editando && (
              <button
                type="button"
                className="b txt"
                onClick={() => setEditando(false)}
              >
                Cancelar
              </button>
            )}
          </div>
        </form>
      )}
    </div>
  );
}

// --- As suposições: confirmar ou corrigir ------------------------------------------------------

function Suposicoes({
  v,
  aplicar,
  avisar,
}: {
  v: VistaDaRevisao;
  aplicar: Aplicar;
  avisar: (t: string) => void;
}) {
  if (!v.suposicoes.length) return null;
  return (
    <section aria-labelledby="suposicoes">
      <h2 id="suposicoes" tabIndex={-1}>
        Suposições dos agentes
      </h2>
      <p className="hint">
        Confirme ou corrija cada uma. A conferência entra nos direcionamentos do
        ADR; conferir não é obrigatório para entregar.
      </p>
      {v.suposicoes.map((s) => (
        <Suposicao
          key={s.codigo}
          id={v.id}
          s={s}
          travada={travada(v)}
          aplicar={aplicar}
          avisar={avisar}
        />
      ))}
    </section>
  );
}

function Suposicao({
  id,
  s,
  travada,
  aplicar,
  avisar,
}: {
  id: number;
  s: SuposicaoNaRevisao;
  travada: boolean;
  aplicar: Aplicar;
  avisar: (t: string) => void;
}) {
  const [corrigindo, setCorrigindo] = useState(false);
  const [texto, setTexto] = useState(
    s.conferencia?.tipo === "corrigida" ? s.conferencia.correcao : "",
  );
  const [problema, setProblema] = useState<Problema | null>(null);
  const conferir = async (correcao: string | null) => {
    const falhou = aplicar(await revisoes.conferir(id, s.codigo, correcao));
    setProblema(falhou);
    if (!falhou) {
      setCorrigindo(false);
      avisar(
        correcao === null
          ? `Suposição ${s.codigo} confirmada.`
          : `Suposição ${s.codigo} corrigida.`,
      );
    }
  };
  const campo = `correcao-${s.codigo}`;
  return (
    <div className="q">
      <p>
        {tag(s.codigo)} <span className="hint">suposição do {s.autor}</span>{" "}
        {s.conferencia?.tipo === "confirmada" && tag("Confirmada", "certo")}
        {s.conferencia?.tipo === "corrigida" && tag("Corrigida", "certo")}
      </p>
      <p>{s.texto}</p>
      {s.conferencia?.tipo === "corrigida" && !corrigindo && (
        <div className="resp">
          <b>Sua correção</b>
          <p>{s.conferencia.correcao}</p>
        </div>
      )}
      {corrigindo ? (
        <form
          className="ctl"
          onSubmit={(e) => {
            e.preventDefault();
            void conferir(texto);
          }}
        >
          <label className="f" htmlFor={campo}>
            O que vale
          </label>
          <textarea
            id={campo}
            rows={2}
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
          />
          <div className="acoes">
            <button className="b" disabled={travada}>
              Registrar a correção
            </button>
            <button
              type="button"
              className="b txt"
              onClick={() => setCorrigindo(false)}
            >
              Cancelar
            </button>
          </div>
        </form>
      ) : (
        <div className="acoes">
          {s.conferencia?.tipo !== "confirmada" && (
            <button
              type="button"
              className="b sm"
              disabled={travada}
              onClick={() => void conferir(null)}
            >
              Confirmar
            </button>
          )}
          <button
            type="button"
            className="b txt"
            disabled={travada}
            onClick={() => setCorrigindo(true)}
          >
            Corrigir
          </button>
        </div>
      )}
      {problema && (
        <p className="erro" role="alert">
          {problema.tipo === "invalido"
            ? (problema.erro.campos.correcao ?? problema.erro.erro)
            : mensagem(problema)}
        </p>
      )}
    </div>
  );
}

// --- Os artefatos: abas verticais, o visor e a decisão -----------------------------------------

const SITUACOES = {
  aceito: ["Aceito", "certo"],
  refazendo: ["Refazendo", "dot"],
  para_decidir: ["Para decidir", "voce"],
} as const;

function situacaoDe(a: ArtefatoNaRevisao) {
  const [texto, classe] = SITUACOES[a.situacao];
  return tag(
    a.fora.length > 0 && a.situacao === "para_decidir"
      ? "Falta atualizar"
      : a.situacao === "para_decidir" && a.versao > 1
        ? `v${a.versao} para decidir`
        : texto,
    classe,
  );
}

function Artefatos({
  v,
  aplicar,
  avisar,
  aoGerarPng,
}: {
  v: VistaDaRevisao;
  aplicar: Aplicar;
  avisar: (t: string) => void;
  aoGerarPng: () => void;
}) {
  const [escolhido, setEscolhido] = useState<number | null>(null);
  if (!v.artefatos.length)
    return <p className="vazio">A execução não entregou artefatos.</p>;
  const a =
    v.artefatos.find((x) => x.id === escolhido) ??
    v.artefatos.find((x) => x.situacao !== "aceito") ??
    v.artefatos[0];
  return (
    <section aria-labelledby="artefatos">
      <h2 id="artefatos" tabIndex={-1}>
        Artefatos
      </h2>
      <div className="rev">
        <div
          className="abas-v"
          role="tablist"
          aria-label="Artefatos"
          onKeyDown={setasNasAbas}
        >
          {v.artefatos.map((x) => (
            <button
              key={x.id}
              type="button"
              role="tab"
              aria-selected={x.id === a.id}
              tabIndex={x.id === a.id ? 0 : -1}
              onClick={() => setEscolhido(x.id)}
            >
              <b>{ARTEFATOS[x.tipo]}</b>
              <span>{situacaoDe(x)}</span>
            </button>
          ))}
        </div>
        <Decisao
          key={`${a.id}-${a.versao}`}
          id={v.id}
          a={a}
          travada={travada(v)}
          aplicar={aplicar}
          avisar={avisar}
          aoGerarPng={aoGerarPng}
        />
      </div>
    </section>
  );
}

function Decisao({
  id,
  a,
  travada,
  aplicar,
  avisar,
  aoGerarPng,
}: {
  id: number;
  a: ArtefatoNaRevisao;
  travada: boolean;
  aplicar: Aplicar;
  avisar: (t: string) => void;
  aoGerarPng: () => void;
}) {
  const [ajustando, setAjustando] = useState(false);
  const [comentario, setComentario] = useState("");
  const [problema, setProblema] = useState<Problema | null>(null);
  const nome = ARTEFATOS[a.tipo];
  const fazer = async (r: Promise<Resposta<VistaDaRevisao>>, aviso: string) => {
    const falhou = aplicar(await r);
    setProblema(falhou);
    if (!falhou) {
      setAjustando(false);
      avisar(aviso);
    }
  };
  return (
    <div className="visor" role="tabpanel" aria-label={nome}>
      <div>
        <h3>
          {nome} · {a.titulo}
        </h3>
        <p className="hint">
          Versão {a.versao} · {a.autor}
          {a.fase ? ` · fase ${a.fase}` : ""}
          {a.nota ? ` · ajustado: “${a.nota}”` : ""}
        </p>
      </div>
      {a.fora.length > 0 && a.situacao === "para_decidir" && (
        <p className="alerta">
          O texto deste ADR é de antes do que você decidiu em{" "}
          {a.fora.join(", ")}. Uma regra antiga pode continuar nele: peça ao
          agente para atualizar antes de aceitar. Responda primeiro tudo o que
          falta e atualize uma vez só.
        </p>
      )}
      <Visor a={a} aoGerarPng={aoGerarPng} />
      <div className="acoes presas">
        {a.situacao === "aceito" ? (
          <>
            {tag("Aceito", "certo")}
            <button
              type="button"
              className="b txt"
              disabled={travada}
              onClick={() =>
                void fazer(
                  revisoes.desfazerAceite(id, a.id),
                  `Aceite do ${nome.toLowerCase()} desfeito.`,
                )
              }
            >
              Desfazer o aceite
            </button>
          </>
        ) : a.situacao === "refazendo" ? (
          tag(`${a.autor} está refazendo`, "dot")
        ) : (
          <>
            {a.fora.length > 0 ? (
              <button
                type="button"
                className="b pri"
                disabled={travada}
                onClick={() =>
                  void fazer(
                    revisoes.pedirAjuste(id, a.id, a.versao, null),
                    `${a.autor} está atualizando o ADR com as suas respostas.`,
                  )
                }
              >
                Atualizar com as respostas
              </button>
            ) : (
              <button
                type="button"
                className="b pri"
                disabled={travada}
                onClick={() =>
                  void fazer(
                    revisoes.aceitar(id, a.id, a.versao),
                    `${nome} aceito.`,
                  )
                }
              >
                Aceitar
              </button>
            )}
            <button
              type="button"
              className="b"
              disabled={travada}
              aria-expanded={ajustando}
              onClick={() => setAjustando(!ajustando)}
            >
              Pedir ajuste
            </button>
          </>
        )}
      </div>
      {ajustando && a.situacao === "para_decidir" && (
        <form
          className="ctl"
          onSubmit={(e) => {
            e.preventDefault();
            void fazer(
              revisoes.pedirAjuste(id, a.id, a.versao, comentario),
              `Ajuste pedido. ${a.autor} está refazendo o ${nome.toLowerCase()}.`,
            );
          }}
        >
          <label className="f" htmlFor={`ajuste-${a.id}`}>
            O que ajustar
          </label>
          <textarea
            id={`ajuste-${a.id}`}
            rows={3}
            value={comentario}
            onChange={(e) => setComentario(e.target.value)}
            placeholder="Ex.: mostre a DLQ no diagrama e troque o nome da fila para o padrão do catálogo."
          />
          <div className="acoes">
            <button className="b" disabled={travada}>
              Enviar o ajuste
            </button>
            <button
              type="button"
              className="b txt"
              onClick={() => setAjustando(false)}
            >
              Cancelar
            </button>
          </div>
        </form>
      )}
      {problema && (
        <p className="erro" role="alert">
          {problema.tipo === "invalido"
            ? (problema.erro.campos.comentario ?? problema.erro.erro)
            : mensagem(problema)}
        </p>
      )}
    </div>
  );
}

// O visor da U4 sobre a versão mais nova; o documento aparece como a revisão o mostra, com as
// respostas do arquiteto no ADR.
function Visor({
  a,
  aoGerarPng,
}: {
  a: ArtefatoNaRevisao;
  aoGerarPng: () => void;
}) {
  const [lido, setLido] = useState<Leitura<ArtefatoVisto>>({
    tipo: "carregando",
  });
  useEffect(() => {
    let viva = true;
    void osArtefatos.ler(a.id).then((r) => viva && setLido(r));
    return () => {
      viva = false;
    };
  }, [a.id, a.versao]);
  return (
    <ComLeitura leitura={lido}>
      {(artefato) => {
        const v = artefato.versoes.find((x) => x.versao === a.versao);
        if (!v) return <p className="hint">Esta versão não existe mais.</p>;
        const versao =
          a.documento === null
            ? v
            : {
                ...v,
                arquivos: v.arquivos.map((x) =>
                  x.formato === "md" ? { ...x, texto: a.documento } : x,
                ),
              };
        return (
          <VisorDoArtefato
            key={`${a.id}-${a.documento ?? ""}`}
            artefato={artefato}
            versao={versao}
            aoGerarPng={aoGerarPng}
          />
        );
      }}
    </ComLeitura>
  );
}

// O PNG de cada diagrama nasce no navegador, pelo desenhador da U4, antes de a entrega abrir:
// sem ele, a publicação recusa o diagrama.
function GerarPngs({
  vista,
  aoGerar,
}: {
  vista: VistaDaRevisao;
  aoGerar: () => void;
}) {
  const pendentes = vista.artefatos.filter(
    (a) => a.documento === null && !a.png_pronto,
  );
  const chave = pendentes.map((a) => `${a.id}-${a.versao}`).join(",");
  useEffect(() => {
    if (!pendentes.length) return;
    let viva = true;
    void (async () => {
      for (const a of pendentes) {
        const lido = await osArtefatos.ler(a.id);
        const v =
          lido.tipo === "ok"
            ? lido.corpo.versoes.find((x) => x.versao === a.versao)
            : undefined;
        const mmd = v?.arquivos.find((x) => x.formato === "mmd")?.texto;
        if (!viva || !mmd) continue;
        try {
          const png = await pngDoSvg(emTamanhoNatural(await desenhar(mmd)));
          await osArtefatos.enviarPng(a.id, a.versao, png);
        } catch {
          // O visor mostra o erro do desenho; a entrega segue recusando o diagrama sem PNG.
        }
      }
      if (viva) aoGerar();
    })();
    return () => {
      viva = false;
    };
    // A chave muda quando um diagrama novo fica sem PNG.
  }, [chave]);
  return null;
}

// --- A entrega ---------------------------------------------------------------------------------

function Entrega({
  v,
  entrega,
  setEntrega,
  recarregar,
  avisar,
}: {
  v: VistaDaRevisao;
  entrega: VistaDaEntrega | null;
  setEntrega: (e: VistaDaEntrega) => void;
  recarregar: () => void;
  avisar: (t: string) => void;
}) {
  if (v.pendencias.length)
    return (
      <section aria-labelledby="entrega">
        <h2 id="entrega" tabIndex={-1}>
          Entrega
        </h2>
        <div className="vazio">
          <p>A entrega abre quando a revisão terminar. Falta:</p>
          <ul>
            {v.pendencias.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        </div>
      </section>
    );
  if (!entrega) return null;
  const semPng = v.artefatos.filter(
    (a) => a.documento === null && !a.png_pronto,
  );
  const ocupada = travada(v) || semPng.length > 0;
  const aplicar = (r: Resposta<VistaDaEntrega>, aviso: string) => {
    if (r.tipo === "ok") {
      setEntrega(r.corpo);
      avisar(aviso);
    } else avisar(mensagem(r));
    recarregar();
  };
  return (
    <section aria-labelledby="entrega">
      <h2 id="entrega" tabIndex={-1}>
        Entrega
      </h2>
      {entrega.so_download && <p className="alerta">{entrega.so_download}</p>}
      {semPng.length > 0 && (
        <p className="hint" role="status">
          Gerando o PNG de{" "}
          {semPng
            .map((a) => `${ARTEFATOS[a.tipo].toLowerCase()} “${a.titulo}”`)
            .join("; ")}
          . A publicação e o download esperam por ele.
        </p>
      )}
      <div className="tres">
        {entrega.destinos.includes("confluence") && (
          <Confluence
            id={v.id}
            entrega={entrega}
            ocupada={ocupada}
            aplicar={aplicar}
          />
        )}
        {entrega.destinos.includes("jira") && (
          <Jira
            id={v.id}
            chave={v.card.chave}
            entrega={entrega}
            ocupada={travada(v)}
            aplicar={aplicar}
          />
        )}
        <Download
          id={v.id}
          entrega={entrega}
          ocupada={ocupada}
          recarregar={recarregar}
          avisar={avisar}
        />
      </div>
    </section>
  );
}

function Situacao({
  estado,
  feito,
}: {
  estado: EstadoDoDestino;
  feito: ReactNode;
}) {
  if (estado.estado === "feito") return <p className="ok">{feito}</p>;
  if (estado.estado === "falhou")
    return (
      <p className="erro" role="alert">
        {estado.motivo}
      </p>
    );
  return null;
}

function Confluence({
  id,
  entrega,
  ocupada,
  aplicar,
}: {
  id: number;
  entrega: VistaDaEntrega;
  ocupada: boolean;
  aplicar: (r: Resposta<VistaDaEntrega>, aviso: string) => void;
}) {
  const [destino, setDestino] = useState<DestinoNoConfluence>(
    entrega.destino_sugerido ?? { espaco: "", pai: null },
  );
  const [espacos, setEspacos] = useState<Espacos | null>(null);
  const [paginas, setPaginas] = useState<PaginasDoEspaco | null>(null);
  const [enviando, setEnviando] = useState(false);
  useEffect(() => {
    void cadastros.espacos().then((r) => {
      if (r.tipo !== "ok") return;
      setEspacos(r.corpo);
      setDestino((d) =>
        d.espaco || !r.corpo.espacos.length
          ? d
          : { espaco: r.corpo.espacos[0].chave, pai: null },
      );
    });
  }, []);
  useEffect(() => {
    if (!destino.espaco) return;
    let viva = true;
    void entregas
      .paginas(destino.espaco)
      .then((r) => viva && r.tipo === "ok" && setPaginas(r.corpo));
    return () => {
      viva = false;
    };
  }, [destino.espaco]);
  const publicar = async (e: FormEvent) => {
    e.preventDefault();
    setEnviando(true);
    const r = await entregas.publicar(id, destino);
    setEnviando(false);
    aplicar(
      r,
      r.tipo === "ok" && r.corpo.confluence.estado === "feito"
        ? "Página publicada no Confluence."
        : "A página não saiu. Veja o motivo na entrega.",
    );
  };
  const p = entrega.pagina;
  return (
    <section aria-labelledby="confluence">
      <h3 id="confluence">Publicar no Confluence</h3>
      <Situacao
        estado={entrega.confluence}
        feito={
          p && (
            <>
              Publicado em{" "}
              <a href={p.url} target="_blank" rel="noreferrer">
                {p.espaco} › {p.titulo}
              </a>{" "}
              (versão {p.versao}).
            </>
          )
        }
      />
      <form className="ctl" onSubmit={publicar}>
        <label className="f" htmlFor="espaco">
          Espaço
        </label>
        <select
          id="espaco"
          value={destino.espaco}
          onChange={(e) => setDestino({ espaco: e.target.value, pai: null })}
        >
          {!espacos?.espacos.some((s) => s.chave === destino.espaco) &&
            destino.espaco && (
              <option value={destino.espaco}>{destino.espaco}</option>
            )}
          {espacos?.espacos.map((s) => (
            <option key={s.chave} value={s.chave}>
              {s.chave} · {s.nome}
            </option>
          ))}
        </select>
        {espacos?.erro && <p className="hint">{espacos.erro}</p>}
        <label className="f" htmlFor="pai">
          Página-pai
        </label>
        <select
          id="pai"
          value={destino.pai ?? ""}
          onChange={(e) =>
            setDestino({ ...destino, pai: e.target.value || null })
          }
        >
          <option value="">Na raiz do espaço</option>
          {paginas?.paginas.map((x) => (
            <option key={x.id} value={x.id}>
              {x.titulo}
            </option>
          ))}
        </select>
        {paginas?.erro && <p className="hint">{paginas.erro}</p>}
        <div>
          <p>
            <b>O que vai para a página</b>
          </p>
          <ul className="arquivos">
            <li>
              <span>Página “{entrega.titulo_da_pagina}”</span>
              <span className="hint">ADR e curadoria</span>
            </li>
            {entrega.anexos.map((n) => (
              <li key={n}>
                <span>{n}</span>
                <span className="hint">
                  {n.endsWith(".png") ? "imagem na página" : "anexo"}
                </span>
              </li>
            ))}
          </ul>
        </div>
        {entrega.anexos.length > 0 && (
          <p className="hint">
            O Confluence não tem os apps de Mermaid nem de draw.io. Cada
            diagrama vai como imagem PNG na página, com o .drawio e o texto
            Mermaid anexados para quem quiser editar.
          </p>
        )}
        <button
          className="b pri"
          disabled={ocupada || enviando || !destino.espaco}
        >
          {enviando ? "Publicando…" : p ? "Publicar de novo" : "Publicar"}
        </button>
      </form>
    </section>
  );
}

function Jira({
  id,
  chave,
  entrega,
  ocupada,
  aplicar,
}: {
  id: number;
  chave: string;
  entrega: VistaDaEntrega;
  ocupada: boolean;
  aplicar: (r: Resposta<VistaDaEntrega>, aviso: string) => void;
}) {
  const [enviando, setEnviando] = useState(false);
  const semPagina = entrega.confluence.estado !== "feito";
  const comentar = async () => {
    setEnviando(true);
    const r = await entregas.comentar(id);
    setEnviando(false);
    aplicar(
      r,
      r.tipo === "ok" && r.corpo.jira.estado === "feito"
        ? `Comentário publicado em ${chave}.`
        : "O comentário não saiu. Veja o motivo na entrega.",
    );
  };
  return (
    <section aria-labelledby="jira">
      <h3 id="jira">Comentar no card do Jira</h3>
      <div className="resp">
        {entrega.comentario_previsto?.split("\n").map((linha) => (
          <p key={linha}>{linha}</p>
        ))}
      </div>
      <Situacao
        estado={entrega.jira}
        feito={
          entrega.comentario && (
            <>
              Comentário publicado em{" "}
              <a href={entrega.comentario.url} target="_blank" rel="noreferrer">
                {chave}
              </a>
              .
            </>
          )
        }
      />
      {semPagina && (
        <p className="hint">
          Publique no Confluence primeiro: o comentário leva o link da página.
        </p>
      )}
      <button
        type="button"
        className="b"
        disabled={ocupada || enviando || semPagina}
        onClick={() => void comentar()}
      >
        {enviando
          ? "Comentando…"
          : entrega.comentario
            ? `Atualizar o comentário em ${chave}`
            : `Comentar em ${chave}`}
      </button>
    </section>
  );
}

function Download({
  id,
  entrega,
  ocupada,
  recarregar,
  avisar,
}: {
  id: number;
  entrega: VistaDaEntrega;
  ocupada: boolean;
  recarregar: () => void;
  avisar: (t: string) => void;
}) {
  const baixar = async () => {
    const r = await entregas.baixar(id);
    if (r.tipo === "ok") {
      const url = URL.createObjectURL(r.blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = entrega.zip;
      a.click();
      URL.revokeObjectURL(url);
      avisar(
        `${entrega.zip} montado com ${plural(entrega.arquivos.length, "arquivo", "arquivos")}.`,
      );
    } else avisar(r.erro);
    recarregar();
  };
  return (
    <section aria-labelledby="download">
      <h3 id="download">Baixar os arquivos</h3>
      <ul className="arquivos">
        {entrega.arquivos.map((n) => (
          <li key={n}>
            <span>{n}</span>
          </li>
        ))}
      </ul>
      <Situacao estado={entrega.download} feito="Pacote baixado." />
      <button
        type="button"
        className="b"
        disabled={ocupada}
        onClick={() => void baixar()}
      >
        Baixar {entrega.zip}
      </button>
    </section>
  );
}
