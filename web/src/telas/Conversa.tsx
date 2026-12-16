import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import {
  AGENTES,
  ARTEFATOS,
  NIVEIS,
  cadastros,
  conversas,
  type Agente,
  type Cadastro,
  type Conversa,
  type FonteLida,
  type Mensagem,
  type Rastro,
  type ResumoDaConversa,
  type Uso,
} from "../api";
import { TextoMarkdown } from "../Markdown";
import { ArtefatoEntregueNaTela } from "./Artefato";
import { Cabecalho, ComLeitura, data, mensagem, plural, useLeitura, type Leitura, type Problema } from "../pecas";

// Enquanto o agente pensa, a tela lê a conversa de novo a cada INTERVALO.
const INTERVALO = 800;

const FONTES: Record<FonteLida["tipo"], string> = { mandate: "Mandate", jira: "Jira", confluence: "Confluence" };

const pensando = (c: Conversa) => c.mensagens[c.mensagens.length - 1].tipo === "pensando";

// A conversa lida do servidor, de novo a cada INTERVALO enquanto o agente pensa. "trocar" põe a
// conversa que o envio devolveu e volta a consultar. Uma falha de rede no meio mantém a última
// leitura e tenta de novo.
function useConversa(id: number) {
  const [leitura, setLeitura] = useState<Leitura<Conversa>>({ tipo: "carregando" });
  const [rodada, setRodada] = useState(0);
  useEffect(() => {
    let viva = true;
    let espera: number | undefined;
    const ler = async () => {
      const r = await conversas.ler(id);
      if (!viva) return;
      setLeitura((antes) => (r.tipo === "ok" || antes.tipo !== "ok" ? r : antes));
      if ((r.tipo === "ok" && pensando(r.corpo)) || r.tipo === "sem-resposta") espera = window.setTimeout(ler, INTERVALO);
    };
    void ler();
    return () => {
      viva = false;
      clearTimeout(espera);
    };
  }, [id, rodada]);
  const trocar = (c: Conversa) => {
    setLeitura({ tipo: "ok", corpo: c });
    setRodada((n) => n + 1);
  };
  return [leitura, trocar] as const;
}

const resumoDoAgente = (a: Agente) => {
  const produz = a.artefatos.map((t) => ARTEFATOS[t].toLowerCase()).join(", ");
  return [
    `Nível ${NIVEIS[a.nivel].toLowerCase()}`,
    `${plural(a.skills.length, "skill fixa", "skills fixas")}${a.escolher_skills ? " e escolhe sozinho" : ""}`,
    produz ? `produz ${produz}` : "só responde",
  ].join(" · ");
};

// O agente entrega os artefatos na conversa; aceitar e publicar no Confluence chega na U6.
const ARTEFATOS_DEPOIS = "Peça um artefato e o agente o entrega nesta conversa, para ver e baixar. Aceitar e publicar no Confluence chega na U6.";

export function TelaConversa({ param, avisar }: { param: string; avisar: (t: string) => void }) {
  const aberta = /^\d+$/.exec(param);
  if (aberta) return <ConversaAberta key={param} id={Number(param)} avisar={avisar} />;
  const nova = /^nova\/(\d+)$/.exec(param);
  return <NovaConversa key={param} pedido={nova ? Number(nova[1]) : null} />;
}

function NovaConversa({ pedido }: { pedido: number | null }) {
  const [agentes] = useLeitura(() => cadastros.listar(AGENTES));
  const [anteriores] = useLeitura(() => conversas.listar());
  return (
    <>
      <Cabecalho
        eyebrow="Trabalhar"
        titulo="Conversa"
        lead="Converse com um agente fora de um workflow. Ele lê as fontes que o cadastro permite, como um card do Jira citado pela chave, e usa as skills dele."
      />
      <ComLeitura leitura={agentes}>
        {(as) =>
          as.length ? (
            <Comecar agentes={as} pedido={pedido} />
          ) : (
            <p className="vazio">
              Nenhum agente ainda. Crie o primeiro em <a href="#agente">Novo agente</a>.
            </p>
          )
        }
      </ComLeitura>
      <h2>Conversas anteriores</h2>
      <ComLeitura leitura={anteriores}>{(cs) => <ListaDeConversas conversas={cs} />}</ComLeitura>
    </>
  );
}

function Comecar({ agentes, pedido }: { agentes: Cadastro<Agente>[]; pedido: number | null }) {
  const [numero, setNumero] = useState(agentes.find((a) => a.numero === pedido)?.numero ?? agentes[0].numero);
  const [problema, setProblema] = useState<Problema | null>(null);
  const agente = agentes.find((a) => a.numero === numero) ?? agentes[0];
  return (
    <>
      <div className="form">
        <div className="campo">
          <div className="rot">
            <label htmlFor="agente">Agente</label>
            <span className="hint">{agente.conteudo.descricao}</span>
          </div>
          <div className="ctl">
            <select id="agente" value={agente.numero} onChange={(e) => setNumero(Number(e.target.value))}>
              {agentes.map((a) => (
                <option key={a.numero} value={a.numero}>
                  {a.conteudo.nome}
                </option>
              ))}
            </select>
            <p className="hint">
              {resumoDoAgente(agente.conteudo)} · versão {agente.versao}
            </p>
            {agente.conteudo.artefatos.length > 0 && <p className="hint">{ARTEFATOS_DEPOIS}</p>}
          </div>
        </div>
      </div>
      <div className="chat">
        <p className="vazio" style={{ borderTop: 0 }}>
          Nenhuma mensagem ainda. Escreva abaixo.
        </p>
      </div>
      <Envio
        para={agente.conteudo.nome}
        problema={problema}
        enviar={async (texto) => {
          const r = await conversas.comecar(agente.numero, texto);
          if (r.tipo !== "ok") {
            setProblema(r);
            return false;
          }
          location.hash = `#conversa/${r.corpo.id}`;
          return true;
        }}
      />
    </>
  );
}

function ListaDeConversas({ conversas: cs }: { conversas: ResumoDaConversa[] }) {
  if (!cs.length) return <p className="vazio">Nenhuma conversa ainda.</p>;
  return (
    <div className="lista" aria-label="Conversas anteriores">
      {cs.map((c) => (
        <a className="item" key={c.id} href={`#conversa/${c.id}`}>
          <span className="id">#{c.id}</span>
          <div>
            <h3>{c.titulo}</h3>
            <p className="hint">
              {c.agente.nome} · versão {c.agente.versao} · {plural(c.mensagens, "mensagem", "mensagens")} · {data(c.atualizada_em)}
            </p>
          </div>
          {c.respondendo && <span className="tag dot">Respondendo</span>}
        </a>
      ))}
    </div>
  );
}

function ConversaAberta({ id, avisar }: { id: number; avisar: (t: string) => void }) {
  const [leitura, trocar] = useConversa(id);
  const [problema, setProblema] = useState<Problema | null>(null);
  return (
    <ComLeitura leitura={leitura}>
      {(c) => {
        const { agente } = c;
        const excluido = agente.versao_atual === null;
        const ocupada = pensando(c);
        return (
          <>
            <Cabecalho
              eyebrow={
                <>
                  <a href="#conversa">Conversa</a> · {agente.nome}
                </>
              }
              titulo={c.titulo}
              acoes={
                !excluido && (
                  <a className="b lin sm" href={`#conversa/nova/${agente.numero}`}>
                    Nova conversa com {agente.nome}
                  </a>
                )
              }
            />
            <div className="form">
              <div className="campo">
                <div className="rot">Agente</div>
                <div className="ctl">
                  <p style={{ margin: 0 }}>
                    <b>{agente.nome}</b> · versão {agente.versao}
                  </p>
                  <p className="hint">{avisoDaVersao(agente.versao, agente.versao_atual)}</p>
                </div>
              </div>
            </div>
            <Chat conversa={c} />
            {!excluido && (
              <Envio
                para={agente.nome}
                ocupada={ocupada}
                problema={problema}
                enviar={async (texto) => {
                  const r = await conversas.enviar(c.id, texto);
                  if (r.tipo !== "ok") {
                    setProblema(r);
                    return false;
                  }
                  setProblema(null);
                  trocar(r.corpo);
                  avisar("Mensagem enviada.");
                  return true;
                }}
              />
            )}
          </>
        );
      }}
    </ComLeitura>
  );
}

const avisoDaVersao = (versao: number, atual: number | null) =>
  atual === null
    ? "O agente foi excluído. A conversa fica só para leitura."
    : atual === versao
      ? "A conversa usa esta versão do agente até o fim."
      : `O agente já está na versão ${atual}. Esta conversa segue na versão ${versao}; comece uma nova para usar a atual.`;

type PropsEnvio = { para: string; ocupada?: boolean; problema: Problema | null; enviar: (texto: string) => Promise<boolean> };

function Envio({ para, ocupada = false, problema, enviar }: PropsEnvio) {
  const [texto, setTexto] = useState("");
  const [enviando, setEnviando] = useState(false);
  const campo = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    campo.current?.focus({ preventScroll: true });
  }, []);
  const submeter = async (e: FormEvent) => {
    e.preventDefault();
    if (enviando || ocupada) return;
    setEnviando(true);
    const foi = await enviar(texto);
    setEnviando(false);
    if (foi) setTexto("");
  };
  const atalho = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      e.currentTarget.form?.requestSubmit();
    }
  };
  return (
    <form className="envio" noValidate onSubmit={submeter}>
      {problema && (
        <div className="erro" role="alert">
          {problema.tipo === "invalido" ? (problema.erro.campos.texto ?? mensagem(problema)) : mensagem(problema)}
        </div>
      )}
      <label className="f" htmlFor="mensagem">
        Mensagem para {para}
      </label>
      <textarea ref={campo} id="mensagem" rows={3} value={texto} onChange={(e) => setTexto(e.target.value)} onKeyDown={atalho} placeholder="Ex.: o PSR-482 está pronto para a sprint?" />
      <div className="acoes">
        <button type="submit" className="b red" disabled={enviando || ocupada}>
          Enviar
        </button>
        <span className="hint">{ocupada ? "Espere a resposta para enviar outra mensagem." : "Ctrl+Enter também envia."}</span>
      </div>
    </form>
  );
}

function Chat({ conversa }: { conversa: Conversa }) {
  const fim = useRef<HTMLDivElement>(null);
  const total = conversa.mensagens.length;
  useEffect(() => {
    fim.current?.scrollIntoView({ block: "nearest" });
  }, [total]);
  return (
    <div className="chat">
      {conversa.mensagens.map((m, i) => (
        <MensagemDoChat key={i} m={m} agente={conversa.agente.nome} />
      ))}
      <div ref={fim} />
    </div>
  );
}

export function MensagemDoChat({ m, agente }: { m: Mensagem; agente: string }) {
  if (m.tipo === "arquiteto")
    return (
      <article className="msg eu">
        <p className="quem">Você</p>
        <div className="corpo">
          <Paragrafos texto={m.texto} />
        </div>
      </article>
    );
  return (
    <article className="msg" data-estado={m.tipo}>
      <p className="quem">{agente}</p>
      <div className="corpo">
        {m.tipo === "pensando" && (
          <>
            <p role="status">
              <span className="tag dot">{m.andamento.length ? m.andamento[m.andamento.length - 1] : "Pensando"}</span>
            </p>
            <Andamento passos={m.andamento} />
          </>
        )}
        <RastroDaResposta rastro={m.rastro} />
        {m.tipo === "resposta" && <TextoMarkdown texto={m.texto} />}
        {m.tipo !== "pensando" && m.rastro.artefatos.map((e) => <ArtefatoEntregueNaTela key={`${e.id}-${e.versao}`} entregue={e} onde={`versão ${e.versao}, gerada nesta conversa`} />)}
        {m.tipo === "falha" && (
          <div className="erro" role="alert">
            <p style={{ margin: 0 }}>
              <b>{m.titulo}</b>
            </p>
            {m.linhas.map((l, i) => (
              <p className="linha" key={i}>
                {l}
              </p>
            ))}
          </div>
        )}
        {m.tipo !== "pensando" && <UsoDaResposta uso={m.uso} />}
      </div>
    </article>
  );
}

function Paragrafos({ texto }: { texto: string }) {
  return (
    <>
      {texto
        .split("\n")
        .filter((p) => p.trim())
        .map((p, i) => (
          <p key={i}>{p}</p>
        ))}
    </>
  );
}

function Andamento({ passos }: { passos: string[] }) {
  if (!passos.length) return null;
  return (
    <ol className="passos" aria-label="Andamento">
      {passos.map((p, i) => (
        <li key={i}>{p}</li>
      ))}
    </ol>
  );
}

// O rastro sob a resposta: as skills (fixa ou escolhida, com o motivo), as fontes lidas e o que o
// agente pediu e não leu.
function RastroDaResposta({ rastro }: { rastro: Rastro }) {
  const escolhidas = rastro.skills.filter((s) => s.como === "escolhida");
  return (
    <>
      {rastro.skills.length > 0 && (
        <div className="meta" role="group" aria-label="Skills">
          <b>Skills</b>
          {rastro.skills.map((s) => (
            <span key={s.codigo} className={s.como === "fixa" ? "tag" : "tag ro"}>
              {s.nome} · {s.como}
            </span>
          ))}
        </div>
      )}
      {escolhidas.map((s) => (
        <p key={s.codigo} className="hint motivo">
          Escolheu {s.nome}: {s.motivo}
        </p>
      ))}
      {rastro.fontes.length > 0 && (
        <div className="meta" role="group" aria-label="Fontes lidas">
          <b>Fontes lidas</b>
          {rastro.fontes.map((f) => (
            <span key={`${f.tipo}:${f.id}`} className="tag g">
              {FONTES[f.tipo]} · {f.id} · {f.titulo}
            </span>
          ))}
        </div>
      )}
      {rastro.recusas.length > 0 && (
        <div className="recusas" role="group" aria-label="Não leu">
          <b>Não leu</b>
          <ul>
            {rastro.recusas.map((r, i) => (
              <li key={i}>{r.texto}</li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}

const reais = new Intl.NumberFormat("pt-BR", { minimumFractionDigits: 4, maximumFractionDigits: 4 });
const inteiros = new Intl.NumberFormat("pt-BR");

function UsoDaResposta({ uso }: { uso: Uso | null }) {
  // Sem uso, a falha já diz nas linhas dela se houve chamada e se o custo se perdeu.
  if (uso === null) return null;
  const custo = uso.custo_usd === null ? "" : `, US$ ${reais.format(uso.custo_usd)}`;
  return (
    <p className="hint">
      Uso: {inteiros.format(uso.tokens_entrada)} tokens de entrada e {inteiros.format(uso.tokens_saida)} de saída{custo}.
    </p>
  );
}

// Testar: uma pergunta curta e fixa ao agente, com o resultado e o rastro no próprio diálogo. A
// pergunta vira uma conversa, que dá para abrir depois.
export function ConversarTestar({ numero, nome }: { numero: number; nome: string }) {
  const [testando, setTestando] = useState(false);
  return (
    <>
      <a className="b sm" href={`#conversa/nova/${numero}`} aria-label={`Conversar com ${nome}`}>
        Conversar
      </a>
      <button type="button" className="b lin sm" aria-label={`Testar ${nome}`} onClick={() => setTestando(true)}>
        Testar
      </button>
      {testando && <DialogoTeste numero={numero} nome={nome} fechar={() => setTestando(false)} />}
    </>
  );
}

function DialogoTeste({ numero, nome, fechar }: { numero: number; nome: string; fechar: () => void }) {
  const dialogo = useRef<HTMLDialogElement>(null);
  const [inicio, setInicio] = useState<Leitura<Conversa>>({ tipo: "carregando" });
  useEffect(() => {
    dialogo.current?.showModal();
    let viva = true;
    void conversas.testar(numero).then((r) => viva && setInicio(r));
    return () => {
      viva = false;
    };
  }, [numero]);
  return (
    <dialog ref={dialogo} aria-labelledby="titulo-teste" onClose={fechar} onClick={(e) => e.target === dialogo.current && fechar()}>
      <div className="dlg">
        <h2 id="titulo-teste">Testar {nome}</h2>
        <p className="hint">O teste faz uma pergunta curta e fixa ao agente, com o mesmo modelo, fontes e skills. Nada é publicado.</p>
        {inicio.tipo === "carregando" ? (
          <p>
            <span className="tag dot">Enviando a pergunta</span>
          </p>
        ) : inicio.tipo === "ok" ? (
          <ResultadoDoTeste id={inicio.corpo.id} />
        ) : (
          <div className="erro" role="alert">
            {mensagem(inicio)}
          </div>
        )}
        <div className="acoes">
          {inicio.tipo === "ok" && (
            <a className="b lin" href={`#conversa/${inicio.corpo.id}`}>
              Abrir como conversa
            </a>
          )}
          <button type="button" className="b lin" onClick={fechar}>
            Fechar
          </button>
        </div>
      </div>
    </dialog>
  );
}

function ResultadoDoTeste({ id }: { id: number }) {
  const [leitura] = useConversa(id);
  return (
    <ComLeitura leitura={leitura}>
      {(c) => (
        <div className="chat teste">
          {c.mensagens.map((m, i) => (
            <MensagemDoChat key={i} m={m} agente={c.agente.nome} />
          ))}
        </div>
      )}
    </ComLeitura>
  );
}
