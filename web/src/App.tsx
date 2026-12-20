import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { api, execucoes, type ModeloVisto } from "./api";
import { mensagem, type Leitura } from "./pecas";
import { DENTRO, ROTAS, useRota, type Rota } from "./rotas";
import { TEMAS, escolherTema, temaEscolhido, type Tema } from "./tema";
import { TelaAgente, TelaAgentes } from "./telas/Agentes";
import { TelaArtefato } from "./telas/Artefato";
import { TelaAtlassian } from "./telas/Atlassian";
import { TelaConversa } from "./telas/Conversa";
import { TelaExecucao, TelaExecucoes, TelaInicio } from "./telas/Execucoes";
import { TelaRevisao } from "./telas/Revisao";
import { TelaMandates } from "./telas/Mandates";
import { TelaModelo, rotuloDoModelo } from "./telas/Modelo";
import { TelaPacotes } from "./telas/Pacotes";
import { TelaSkills } from "./telas/Skills";
import { TelaWorkflow, TelaWorkflows } from "./telas/Workflows";

const GRUPOS = [...new Set(Object.values(ROTAS).map((r) => r.grupo))];
const DOS_GRUPOS = (g: string) => (Object.keys(ROTAS) as Rota[]).filter((r) => ROTAS[r].grupo === g && !DENTRO[r]);

type PropsDeTela = { param: string; modelo: Leitura<ModeloVisto>; salvo: (v: ModeloVisto) => void; avisar: (t: string) => void };

// O que cada rota mostra.
const TELAS: Record<Rota, (p: PropsDeTela) => ReactNode> = {
  inicio: (p) => <TelaInicio avisar={p.avisar} />,
  execucoes: (p) => <TelaExecucoes avisar={p.avisar} />,
  execucao: (p) => <TelaExecucao key={p.param} param={p.param} avisar={p.avisar} />,
  revisao: (p) => <TelaRevisao key={p.param} param={p.param} avisar={p.avisar} />,
  workflows: (p) => <TelaWorkflows avisar={p.avisar} />,
  workflow: (p) => <TelaWorkflow key={p.param} param={p.param} avisar={p.avisar} />,
  conversa: (p) => <TelaConversa param={p.param} avisar={p.avisar} />,
  artefato: (p) => <TelaArtefato param={p.param} />,
  "configuracoes-modelo": (p) => <TelaModelo leitura={p.modelo} aoSalvar={p.salvo} avisar={p.avisar} />,
  "configuracoes-atlassian": (p) => <TelaAtlassian avisar={p.avisar} />,
  mandates: (p) => <TelaMandates avisar={p.avisar} />,
  skills: (p) => <TelaSkills avisar={p.avisar} />,
  agentes: () => <TelaAgentes />,
  agente: (p) => <TelaAgente key={p.param} param={p.param} modelo={p.modelo} avisar={p.avisar} />,
  pacotes: (p) => <TelaPacotes avisar={p.avisar} />,
};

// As execuções que esperam o arquiteto, no menu. Lidas de novo a cada CONTAGEM e ao trocar de tela.
const CONTAGEM = 5000;

function useParaRevisar(rota: Rota, param: string) {
  const [n, setN] = useState(0);
  useEffect(() => {
    let viva = true;
    const ler = () => void execucoes.contagem().then((r) => viva && r.tipo === "ok" && setN(r.corpo.esperando_revisao + r.corpo.pronta_para_entrega));
    ler();
    const vez = setInterval(ler, CONTAGEM);
    return () => {
      viva = false;
      clearInterval(vez);
    };
  }, [rota, param]);
  return n;
}

function EscolhaDoTema() {
  const [tema, setTema] = useState<Tema>(temaEscolhido);
  return (
    <div className="tema" role="radiogroup" aria-label="Tema">
      {(Object.entries(TEMAS) as [Tema, string][]).map(([t, nome]) => (
        <label key={t}>
          <input
            type="radio"
            name="tema"
            checked={tema === t}
            onChange={() => {
              escolherTema(t);
              setTema(t);
            }}
          />
          {nome}
        </label>
      ))}
    </div>
  );
}

type Aviso = { id: number; texto: string };
let proximoAviso = 0;

export function App() {
  const { rota, param } = useRota();
  const [menuAberto, setMenuAberto] = useState(false);
  const [modelo, setModelo] = useState<Leitura<ModeloVisto>>({ tipo: "carregando" });
  const [avisos, setAvisos] = useState<Aviso[]>([]);
  const tela = useRef<HTMLElement>(null);
  const botaoMenu = useRef<HTMLButtonElement>(null);
  const paraRevisar = useParaRevisar(rota, param);

  useEffect(() => {
    let viva = true;
    void api.lerModelo().then((r) => viva && setModelo(r));
    return () => {
      viva = false;
    };
  }, []);

  // Trocar de tela: título da aba, topo da página, foco no conteúdo e menu móvel fechado.
  useEffect(() => {
    document.title = `${ROTAS[rota].nome} · Plataforma de agentes`;
    scrollTo(0, 0);
    tela.current?.focus({ preventScroll: true });
    setMenuAberto(false);
  }, [rota, param]);

  useEffect(() => {
    if (!menuAberto) return;
    const fechar = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setMenuAberto(false);
      botaoMenu.current?.focus();
    };
    addEventListener("keydown", fechar);
    return () => removeEventListener("keydown", fechar);
  }, [menuAberto]);

  const avisar = useCallback((texto: string) => {
    const id = ++proximoAviso;
    setAvisos((a) => [...a, { id, texto }]);
    setTimeout(() => setAvisos((a) => a.filter((x) => x.id !== id)), 5200);
  }, []);

  const salvo = useCallback((v: ModeloVisto) => setModelo({ tipo: "ok", corpo: v }), []);

  return (
    <>
      <button type="button" className="pular" onClick={() => tela.current?.focus()}>
        Pular para o conteúdo
      </button>
      <div className={menuAberto ? "app aberto" : "app"}>
        <header className="top">
          <a className="marca" href="#inicio">
            Plataforma de agentes
          </a>
          <button
            ref={botaoMenu}
            className="b sm"
            type="button"
            aria-expanded={menuAberto}
            aria-controls="menu"
            onClick={() => setMenuAberto(!menuAberto)}
          >
            Menu
          </button>
        </header>
        <nav id="menu" aria-label="Navegação principal">
          <a className="marca" href="#inicio">
            Plataforma
            <br />
            de agentes
          </a>
          {GRUPOS.map((g) => (
            <div className="grupo" key={g}>
              <p>{g}</p>
              {DOS_GRUPOS(g).map((r) => (
                <a key={r} href={`#${r}`} aria-current={r === rota || r === DENTRO[rota] ? "page" : undefined}>
                  {ROTAS[r].nome}
                  {r === "execucoes" && paraRevisar > 0 && (
                    <span className="cont" aria-label={`${paraRevisar} aguardando você`}>
                      {paraRevisar}
                    </span>
                  )}
                </a>
              ))}
            </div>
          ))}
          <div className="rodape">
            <EscolhaDoTema />
            <span>{modelo.tipo === "carregando" ? "" : modelo.tipo === "ok" ? rotuloDoModelo(modelo.corpo) : mensagem(modelo)}</span>
          </div>
        </nav>
        <main id="tela" tabIndex={-1} ref={tela}>
          {TELAS[rota]({ param, modelo, salvo, avisar })}
        </main>
      </div>
      <div id="avisos" role="status" aria-live="polite">
        {avisos.map((a) => (
          <div className="aviso" key={a.id}>
            {a.texto}
          </div>
        ))}
      </div>
    </>
  );
}
