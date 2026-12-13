import { useEffect, useRef, useState } from "react";
import { ROTAS, useRota, type Rota } from "./rotas";

const GRUPOS = [...new Set(Object.values(ROTAS).map((r) => r.grupo))];
const DOS_GRUPOS = (g: string) => (Object.keys(ROTAS) as Rota[]).filter((r) => ROTAS[r].grupo === g);

export function App() {
  const rota = useRota();
  const [menuAberto, setMenuAberto] = useState(false);
  const tela = useRef<HTMLElement>(null);
  const botaoMenu = useRef<HTMLButtonElement>(null);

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

  const info = ROTAS[rota];
  return (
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
      </nav>
      <main id="tela" tabIndex={-1} ref={tela}>
        <header className="cab">
          <p className="eyebrow">{info.grupo}</p>
          <h1>{info.nome}</h1>
        </header>
        <div className="vazio">
          <p>Chega na {info.unidade}.</p>
          {rota === "inicio" && (
            <p>
              Enquanto isso, configure o <a href="#configuracoes-modelo">Modelo</a> e o{" "}
              <a href="#configuracoes-atlassian">Atlassian</a>.
            </p>
          )}
        </div>
      </main>
    </div>
  );
}
