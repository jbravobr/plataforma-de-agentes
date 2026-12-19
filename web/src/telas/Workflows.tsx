import { useState } from "react";
import {
  AGENTES,
  ARTEFATOS,
  WORKFLOWS,
  cadastros,
  type Agente,
  type Artefato,
  type Cadastro,
  type FaseDoRascunho,
  type Rascunho,
  type Resposta,
  type Workflow,
} from "../api";
import { Cabecalho, ComLeitura, Excluir, MsgCampo, camposDe, erroDe, idDe, ligar, mensagem, useLeitura, type Problema } from "../pecas";
import { Disparar } from "./Disparo";

const MODELO = "Curadoria → Artefatos → Revisão";

const trilha = (w: Workflow) => w.fases.map((f, i) => `${i + 1} ${f.nome}${f.portao ? " (portão)" : ""}`).join(" → ");

export function TelaWorkflows({ avisar }: { avisar: (t: string) => void }) {
  const [workflows] = useLeitura(() => cadastros.listar(WORKFLOWS));
  return (
    <>
      <Cabecalho
        titulo="Workflows"
        lead="Um workflow é uma sequência de fases livres. Cada fase tem um agente e pode terminar num portão."
        acoes={
          <>
            <a className="b pri" href="#workflow/modelo">
              Novo a partir do modelo
            </a>
            <a className="b" href="#workflow">
              Novo em branco
            </a>
          </>
        }
      />
      <ComLeitura leitura={workflows}>
        {(ws) =>
          ws.length ? (
            <div className="lista">
              {ws.map((w) => (
                <div className="item" key={w.numero}>
                  <span className="id">{w.codigo}</span>
                  <div>
                    <h3>{w.conteudo.nome}</h3>
                    <p>{w.conteudo.descricao}</p>
                    <p className="hint">{trilha(w.conteudo)}</p>
                  </div>
                  <div className="acoes">
                    <Disparar avisar={avisar} workflow={w.numero} rotulo="Disparar" classe="b sm" nome={`Disparar ${w.conteudo.nome}`} />
                    <a className="b txt" href={`#workflow/${w.numero}`} aria-label={`Editar ${w.conteudo.nome}`}>
                      Editar
                    </a>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="alerta">
              <h3>Nenhum workflow ainda. Comece por {MODELO}</h3>
              <p>Cura o card, produz o ADR e o diagrama de fluxo e confere tudo contra os mandates. Curadoria e Revisão terminam em portão.</p>
              <div>
                <a className="b sm" href="#workflow/modelo">
                  Usar este modelo
                </a>
              </div>
            </div>
          )
        }
      </ComLeitura>
    </>
  );
}

// A fase no formulário: a chave segura o React ao reordenar; o critério fica guardado mesmo
// com o portão desligado, e só o envio decide.
type FaseDoForm = Omit<FaseDoRascunho, "portao"> & { chave: number; portao: boolean; criterio: string };
type Form = { nome: string; descricao: string; fases: FaseDoForm[] };

let proximaChave = 0;
const faseDoForm = (f: FaseDoRascunho): FaseDoForm => ({ ...f, chave: ++proximaChave, portao: f.portao !== null, criterio: f.portao?.criterio ?? "" });
const FASE_VAZIA: FaseDoRascunho = { nome: "", agente: null, instrucao: "", artefatos: [], portao: null };
const formDe = (r: Rascunho): Form => ({ nome: r.nome, descricao: r.descricao, fases: r.fases.map(faseDoForm) });
const rascunhoDe = (f: Form): Rascunho => ({
  nome: f.nome,
  descricao: f.descricao,
  fases: f.fases.map(({ chave: _, portao, criterio, ...fase }) => ({ ...fase, portao: portao ? { criterio } : null })),
});

const alternar = <T,>(lista: T[], item: T, marcado: boolean) => (marcado ? [...lista, item] : lista.filter((x) => x !== item));

// #workflow: em branco; #workflow/modelo: o modelo pronto; #workflow/3: editar o W3.
type Inicio = { atual: Cadastro<Workflow> | null; rascunho: Rascunho };

async function lerInicio(param: string): Promise<Resposta<Inicio>> {
  if (/^\d+$/.test(param)) {
    const r = await cadastros.ler(WORKFLOWS, Number(param));
    return r.tipo === "ok" ? { tipo: "ok", corpo: { atual: r.corpo, rascunho: r.corpo.conteudo } } : r;
  }
  if (param === "modelo") {
    const r = await cadastros.modeloDeWorkflow();
    return r.tipo === "ok" ? { tipo: "ok", corpo: { atual: null, rascunho: r.corpo } } : r;
  }
  return { tipo: "ok", corpo: { atual: null, rascunho: { nome: "", descricao: "", fases: [FASE_VAZIA] } } };
}

export function TelaWorkflow({ param, avisar }: { param: string; avisar: (t: string) => void }) {
  const [inicio] = useLeitura(() => lerInicio(param));
  const [agentes] = useLeitura(() => cadastros.listar(AGENTES));
  const atual = inicio.tipo === "ok" ? inicio.corpo.atual : null;
  return (
    <>
      <Cabecalho
        eyebrow={
          <>
            <a href="#workflows">Workflows</a> · {atual ? "Editar" : "Novo"}
          </>
        }
        titulo={atual ? atual.conteudo.nome : "Novo workflow"}
        lead="Adicione, remova e reordene fases. Um portão dá um veredito no fim da fase: atende, atende com ressalvas ou não atende. Não atende marca a execução, que segue até o fim."
      />
      <ComLeitura leitura={inicio}>
        {(i) => <ComLeitura leitura={agentes}>{(as) => <FormWorkflow inicio={i} agentes={as} avisar={avisar} />}</ComLeitura>}
      </ComLeitura>
    </>
  );
}

function FormWorkflow({ inicio, agentes, avisar }: { inicio: Inicio; agentes: Cadastro<Agente>[]; avisar: (t: string) => void }) {
  const { atual } = inicio;
  const [f, setF] = useState<Form>(formDe(inicio.rascunho));
  const [problema, setProblema] = useState<Problema | null>(null);
  const [salvando, setSalvando] = useState(false);
  const erro = camposDe(problema);
  const nomeDoAgente = (n: number | null) => agentes.find((a) => a.numero === n)?.conteudo.nome;
  const mudarFase = (i: number, p: Partial<FaseDoForm>) => setF({ ...f, fases: f.fases.map((x, j) => (j === i ? { ...x, ...p } : x)) });
  const mover = (i: number, j: number) => {
    const fases = [...f.fases];
    [fases[i], fases[j]] = [fases[j], fases[i]];
    setF({ ...f, fases });
  };
  return (
    <>
      <div className="trilho fases-do-form" role="group" aria-label="Prévia do workflow">
        {f.fases.length ? (
          f.fases.map((x, i) => (
            <div className={`fase${x.portao ? " tem-portao" : ""}`} key={x.chave}>
              <span className="num">{i + 1}</span>
              <b>{x.nome || "Fase sem nome"}</b>
              <span className="hint">{nomeDoAgente(x.agente) ?? "sem agente"}</span>
              {x.portao && (
                <>
                  <span className="losango" aria-hidden="true" />
                  <span className="hint">Termina em portão</span>
                </>
              )}
            </div>
          ))
        ) : (
          <div>
            <b>Nenhuma fase</b>
          </div>
        )}
      </div>
      <form
        className="form"
        noValidate
        onSubmit={async (e) => {
          e.preventDefault();
          setSalvando(true);
          // A fase sem agente vai assim mesmo: o servidor devolve a frase do campo.
          const corpo = rascunhoDe(f) as Workflow;
          const r = atual ? await cadastros.editar(WORKFLOWS, atual.numero, corpo) : await cadastros.criar(WORKFLOWS, corpo);
          setSalvando(false);
          if (r.tipo !== "ok") {
            setProblema(r);
            scrollTo(0, 0);
            return;
          }
          avisar(atual && r.corpo.versao === atual.versao ? "Nada mudou, então nenhuma versão nova foi criada." : `Workflow ${r.corpo.conteudo.nome} salvo.`);
          location.hash = "#workflows";
        }}
      >
        {problema && (
          <div className="erro" role="alert" style={{ marginTop: 16 }}>
            {mensagem(problema)}
          </div>
        )}
        <div className="campo">
          <div className="rot">
            <label htmlFor="nome">Nome</label>
          </div>
          <div className="ctl">
            <input id="nome" type="text" value={f.nome} onChange={(e) => setF({ ...f, nome: e.target.value })} {...ligar("nome", erro.nome, false)} />
            <MsgCampo campo="nome" erro={erro.nome} />
          </div>
        </div>
        <div className="campo">
          <div className="rot">
            <label htmlFor="descricao">Descrição</label>
          </div>
          <div className="ctl">
            <textarea id="descricao" rows={2} value={f.descricao} onChange={(e) => setF({ ...f, descricao: e.target.value })} {...ligar("descricao", erro.descricao, false)} />
            <MsgCampo campo="descricao" erro={erro.descricao} />
          </div>
        </div>
        <h2>Fases</h2>
        {erro.fases && (
          <p className="msg-campo" id="fases-erro">
            {erro.fases}
          </p>
        )}
        {f.fases.map((x, i) => (
          <FaseNoForm
            key={x.chave}
            i={i}
            de={f.fases.length}
            fase={x}
            agentes={agentes}
            erro={erro}
            mudar={(p) => mudarFase(i, p)}
            mover={(d) => mover(i, i + d)}
            remover={() => setF({ ...f, fases: f.fases.filter((_, j) => j !== i) })}
          />
        ))}
        <div className="acoes" style={{ padding: "18px 0" }}>
          <button type="button" className="b" onClick={() => setF({ ...f, fases: [...f.fases, faseDoForm(FASE_VAZIA)] })}>
            Adicionar fase
          </button>
          <button
            type="button"
            className="b txt"
            onClick={async () => {
              const r = await cadastros.modeloDeWorkflow();
              if (r.tipo !== "ok") return setProblema(r);
              setF({ ...f, fases: r.corpo.fases.map(faseDoForm) });
            }}
          >
            Recomeçar do modelo
          </button>
        </div>
        <div className="acoes presas">
          <button type="submit" className="b pri" disabled={salvando}>
            {atual ? "Salvar" : "Criar workflow"}
          </button>
          <a className="b" href="#workflows">
            Cancelar
          </a>
          {atual && <Disparar avisar={avisar} workflow={atual.numero} rotulo="Disparar este workflow" classe="b txt" />}
          {atual && (
            <Excluir
              pergunta={`Excluir o workflow ${atual.conteudo.nome} e todo o histórico dele? As execuções feitas com ele continuam.`}
              excluir={async () => {
                const r = await cadastros.excluir(WORKFLOWS, atual.numero);
                if (r.tipo !== "ok") return r;
                avisar(`Workflow ${atual.conteudo.nome} excluído.`);
                location.hash = "#workflows";
                return null;
              }}
            />
          )}
        </div>
      </form>
    </>
  );
}

type PropsFase = {
  i: number;
  de: number;
  fase: FaseDoForm;
  agentes: Cadastro<Agente>[];
  erro: Record<string, string>;
  mudar: (p: Partial<FaseDoForm>) => void;
  mover: (d: -1 | 1) => void;
  remover: () => void;
};

function FaseNoForm({ i, de, fase, agentes, erro, mudar, mover, remover }: PropsFase) {
  const n = i + 1;
  const campo = (nome: string) => `fases.${i}.${nome}`;
  const erroDoCampo = (nome: string) => erroDe(erro, campo(nome));
  const escolhido = agentes.find((a) => a.numero === fase.agente);
  const naoProduz = escolhido ? fase.artefatos.filter((t) => !escolhido.conteudo.artefatos.includes(t)) : [];
  return (
    <div className="fasee" role="group" aria-label={`Fase ${n}`}>
      <span className="num">{n}</span>
      <div className="ctl">
        <label className="f">
          Nome da fase
          <input type="text" value={fase.nome} onChange={(e) => mudar({ nome: e.target.value })} {...ligar(campo("nome"), erroDoCampo("nome"), false)} />
          <MsgCampo campo={campo("nome")} erro={erroDoCampo("nome")} />
        </label>
        <label className="f">
          Agente
          <select
            value={fase.agente ?? ""}
            onChange={(e) => mudar({ agente: e.target.value ? Number(e.target.value) : null })}
            {...ligar(campo("agente"), erroDoCampo("agente"), false)}
          >
            <option value="">Escolha o agente…</option>
            {agentes.map((a) => (
              <option key={a.numero} value={a.numero}>
                {a.conteudo.nome}
              </option>
            ))}
          </select>
          <MsgCampo campo={campo("agente")} erro={erroDoCampo("agente")} />
        </label>
        {agentes.length === 0 && (
          <p className="hint">
            Nenhum agente cadastrado. Crie em <a href="#agente">Novo agente</a>.
          </p>
        )}
        <label className="f">
          Instrução
          <textarea rows={3} value={fase.instrucao} onChange={(e) => mudar({ instrucao: e.target.value })} {...ligar(campo("instrucao"), erroDoCampo("instrucao"), false)} />
          <MsgCampo campo={campo("instrucao")} erro={erroDoCampo("instrucao")} />
        </label>
        <div>
          <p className="hint" style={{ marginBottom: 6 }}>
            Artefatos esperados
          </p>
          <div className="grade" role="group" aria-label={`Artefatos esperados da fase ${n}`}>
            {(Object.entries(ARTEFATOS) as [Artefato, string][]).map(([k, rotulo]) => (
              <label className="chk" key={k}>
                <input type="checkbox" checked={fase.artefatos.includes(k)} onChange={(e) => mudar({ artefatos: alternar(fase.artefatos, k, e.target.checked) })} />
                <span>{rotulo}</span>
              </label>
            ))}
          </div>
          {naoProduz.length > 0 && (
            <p className="hint">
              Nesta fase, o {escolhido?.conteudo.nome} entrega também {naoProduz.map((t) => ARTEFATOS[t]).join(", ")}, mesmo sem ter no cadastro.
            </p>
          )}
          <MsgCampo campo={campo("artefatos")} erro={erroDoCampo("artefatos")} />
        </div>
        <label className="chk top">
          <input type="checkbox" role="switch" className="sw" checked={fase.portao} onChange={(e) => mudar({ portao: e.target.checked })} />
          <span>
            <b>Portão</b>
            <small>No fim da fase, um veredito sobre o critério abaixo. Não atende marca a execução, que segue.</small>
          </span>
        </label>
        {fase.portao && (
          <label className="f" htmlFor={idDe(campo("portao.criterio"))}>
            Critério do portão
            <input
              id={idDe(campo("portao.criterio"))}
              type="text"
              placeholder="Ex.: o card tem critérios de aceite testáveis."
              value={fase.criterio}
              onChange={(e) => mudar({ criterio: e.target.value })}
              {...ligar(campo("portao.criterio"), erroDoCampo("portao.criterio"), false)}
            />
            <MsgCampo campo={campo("portao.criterio")} erro={erroDoCampo("portao.criterio")} />
          </label>
        )}
      </div>
      <div className="ord">
        <button type="button" className="b" disabled={i === 0} aria-label={`Subir a fase ${n}`} onClick={() => mover(-1)}>
          ↑
        </button>
        <button type="button" className="b" disabled={i === de - 1} aria-label={`Descer a fase ${n}`} onClick={() => mover(1)}>
          ↓
        </button>
        <button type="button" className="b txt" aria-label={`Remover a fase ${n}`} onClick={remover}>
          Remover
        </button>
      </div>
    </div>
  );
}
