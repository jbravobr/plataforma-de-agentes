import { useCallback, useEffect, useRef, useState } from "react";
import { api, type ModeloVisto } from "./api";
import { Cabecalho, mensagem, type Leitura } from "./pecas";
import { ROTAS, useRota, type Rota } from "./rotas";
import { TelaAtlassian } from "./telas/Atlassian";
import { TelaModelo, rotuloDoModelo } from "./telas/Modelo";

const GRUPOS = [...new Set(Object.values(ROTAS).map((r) => r.grupo))];
const DOS_GRUPOS = (g: string) => (Object.keys(ROTAS) as Rota[]).filter((r) => ROTAS[r].grupo === g);

type Aviso = { id: number; texto: string };
let proximoAviso = 0;

export function App() {
  const rota = useRota();
  const [menuAberto, setMenuAberto] = useState(false);
  const [modelo, setModelo] = useState<Leitura<ModeloVisto>>({ tipo: "carregando" });
  const [avisos, setAvisos] = useState<Aviso[]>([]);
  const tela = useRef<HTMLElement>(null);
  const botaoMenu = useRef<HTMLButtonElement>(null);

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
  }, [rota]);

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

  const info = ROTAS[rota];
  return (
    <>
      <div className={menuAberto ? "app aberto" : "app"}>
        <header className="top">
          <a className="marca" href="#inicio">
            Plataforma de agentes
          </a>
          <button
            ref={botaoMenu}
            className="b lin sm"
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
                <a key={r} href={`#${r}`} aria-current={r === rota ? "page" : undefined}>
                  {ROTAS[r].nome}
                </a>
              ))}
            </div>
          ))}
          <div className="rodape">
            <span>{modelo.tipo === "carregando" ? "" : modelo.tipo === "ok" ? rotuloDoModelo(modelo.corpo) : mensagem(modelo)}</span>
          </div>
        </nav>
        <main id="tela" tabIndex={-1} ref={tela}>
          {info.unidade ? (
            <EmBreve grupo={info.grupo} nome={info.nome} unidade={info.unidade} inicio={rota === "inicio"} />
          ) : rota === "configuracoes-modelo" ? (
            <TelaModelo leitura={modelo} aoSalvar={salvo} avisar={avisar} />
          ) : (
            <TelaAtlassian avisar={avisar} />
          )}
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

function EmBreve({ grupo, nome, unidade, inicio }: { grupo: string; nome: string; unidade: string; inicio: boolean }) {
  return (
    <>
      <Cabecalho eyebrow={grupo} titulo={nome} />
      <div className="vazio">
        <p>Chega na {unidade}.</p>
        {inicio && (
          <p>
            Enquanto isso, configure o <a href="#configuracoes-modelo">Modelo</a> e o <a href="#configuracoes-atlassian">Atlassian</a>.
          </p>
        )}
      </div>
    </>
  );
}
