// Corpo de página do Confluence (storage format, XHTML com as tags `ac:` e `ri:`) como árvore
// fechada: só as tags da lista passam, sem atributos, e nada vira DOM vivo. Link vira texto com
// o destino escrito ao lado, imagem sai (os diagramas aparecem na seção própria), macro de código
// vira bloco de código e macro de corpo rico (info, nota, expandir) vira um quadro com o corpo.
const TAGS = [
  "h1", "h2", "h3", "h4", "h5", "h6", "p", "ul", "ol", "li", "table", "thead", "tbody", "tr",
  "th", "td", "strong", "b", "em", "i", "code", "pre", "br", "blockquote",
] as const; // prettier-ignore
export type StorageTag = (typeof TAGS)[number];
const ALLOWED: ReadonlySet<string> = new Set(TAGS);
const DROPPED: ReadonlySet<string> = new Set(["script", "style", "img", "ac:image", "ac:parameter", "iframe", "object"]);

export type StorageNode =
  | { kind: "text"; text: string }
  | { kind: "element"; tag: StorageTag; children: StorageNode[] }
  | { kind: "macro"; name: string; code: string }
  | { kind: "box"; name: string; children: StorageNode[] }
  | { kind: "link"; href: string; children: StorageNode[] };

// O parser de HTML não conhece CDATA e o fecharia no primeiro `>`, que o código mermaid tem.
function escapeCdata(body: string): string {
  return body.replace(/<!\[CDATA\[([\s\S]*?)\]\]>/g, (_, text: string) =>
    text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"),
  );
}

function macroCode(element: Element): string {
  return Array.from(element.querySelectorAll("*"))
    .filter((child) => child.tagName.toLowerCase() === "ac:plain-text-body")
    .map((body) => body.textContent ?? "")
    .join("");
}

function convert(nodes: NodeListOf<ChildNode>): StorageNode[] {
  return Array.from(nodes).flatMap((node): StorageNode[] => {
    if (node.nodeType === Node.TEXT_NODE) return node.textContent ? [{ kind: "text", text: node.textContent }] : [];
    if (node.nodeType !== Node.ELEMENT_NODE) return [];
    const element = node as Element;
    const tag = element.tagName.toLowerCase();
    if (DROPPED.has(tag)) return [];
    const children = convert(element.childNodes);
    if (tag === "ac:structured-macro") {
      const name = element.getAttribute("ac:name") ?? "";
      const code = macroCode(element);
      if (code) return [{ kind: "macro", name, code }];
      return children.length ? [{ kind: "box", name, children }] : [];
    }
    if (tag === "a") return [{ kind: "link", href: element.getAttribute("href") ?? "", children }];
    return ALLOWED.has(tag) ? [{ kind: "element", tag: tag as StorageTag, children }] : children;
  });
}

export function parseStorage(body: string): StorageNode[] {
  return convert(new DOMParser().parseFromString(escapeCdata(body), "text/html").body.childNodes);
}
