import { useState } from "react";
import {
  AGENTES,
  ARTEFATOS,
  NIVEIS,
  SKILLS,
  cadastros,
  type Agente,
  type Artefato,
  type Cadastro,
  type Espacos,
  type ModeloVisto,
  type Nivel,
  type Skill,
} from "../api";
import { Cabecalho, Campo, ComLeitura, Excluir, camposDe, erroDe, mensagem, plural, useLeitura, type Leitura, type Problema } from "../pecas";
import { ConversarTestar } from "./Conversa";
import { rotuloDoModelo } from "./Modelo";

const NIVEIS_DO_CLAUDE: Record<Nivel, string> = { rapido: "haiku", padrao: "sonnet", forte: "opus" };

const resumo = (a: Agente) => {
  const { mandates, jira, confluence } = a.fontes;
  const le = [mandates && "Mandates", jira && "Jira", confluence && `Confluence (${confluence.join(", ")})`].filter(Boolean).join(", ");
  const produz = a.artefatos.map((t) => ARTEFATOS[t].toLowerCase()).join(", ");
  return [
    `Nível ${NIVEIS[a.nivel].toLowerCase()}`,
    `lê ${le || "nada"}`,
    `${plural(a.skills.length, "skill fixa", "skills fixas")}${a.escolher_skills ? " e escolhe sozinho" : ""}`,
    `produz ${produz || "só o veredito"}`,
  ].join(" · ");
};

export function TelaAgentes() {
  const [agentes] = useLeitura(() => cadastros.listar(AGENTES));
  return (
    <>
      <Cabecalho
        eyebrow="Construir"
        titulo="Agentes"
        lead="Cada agente tem instruções, fontes que pode ler, skills, artefatos que produz e um nível de modelo."
        acoes={
          <a className="b red" href="#agente">
            Novo agente
          </a>
        }
      />
      <ComLeitura leitura={agentes}>
        {(as) =>
          as.length ? (
            <div className="lista">
              {as.map((a) => (
                <div className="item" key={a.numero}>
                  <span className="id">{a.codigo}</span>
                  <div>
                    <h3>{a.conteudo.nome}</h3>
                    <p>{a.conteudo.descricao}</p>
                    <p className="hint">{resumo(a.conteudo)}</p>
                  </div>
                  <div className="acoes">
                    <ConversarTestar numero={a.numero} nome={a.conteudo.nome} />
                    <a className="b txt" href={`#agente/${a.numero}`} aria-label={`Editar ${a.conteudo.nome}`}>
                      Editar
                    </a>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="vazio">Nenhum agente ainda. Crie o primeiro em Novo agente.</p>
          )
        }
      </ComLeitura>
    </>
  );
}

// O formulário guarda os espaços marcados mesmo com o Confluence desligado; só o envio decide.
type Form = Omit<Agente, "fontes"> & { mandates: boolean; jira: boolean; confluence: boolean; espacos: string[] };

const NOVO: Form = {
  nome: "",
  descricao: "",
  instrucoes: "",
  mandates: true,
  jira: true,
  confluence: false,
  espacos: [],
  skills: [],
  escolher_skills: true,
  artefatos: [],
  nivel: "padrao",
};

const formDe = ({ fontes, ...a }: Agente): Form => ({
  ...a,
  mandates: fontes.mandates,
  jira: fontes.jira,
  confluence: fontes.confluence !== null,
  espacos: fontes.confluence ?? [],
});

const agenteDe = ({ mandates, jira, confluence, espacos, ...a }: Form): Agente => ({
  ...a,
  fontes: { mandates, jira, confluence: confluence ? espacos : null },
});

const alternar = <T,>(lista: T[], item: T, marcado: boolean) => (marcado ? [...lista, item] : lista.filter((x) => x !== item));

type PropsTela = { param: string; modelo: Leitura<ModeloVisto>; avisar: (t: string) => void };

export function TelaAgente({ param, modelo, avisar }: PropsTela) {
  const numero = /^\d+$/.test(param) ? Number(param) : null;
  const [agente] = useLeitura<Cadastro<Agente> | null>(async () => (numero === null ? { tipo: "ok", corpo: null } : cadastros.ler(AGENTES, numero)));
  const [skills] = useLeitura(() => cadastros.listar(SKILLS));
  const [espacos] = useLeitura(() => cadastros.espacos());
  const nome = agente.tipo === "ok" && agente.corpo ? agente.corpo.conteudo.nome : null;
  return (
    <>
      <Cabecalho
        eyebrow={
          <>
            <a href="#agentes">Agentes</a> · {numero === null ? "Novo" : "Editar"}
          </>
        }
        titulo={numero === null ? "Novo agente" : (nome ?? "Agente")}
        acoes={numero !== null && nome !== null && <ConversarTestar numero={numero} nome={nome} />}
      />
      <ComLeitura leitura={agente}>
        {(a) => (
          <ComLeitura leitura={skills}>
            {(ss) => <FormAgente atual={a} skills={ss} espacos={espacos} modelo={modelo} avisar={avisar} />}
          </ComLeitura>
        )}
      </ComLeitura>
    </>
  );
}

type PropsForm = {
  atual: Cadastro<Agente> | null;
  skills: Cadastro<Skill>[];
  espacos: Leitura<Espacos>;
  modelo: Leitura<ModeloVisto>;
  avisar: (t: string) => void;
};

function FormAgente({ atual, skills, espacos, modelo, avisar }: PropsForm) {
  const [f, setF] = useState<Form>(atual ? formDe(atual.conteudo) : NOVO);
  const [problema, setProblema] = useState<Problema | null>(null);
  const [salvando, setSalvando] = useState(false);
  const erro = camposDe(problema);
  const mudar = (p: Partial<Form>) => setF({ ...f, ...p });
  return (
    <form
      className="form"
      noValidate
      onSubmit={async (e) => {
        e.preventDefault();
        setSalvando(true);
        const corpo = agenteDe(f);
        const r = atual ? await cadastros.editar(AGENTES, atual.numero, corpo) : await cadastros.criar(AGENTES, corpo);
        setSalvando(false);
        if (r.tipo !== "ok") {
          setProblema(r);
          scrollTo(0, 0);
          return;
        }
        avisar(atual && r.corpo.versao === atual.versao ? "Nada mudou, então nenhuma versão nova foi criada." : `Agente ${r.corpo.conteudo.nome} salvo.`);
        location.hash = "#agentes";
      }}
    >
      {problema && (
        <div className="erro" role="alert" style={{ marginTop: 16 }}>
          {mensagem(problema)}
        </div>
      )}
      <Campo campo="nome" rotulo="Nome" erro={erro.nome}>
        {(l) => <input id="nome" type="text" aria-label="Nome" placeholder="Ex.: Curador de cards" value={f.nome} onChange={(e) => mudar({ nome: e.target.value })} {...l} />}
      </Campo>
      <Campo campo="descricao" rotulo="Descrição" dica="Aparece na lista e ajuda a escolher o agente para cada fase." erro={erro.descricao}>
        {(l) => <textarea id="descricao" rows={2} aria-label="Descrição" value={f.descricao} onChange={(e) => mudar({ descricao: e.target.value })} {...l} />}
      </Campo>
      <Campo campo="instrucoes" rotulo="Instruções" dica="O prompt de criação: papel, o que ler, o que produzir e como escrever." erro={erro.instrucoes}>
        {(l) => (
          <textarea id="instrucoes" className="grande" aria-label="Instruções" value={f.instrucoes} onChange={(e) => mudar({ instrucoes: e.target.value })} {...l} />
        )}
      </Campo>
      <Campo campo="fontes.confluence" rotulo="Fontes" dica="O que o agente pode ler durante uma execução ou conversa." erro={erroDe(erro, "fontes.confluence")}>
        {() => (
          <>
            <Chave rotulo="Mandates" dica="Todos os mandates vigentes desta instalação." ligada={f.mandates} mudar={(mandates) => mudar({ mandates })} />
            <Chave rotulo="Jira" dica="O card da execução e os cards vinculados." ligada={f.jira} mudar={(jira) => mudar({ jira })} />
            <Chave rotulo="Confluence" dica="Só os espaços marcados abaixo." ligada={f.confluence} mudar={(confluence) => mudar({ confluence })} />
            {f.confluence && <EspacosDoConfluence espacos={espacos} marcados={f.espacos} mudar={(espacos) => mudar({ espacos })} />}
          </>
        )}
      </Campo>
      <Campo
        campo="skills"
        rotulo="Skills"
        dica="As fixas entram sempre. Com a escolha automática, o agente lê a descrição das outras e usa as que servem."
        erro={erroDe(erro, "skills")}
      >
        {() => (
          <>
            <Chave
              rotulo="Escolher skills sozinho"
              dica={`Além das fixas, avalia as ${plural(skills.length, "skill", "skills")} pela descrição a cada pedido.`}
              ligada={f.escolher_skills}
              mudar={(escolher_skills) => mudar({ escolher_skills })}
            />
            <p className="hint" style={{ marginTop: 8 }}>
              Skills fixas
            </p>
            {skills.length ? (
              <div className="grade" role="group" aria-label="Skills fixas">
                {skills.map((s) => (
                  <label className="chk top" key={s.numero}>
                    <input type="checkbox" checked={f.skills.includes(s.numero)} onChange={(e) => mudar({ skills: alternar(f.skills, s.numero, e.target.checked) })} />
                    <span>
                      {s.conteudo.nome}
                      <small>{s.conteudo.descricao}</small>
                    </span>
                  </label>
                ))}
              </div>
            ) : (
              <p className="hint">
                Nenhuma skill cadastrada. Crie skills em <a href="#skills">Skills</a>.
              </p>
            )}
          </>
        )}
      </Campo>
      <Campo campo="artefatos" rotulo="Artefatos" dica="O que o agente produz. Sem artefato, ele só responde ou dá veredito de portão." erro={erroDe(erro, "artefatos")}>
        {() => (
          <div className="grade" role="group" aria-label="Artefatos">
            {(Object.entries(ARTEFATOS) as [Artefato, string][]).map(([k, rotulo]) => (
              <label className="chk" key={k}>
                <input type="checkbox" checked={f.artefatos.includes(k)} onChange={(e) => mudar({ artefatos: alternar(f.artefatos, k, e.target.checked) })} />
                <span>{rotulo}</span>
              </label>
            ))}
          </div>
        )}
      </Campo>
      <Campo campo="nivel" rotulo="Modelo" dica="O nível define o custo e a profundidade." erro={erro.nivel}>
        {() => (
          <>
            <div className="seg" role="radiogroup" aria-label="Nível do modelo">
              {(Object.entries(NIVEIS) as [Nivel, string][]).map(([k, rotulo]) => (
                <label key={k}>
                  <input type="radio" name="nivel" value={k} checked={f.nivel === k} onChange={() => mudar({ nivel: k })} />
                  {rotulo}
                </label>
              ))}
            </div>
            <p className="hint">{oQueONivelUsa(modelo, f.nivel)}</p>
          </>
        )}
      </Campo>
      <div className="acoes" style={{ paddingTop: 20 }}>
        <button type="submit" className="b red" disabled={salvando}>
          {atual ? "Salvar" : "Criar agente"}
        </button>
        <a className="b lin" href="#agentes">
          Cancelar
        </a>
        {atual && (
          <Excluir
            pergunta={`Excluir o agente ${atual.conteudo.nome} e todo o histórico dele? Isto não se desfaz.`}
            excluir={async () => {
              const r = await cadastros.excluir(AGENTES, atual.numero);
              if (r.tipo !== "ok") return r;
              avisar(`Agente ${atual.conteudo.nome} excluído.`);
              location.hash = "#agentes";
              return null;
            }}
          />
        )}
      </div>
    </form>
  );
}

function oQueONivelUsa(modelo: Leitura<ModeloVisto>, nivel: Nivel) {
  if (modelo.tipo !== "ok" || modelo.corpo === null) return "Configure o modelo em Configurações para ver qual modelo atende cada nível.";
  const m = modelo.corpo;
  const nome = m.modo === "headless" ? NIVEIS_DO_CLAUDE[nivel] : m.modelos[nivel];
  return `${NIVEIS[nivel]} usa “${nome}” em ${rotuloDoModelo(m)}.`;
}

function Chave({ rotulo, dica, ligada, mudar }: { rotulo: string; dica: string; ligada: boolean; mudar: (v: boolean) => void }) {
  return (
    <label className="chk top">
      <input type="checkbox" role="switch" className="sw" checked={ligada} onChange={(e) => mudar(e.target.checked)} />
      <span>
        <b>{rotulo}</b>
        <small>{dica}</small>
      </span>
    </label>
  );
}

// Os espaços que o Confluence lista, mais os já marcados que ele não listou (de um pacote importado,
// ou com o Atlassian fora do ar), para nenhum se perder ao salvar.
function EspacosDoConfluence({ espacos, marcados, mudar }: { espacos: Leitura<Espacos>; marcados: string[]; mudar: (e: string[]) => void }) {
  if (espacos.tipo === "carregando") return <p className="hint sub">Lendo os espaços do Confluence…</p>;
  const lidos = espacos.tipo === "ok" ? espacos.corpo.espacos : [];
  const nomes = new Map(lidos.map((e) => [e.chave, e.nome]));
  const chaves = [...new Set([...lidos.map((e) => e.chave), ...marcados])].sort();
  const aviso = espacos.tipo === "ok" ? espacos.corpo.erro : mensagem(espacos);
  return (
    <div className="sub">
      {aviso && (
        <p className="hint">
          {aviso} {espacos.tipo === "ok" && !lidos.length && <a href="#configuracoes-atlassian">Abrir Configurações, Atlassian</a>}
        </p>
      )}
      <div className="grade" role="group" aria-label="Espaços do Confluence">
        {chaves.map((k) => (
          <label className="chk" key={k}>
            <input type="checkbox" checked={marcados.includes(k)} onChange={(e) => mudar(alternar(marcados, k, e.target.checked))} />
            <span>{nomes.has(k) ? `${k} · ${nomes.get(k)}` : k}</span>
          </label>
        ))}
      </div>
    </div>
  );
}
