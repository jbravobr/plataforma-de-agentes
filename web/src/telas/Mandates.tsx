import { Fragment, useState } from "react";
import { CATEGORIAS, MANDATES, cadastros, type Cadastro, type Categoria, type Mandate, type Versao } from "../api";
import { diferenca } from "../diferenca";
import { Cabecalho, CampoEmPilha, ComLeitura, Excluir, camposDe, data, mensagem, useLeitura, type Problema } from "../pecas";

// "novo" é o formulário em branco; um número é o mandate aberto; null abre o primeiro da lista.
type Selecao = number | "novo" | null;

export function TelaMandates({ avisar }: { avisar: (t: string) => void }) {
  const [lista, recarregar] = useLeitura(() => cadastros.listar(MANDATES));
  const [sel, setSel] = useState<Selecao>(null);
  // A versão recém-salva abre já com a diferença à mostra.
  const [abrir, setAbrir] = useState<number | null>(null);
  const ms = lista.tipo === "ok" ? lista.corpo : [];
  return (
    <>
      <Cabecalho
        eyebrow="Construir"
        titulo="Mandates"
        lead="As regras de arquitetura da casa. Os agentes leem os mandates vigentes e citam os que se aplicam. Cada edição gera uma versão."
        acoes={
          ms.length > 0 && (
            <button
              type="button"
              className="b red"
              onClick={() => {
                setSel("novo");
                setAbrir(null);
              }}
            >
              Novo mandate
            </button>
          )
        }
      />
      <ComLeitura leitura={lista}>
        {(ms) => {
          if (!ms.length && sel !== "novo")
            return (
              <div className="grande-vazio">
                <span className="num">0</span>
                <h3>Nenhum mandate ainda</h3>
                <p>
                  Sem mandates, os agentes trabalham sem as regras da casa e avisam isso no relatório. Comece pelas regras que mais aparecem nas revisões, como integração
                  entre domínios e dados sensíveis.
                </p>
                <div className="acoes">
                  <button type="button" className="b red" onClick={() => setSel("novo")}>
                    Criar o primeiro mandate
                  </button>
                </div>
              </div>
            );
          const atual = sel === "novo" ? undefined : (ms.find((m) => m.numero === sel) ?? ms[0]);
          return (
            <div className="duas">
              <ListaDeMandates
                ms={ms}
                sel={atual?.numero ?? null}
                escolher={(n) => {
                  setSel(n);
                  setAbrir(null);
                }}
              />
              <div>
                <FormMandate
                  key={atual ? `form:${atual.numero}:${atual.versao}` : "form:novo"}
                  atual={atual}
                  avisar={avisar}
                  cancelar={ms.length ? () => setSel(null) : undefined}
                  salvo={async (c, nova) => {
                    await recarregar();
                    setSel(c.numero);
                    setAbrir(nova ? c.versao : null);
                  }}
                  excluido={async () => {
                    await recarregar();
                    setSel(null);
                  }}
                />
                {atual && <Historico key={`hist:${atual.numero}:${atual.versao}`} mandate={atual} abrir={abrir} />}
              </div>
            </div>
          );
        }}
      </ComLeitura>
    </>
  );
}

function ListaDeMandates({ ms, sel, escolher }: { ms: Cadastro<Mandate>[]; sel: number | null; escolher: (n: number) => void }) {
  const [busca, setBusca] = useState("");
  const q = busca.toLowerCase();
  const achados = ms.filter(({ codigo, conteudo: c }) => `${codigo} ${c.titulo} ${c.categoria} ${c.texto}`.toLowerCase().includes(q));
  return (
    <div>
      <div className="busca">
        <input type="search" aria-label="Buscar mandates" placeholder="Buscar por título, categoria ou texto" value={busca} onChange={(e) => setBusca(e.target.value)} />
      </div>
      <div className="lista">
        {achados.length ? (
          achados.map((m) => (
            <button
              type="button"
              key={m.numero}
              className={m.numero === sel ? "item sel" : "item"}
              aria-current={m.numero === sel ? "true" : undefined}
              style={{ gridTemplateColumns: "5.5rem minmax(0,1fr)" }}
              onClick={() => escolher(m.numero)}
            >
              <span className="id">{m.codigo}</span>
              <span>
                <b>{m.conteudo.titulo}</b>
                <br />
                <span className="hint">
                  {m.conteudo.categoria} · versão {m.versao} · {data(m.em)}
                </span>
              </span>
            </button>
          ))
        ) : (
          <p className="vazio">Nenhum mandate encontrado.</p>
        )}
      </div>
    </div>
  );
}

type PropsForm = {
  atual: Cadastro<Mandate> | undefined;
  avisar: (t: string) => void;
  cancelar?: () => void;
  salvo: (c: Cadastro<Mandate>, versaoNova: boolean) => Promise<void>;
  excluido: () => Promise<void>;
};

function FormMandate({ atual, avisar, cancelar, salvo, excluido }: PropsForm) {
  const [m, setM] = useState<Mandate>(atual?.conteudo ?? { titulo: "", categoria: CATEGORIAS[0], texto: "" });
  const [nota, setNota] = useState("");
  const [problema, setProblema] = useState<Problema | null>(null);
  const [salvando, setSalvando] = useState(false);
  const erro = camposDe(problema);
  return (
    <form
      className="form pilha"
      noValidate
      onSubmit={async (e) => {
        e.preventDefault();
        setSalvando(true);
        const r = atual ? await cadastros.editar(MANDATES, atual.numero, m, nota) : await cadastros.criar(MANDATES, m, nota);
        setSalvando(false);
        if (r.tipo !== "ok") return setProblema(r);
        const c = r.corpo;
        if (!atual) avisar(`${c.codigo} criado.`);
        else if (c.versao === atual.versao) avisar("Nada mudou, então nenhuma versão nova foi criada.");
        else avisar(`${c.codigo} ganhou a versão ${c.versao}.`);
        await salvo(c, !!atual && c.versao !== atual.versao);
      }}
    >
      <h3>{atual ? `${atual.codigo} · versão ${atual.versao}` : "Novo mandate"}</h3>
      {problema && (
        <div className="erro" role="alert">
          {mensagem(problema)}
        </div>
      )}
      <CampoEmPilha campo="titulo" rotulo="Título" erro={erro.titulo}>
        {(l) => <input id="titulo" type="text" value={m.titulo} onChange={(e) => setM({ ...m, titulo: e.target.value })} {...l} />}
      </CampoEmPilha>
      <CampoEmPilha campo="categoria" rotulo="Categoria" erro={erro.categoria}>
        {(l) => (
          <select id="categoria" value={m.categoria} onChange={(e) => setM({ ...m, categoria: e.target.value as Categoria })} {...l}>
            {CATEGORIAS.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        )}
      </CampoEmPilha>
      <CampoEmPilha campo="texto" rotulo="Texto" erro={erro.texto}>
        {(l) => <textarea id="texto" rows={6} value={m.texto} onChange={(e) => setM({ ...m, texto: e.target.value })} {...l} />}
      </CampoEmPilha>
      <CampoEmPilha campo="nota" rotulo="O que mudou" dica="Uma linha para o histórico. Opcional." erro={erro.nota}>
        {(l) => <input id="nota" type="text" value={nota} onChange={(e) => setNota(e.target.value)} {...l} />}
      </CampoEmPilha>
      <div className="acoes">
        <button type="submit" className="b red" disabled={salvando}>
          {atual ? "Salvar nova versão" : "Criar mandate"}
        </button>
        {!atual && cancelar && (
          <button type="button" className="b lin" onClick={cancelar}>
            Cancelar
          </button>
        )}
        {atual && (
          <Excluir
            pergunta={`Excluir o ${atual.codigo} e todo o histórico dele? Os agentes deixam de ler este mandate. Isto não se desfaz.`}
            excluir={async () => {
              const r = await cadastros.excluir(MANDATES, atual.numero);
              if (r.tipo !== "ok") return r;
              avisar(`${atual.codigo} excluído.`);
              await excluido();
              return null;
            }}
          />
        )}
      </div>
    </form>
  );
}

function Historico({ mandate, abrir }: { mandate: Cadastro<Mandate>; abrir: number | null }) {
  const [versoes] = useLeitura(() => cadastros.versoes(MANDATES, mandate.numero));
  const [abertas, setAbertas] = useState<Set<number>>(() => new Set(abrir === mandate.versao ? [abrir] : []));
  const alternar = (v: number) => {
    const novas = new Set(abertas);
    if (!novas.delete(v)) novas.add(v);
    setAbertas(novas);
  };
  return (
    <>
      <h2>Histórico de versões</h2>
      <ComLeitura leitura={versoes}>
        {(vs) => (
          <ol className="hist">
            {[...vs].reverse().map((v) => {
              const antes = vs.find((o) => o.versao === v.versao - 1);
              const aberta = abertas.has(v.versao);
              return (
                <li key={v.versao}>
                  <div className="linha">
                    <span>
                      <b>Versão {v.versao}</b> · {data(v.em)}
                      {v.nota ? ` · ${v.nota}` : antes ? " · Sem nota" : ""}
                    </span>
                    {antes ? (
                      <button type="button" className="b txt" aria-expanded={aberta} onClick={() => alternar(v.versao)}>
                        {aberta ? "Esconder" : "Ver o que mudou"}
                      </button>
                    ) : (
                      <span className="hint">Primeira versão</span>
                    )}
                  </div>
                  {aberta && antes && <OQueMudou antes={antes} depois={v} />}
                </li>
              );
            })}
          </ol>
        )}
      </ComLeitura>
    </>
  );
}

function OQueMudou({ antes, depois }: { antes: Versao<Mandate>; depois: Versao<Mandate> }) {
  const [a, d] = [antes.conteudo, depois.conteudo];
  return (
    <div className="mudou" role="group" aria-label={`O que mudou da versão ${antes.versao} para a ${depois.versao}`}>
      {a.titulo !== d.titulo && (
        <p>
          <b>Título:</b> <Diferenca antes={a.titulo} depois={d.titulo} />
        </p>
      )}
      {a.categoria !== d.categoria && (
        <p>
          <b>Categoria:</b> <del>{a.categoria}</del> <ins>{d.categoria}</ins>
        </p>
      )}
      <p className="texto-diff">
        <Diferenca antes={a.texto} depois={d.texto} />
      </p>
    </div>
  );
}

function Diferenca({ antes, depois }: { antes: string; depois: string }) {
  return (
    <>
      {diferenca(antes, depois).map((t, i) =>
        t.tipo === "igual" ? <Fragment key={i}>{t.texto}</Fragment> : t.tipo === "saiu" ? <del key={i}>{t.texto}</del> : <ins key={i}>{t.texto}</ins>,
      )}
    </>
  );
}
