import { useMemo, type ReactNode } from "react";
import Markdown, { defaultUrlTransform, type Components } from "react-markdown";
import remarkGfm from "remark-gfm";

// O texto vem do modelo, que lê o Jira e o Confluence: é dado de fora. O react-markdown mostra o
// HTML do texto como texto, e o defaultUrlTransform zera o endereço com esquema fora de http,
// https, mailto, irc e xmpp (javascript:, data:, vbscript:). Aqui, um link zerado vira texto, a
// imagem não carrega (não chama endereço de fora) e o link externo abre em outra aba sem dar
// acesso à janela nem mandar o Referer.
const PECAS: Components = {
  a: ({ href, children }) => {
    if (!href) return <span>{children}</span>;
    if (href.startsWith("#")) return <a href={href}>{children}</a>;
    return (
      <a href={href} target="_blank" rel="noopener noreferrer">
        {children}
      </a>
    );
  },
  img: ({ alt }) => <span className="hint">[imagem: {alt || "sem descrição"}]</span>,
};

const TITULOS = ["h1", "h2", "h3", "h4", "h5", "h6"] as const;

// Os títulos descem `niveis` níveis: o documento dentro de uma página não disputa o h1 dela.
const rebaixados = (niveis: number): Components =>
  Object.fromEntries(
    TITULOS.map((titulo, i) => {
      const Novo = TITULOS[Math.min(i + niveis, TITULOS.length - 1)];
      return [titulo, ({ children }: { children?: ReactNode }) => <Novo>{children}</Novo>];
    }),
  );

export function TextoMarkdown({ texto, rebaixar = 0 }: { texto: string; rebaixar?: number }) {
  const pecas = useMemo(() => (rebaixar ? { ...PECAS, ...rebaixados(rebaixar) } : PECAS), [rebaixar]);
  return (
    <div className="md">
      <Markdown remarkPlugins={[remarkGfm]} components={pecas} urlTransform={defaultUrlTransform}>
        {texto}
      </Markdown>
    </div>
  );
}
