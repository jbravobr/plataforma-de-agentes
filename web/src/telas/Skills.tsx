import { useEffect, useRef, useState } from "react";
import { AGENTES, SKILLS, cadastros, type Cadastro, type Skill } from "../api";
import { Cabecalho, CampoEmPilha, ComLeitura, Excluir, camposDe, mensagem, plural, useLeitura, type Problema } from "../pecas";

// null: diálogo fechado; "nova": skill em branco; um cadastro: a skill em edição.
type Editando = Cadastro<Skill> | "nova" | null;

export function TelaSkills({ avisar }: { avisar: (t: string) => void }) {
  const [skills, recarregar] = useLeitura(() => cadastros.listar(SKILLS));
  const [agentes] = useLeitura(() => cadastros.listar(AGENTES));
  const [busca, setBusca] = useState("");
  const [editando, setEditando] = useState<Editando>(null);
  const fixaEm = (n: number) => (agentes.tipo === "ok" ? agentes.corpo.filter((a) => a.conteudo.skills.includes(n)).length : 0);
  const q = busca.toLowerCase();
  return (
    <>
      <Cabecalho
        eyebrow="Construir"
        titulo="Skills"
        lead="Uma skill é um texto de instruções que o agente carrega. A descrição diz ao agente quando a skill serve."
        acoes={
          <button type="button" className="b red" onClick={() => setEditando("nova")}>
            Nova skill
          </button>
        }
      />
      <div className="busca">
        <input type="search" aria-label="Buscar skills" placeholder="Buscar skills" value={busca} onChange={(e) => setBusca(e.target.value)} />
      </div>
      <ComLeitura leitura={skills}>
        {(ss) => {
          const achadas = ss.filter((s) => `${s.conteudo.nome} ${s.conteudo.descricao}`.toLowerCase().includes(q));
          if (!ss.length) return <p className="vazio">Nenhuma skill ainda. Crie a primeira em Nova skill.</p>;
          if (!achadas.length) return <p className="vazio">Nenhuma skill encontrada.</p>;
          return (
            <div className="lista">
              {achadas.map((s) => {
                const n = fixaEm(s.numero);
                return (
                  <div className="item" key={s.numero}>
                    <span className="id">{s.codigo}</span>
                    <div>
                      <h3>{s.conteudo.nome}</h3>
                      <p>{s.conteudo.descricao}</p>
                      <p className="hint">{n ? `Fixa em ${plural(n, "agente", "agentes")}` : "Nenhum agente a fixa"}</p>
                    </div>
                    <button type="button" className="b lin sm" aria-label={`Editar ${s.conteudo.nome}`} onClick={() => setEditando(s)}>
                      Editar
                    </button>
                  </div>
                );
              })}
            </div>
          );
        }}
      </ComLeitura>
      {editando && (
        <DialogoSkill
          skill={editando === "nova" ? undefined : editando}
          fechar={() => setEditando(null)}
          pronto={async (texto) => {
            avisar(texto);
            setEditando(null);
            await recarregar();
          }}
        />
      )}
    </>
  );
}

type PropsDialogo = { skill: Cadastro<Skill> | undefined; fechar: () => void; pronto: (aviso: string) => Promise<void> };

function DialogoSkill({ skill, fechar, pronto }: PropsDialogo) {
  const dialogo = useRef<HTMLDialogElement>(null);
  const [s, setS] = useState<Skill>(skill?.conteudo ?? { nome: "", descricao: "", instrucoes: "" });
  const [problema, setProblema] = useState<Problema | null>(null);
  const [salvando, setSalvando] = useState(false);
  const erro = camposDe(problema);
  useEffect(() => {
    dialogo.current?.showModal();
  }, []);
  return (
    <dialog ref={dialogo} aria-labelledby="titulo-skill" onClose={fechar} onClick={(e) => e.target === dialogo.current && fechar()}>
      <form
        className="dlg"
        noValidate
        onSubmit={async (e) => {
          e.preventDefault();
          setSalvando(true);
          const r = skill ? await cadastros.editar(SKILLS, skill.numero, s) : await cadastros.criar(SKILLS, s);
          setSalvando(false);
          if (r.tipo !== "ok") return setProblema(r);
          await pronto(`Skill ${r.corpo.conteudo.nome} salva.`);
        }}
      >
        <h2 id="titulo-skill">{skill ? "Editar skill" : "Nova skill"}</h2>
        {problema && (
          <div className="erro" role="alert">
            {mensagem(problema)}
          </div>
        )}
        <CampoEmPilha campo="nome" rotulo="Nome" erro={erro.nome}>
          {(l) => <input id="nome" type="text" value={s.nome} onChange={(e) => setS({ ...s, nome: e.target.value })} {...l} />}
        </CampoEmPilha>
        <CampoEmPilha
          campo="descricao"
          rotulo="Descrição"
          dica="O agente lê esta descrição para decidir se a skill serve. Comece com “Use quando…”."
          erro={erro.descricao}
        >
          {(l) => <textarea id="descricao" rows={3} value={s.descricao} onChange={(e) => setS({ ...s, descricao: e.target.value })} {...l} />}
        </CampoEmPilha>
        <CampoEmPilha campo="instrucoes" rotulo="Instruções" erro={erro.instrucoes}>
          {(l) => <textarea id="instrucoes" rows={9} value={s.instrucoes} onChange={(e) => setS({ ...s, instrucoes: e.target.value })} {...l} />}
        </CampoEmPilha>
        <div className="acoes">
          <button type="submit" className="b red" disabled={salvando}>
            {skill ? "Salvar" : "Criar skill"}
          </button>
          <button type="button" className="b lin" onClick={fechar}>
            Cancelar
          </button>
        </div>
        {skill && (
          <Excluir
            pergunta={`Excluir a skill ${skill.conteudo.nome} e todo o histórico dela? Isto não se desfaz.`}
            excluir={async () => {
              const r = await cadastros.excluir(SKILLS, skill.numero);
              if (r.tipo !== "ok") return r;
              await pronto(`Skill ${skill.conteudo.nome} excluída.`);
              return null;
            }}
          />
        )}
      </form>
    </dialog>
  );
}
