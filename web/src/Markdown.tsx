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

export function TextoMarkdown({ texto }: { texto: string }) {
  return (
    <div className="md">
      <Markdown remarkPlugins={[remarkGfm]} components={PECAS} urlTransform={defaultUrlTransform}>
        {texto}
      </Markdown>
    </div>
  );
}
