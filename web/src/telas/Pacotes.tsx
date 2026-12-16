import { useState } from "react";
import {
  AGENTES,
  SKILLS,
  WORKFLOWS,
  cadastros,
  pacotes,
  type Baixado,
  type Cadastro,
  type Escolha,
  type ItemDaPrevia,
  type ItemImportado,
} from "../api";
import { Cabecalho, ComLeitura, mensagem, plural, useLeitura, type Problema } from "../pecas";

const TIPO = { agente: "Agente", skill: "Skill", workflow: "Workflow" } as const;
const ESCOLHAS: [Escolha, string][] = [
  ["pular", "Pular"],
  ["substituir", "Substituir"],
  ["manter_os_dois", "Manter os dois"],
];

export function TelaPacotes({ avisar }: { avisar: (t: string) => void }) {
  const [agentes, recarregarAgentes] = useLeitura(() => cadastros.listar(AGENTES));
  const [skills, recarregarSkills] = useLeitura(() => cadastros.listar(SKILLS));
  const [workflows, recarregarWorkflows] = useLeitura(() => cadastros.listar(WORKFLOWS));
  return (
    <>
      <Cabecalho
        eyebrow="Configurações"
        titulo="Pacotes"
        lead="Leve agentes, skills e workflows para outra instalação, ou traga os de um colega. Mandates, configurações e tokens ficam fora do pacote."
      />
      <h2>Exportar</h2>
      <ComLeitura leitura={agentes}>
        {(as) => (
          <ComLeitura leitura={skills}>
            {(ss) => <ComLeitura leitura={workflows}>{(ws) => <Exportar agentes={as} skills={ss} workflows={ws} />}</ComLeitura>}
          </ComLeitura>
        )}
      </ComLeitura>
      <h2>Importar</h2>
      <Importar
        avisar={avisar}
        importado={() => {
          void recarregarAgentes();
          void recarregarSkills();
          void recarregarWorkflows();
        }}
      />
    </>
  );
}

function baixar({ arquivo, texto }: Baixado) {
  const url = URL.createObjectURL(new Blob([texto], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = arquivo;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

type Itens = Cadastro<{ nome: string }>[];

function Exportar({ agentes, skills, workflows }: { agentes: Itens; skills: Itens; workflows: Itens }) {
  // Tudo começa marcado, como no protótipo; o conjunto guarda o que o arquiteto desmarcou.
  const [fora, setFora] = useState<Set<string>>(new Set());
  const [baixado, setBaixado] = useState<Baixado | null>(null);
  const [problema, setProblema] = useState<Problema | null>(null);
  const marcar = (chave: string, marcado: boolean) => {
    const novo = new Set(fora);
    if (marcado) novo.delete(chave);
    else novo.add(chave);
    setFora(novo);
  };
  const grupo = (titulo: string, prefixo: string, itens: Itens) => (
    <fieldset>
      <legend>{titulo}</legend>
      {itens.length ? (
        itens.map((i) => (
          <label className="chk" key={i.numero}>
            <input type="checkbox" checked={!fora.has(`${prefixo}${i.numero}`)} onChange={(e) => marcar(`${prefixo}${i.numero}`, e.target.checked)} />
            <span>{i.conteudo.nome}</span>
          </label>
        ))
      ) : (
        <p className="hint">Nenhum cadastrado.</p>
      )}
    </fieldset>
  );
  const escolhidos = (prefixo: string, itens: Cadastro<unknown>[]) => itens.map((i) => i.numero).filter((n) => !fora.has(`${prefixo}${n}`));
  const marcados = (prefixo: string, itens: Itens) => new Set(itens.filter((i) => !fora.has(`${prefixo}${i.numero}`)).map((i) => i.conteudo.nome));
  const [agentesMarcados, skillsMarcadas] = [marcados("a", agentes), marcados("s", skills)];
  const junto = baixado ? [...baixado.agentes.filter((n) => !agentesMarcados.has(n)), ...baixado.skills.filter((n) => !skillsMarcadas.has(n))] : [];
  return (
    <form
      style={{ display: "grid", gap: 16 }}
      onSubmit={async (e) => {
        e.preventDefault();
        const r = await pacotes.exportar(escolhidos("a", agentes), escolhidos("s", skills), escolhidos("w", workflows));
        if (r.tipo !== "ok") {
          setBaixado(null);
          return setProblema(r);
        }
        setProblema(null);
        setBaixado(r.corpo);
        baixar(r.corpo);
      }}
    >
      <div className="tres">
        {grupo("Agentes", "a", agentes)}
        {grupo("Skills", "s", skills)}
        {grupo("Workflows", "w", workflows)}
      </div>
      {problema && (
        <div className="erro" role="alert">
          {problema.tipo === "invalido" ? Object.values(problema.erro.campos)[0] ?? mensagem(problema) : mensagem(problema)}
        </div>
      )}
      <div className="acoes">
        <button type="submit" className="b red">
          Exportar pacote
        </button>
      </div>
      {baixado && (
        <div className="ok" role="status" style={{ maxWidth: "80ch" }}>
          <p>
            <b>{baixado.arquivo}</b> · baixado
          </p>
          <p>
            {plural(baixado.agentes.length, "agente", "agentes")}, {plural(baixado.skills.length, "skill", "skills")} e{" "}
            {plural(baixado.workflows.length, "workflow", "workflows")}.
          </p>
          {junto.length > 0 && <p className="hint">Entraram junto porque são usados: {junto.join(", ")}.</p>}
          <ul>
            {[...baixado.agentes, ...baixado.skills, ...baixado.workflows].map((n, i) => (
              <li key={i}>{n}</li>
            ))}
          </ul>
        </div>
      )}
    </form>
  );
}

// O arquivo escolhido, o texto dele e a prévia que a API devolveu.
type Escolhido = { nome: string; texto: string; itens: ItemDaPrevia[] };

function Importar({ avisar, importado }: { avisar: (t: string) => void; importado: () => void }) {
  const [escolhido, setEscolhido] = useState<Escolhido | null>(null);
  const [escolhas, setEscolhas] = useState<Record<string, Escolha>>({});
  const [problema, setProblema] = useState<Problema | null>(null);
  const [resultado, setResultado] = useState<ItemImportado[] | null>(null);
  const [entrada, setEntrada] = useState(0);
  const chave = (i: { tipo: string; nome: string }) => `${i.tipo}:${i.nome}`;
  const limpar = () => {
    setEscolhido(null);
    setEscolhas({});
    setEntrada(entrada + 1);
  };
  return (
    <div style={{ display: "grid", gap: 20 }}>
      <div style={{ display: "grid", gap: 14, maxWidth: 640 }}>
        <label className="f">
          Arquivo do pacote
          <input
            key={entrada}
            type="file"
            accept=".json,application/json"
            onChange={async (e) => {
              const arquivo = e.target.files?.[0];
              setResultado(null);
              setProblema(null);
              setEscolhido(null);
              if (!arquivo) return;
              const r = await pacotes.previa(arquivo);
              if (r.tipo !== "ok") return setProblema(r);
              setEscolhas({});
              setEscolhido({ nome: arquivo.name, texto: await arquivo.text(), itens: r.corpo.itens });
            }}
          />
        </label>
      </div>
      {problema && (
        <div className="erro" role="alert">
          {mensagem(problema)}
        </div>
      )}
      {escolhido && (
        <form
          style={{ display: "grid", gap: 12 }}
          onSubmit={async (e) => {
            e.preventDefault();
            const lista = escolhido.itens.filter((i) => i.existe).map((i) => ({ tipo: i.tipo, nome: i.nome, escolha: escolhas[chave(i)] ?? "pular" }));
            const r = await pacotes.importar(JSON.parse(escolhido.texto), lista);
            if (r.tipo !== "ok") return setProblema(r);
            const trazidos = r.corpo.itens.filter((i) => i.desfecho !== "pulado" && i.desfecho !== "igual").length;
            avisar(`Pacote importado: ${plural(trazidos, "item", "itens")}.`);
            setResultado(r.corpo.itens);
            limpar();
            importado();
          }}
        >
          <p>
            <b>{escolhido.nome}</b> · {plural(escolhido.itens.length, "item", "itens")}
          </p>
          <table className="stack">
            <thead>
              <tr>
                <th>Tipo</th>
                <th>Nome</th>
                <th>Situação</th>
                <th>O que fazer</th>
              </tr>
            </thead>
            <tbody>
              {escolhido.itens.map((i) => (
                <tr key={chave(i)}>
                  <td data-l="Tipo">{TIPO[i.tipo]}</td>
                  <td data-l="Nome">
                    <b>{i.nome}</b>
                  </td>
                  <td data-l="Situação">{i.existe ? <span className="tag ro">Já existe</span> : <span className="tag k">Novo</span>}</td>
                  <td data-l="O que fazer">
                    {i.existe ? (
                      <select
                        aria-label={`O que fazer com ${i.nome}`}
                        value={escolhas[chave(i)] ?? "pular"}
                        onChange={(e) => setEscolhas({ ...escolhas, [chave(i)]: e.target.value as Escolha })}
                      >
                        {ESCOLHAS.map(([v, rotulo]) => (
                          <option key={v} value={v}>
                            {rotulo}
                          </option>
                        ))}
                      </select>
                    ) : (
                      "Importar"
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="acoes">
            <button type="submit" className="b red">
              Importar
            </button>
            <button type="button" className="b txt" onClick={limpar}>
              Cancelar
            </button>
          </div>
        </form>
      )}
      {resultado && <Resultado itens={resultado} />}
    </div>
  );
}

const DESFECHO: Record<ItemImportado["desfecho"], (i: ItemImportado) => string> = {
  novo: (i) => `Importado como ${i.codigo}`,
  substituido: (i) => `Substituiu ${i.codigo} com uma versão nova`,
  igual: (i) => `Já era igual a ${i.codigo}: nada mudou`,
  pulado: () => "Pulado: ficou o que já existia",
  copia: (i) => `Importado como “${i.nome_final}” (${i.codigo})`,
};

function Resultado({ itens }: { itens: ItemImportado[] }) {
  return (
    <table className="stack" aria-label="Resultado da importação">
      <thead>
        <tr>
          <th>Tipo</th>
          <th>Nome</th>
          <th>Resultado</th>
        </tr>
      </thead>
      <tbody>
        {itens.map((i) => (
          <tr key={`${i.tipo}:${i.nome}`}>
            <td data-l="Tipo">{TIPO[i.tipo]}</td>
            <td data-l="Nome">
              <b>{i.nome}</b>
            </td>
            <td data-l="Resultado">{DESFECHO[i.desfecho](i)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
