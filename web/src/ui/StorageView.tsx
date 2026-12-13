import { createElement, Fragment, useMemo, type ReactNode } from "react";
import { parseStorage, type StorageNode } from "../domain/storage";

function render(nodes: StorageNode[]): ReactNode {
  return nodes.map((node, index) => {
    if (node.kind === "text") return <Fragment key={index}>{node.text}</Fragment>;
    if (node.kind === "macro") return <pre key={index} className="page-text">{node.code}</pre>;
    if (node.kind === "box") return <div key={index} className="page-box">{render(node.children)}</div>;
    if (node.kind === "link")
      return (
        <Fragment key={index}>
          {render(node.children)} <span className="muted small">({node.href || "link sem destino"})</span>
        </Fragment>
      );
    return node.tag === "br"
      ? <br key={index} />
      : createElement(node.tag, { key: index }, render(node.children));
  });
}

/** Prévia aproximada da página: títulos, listas, tabelas e quadros. Os links não são clicáveis
 * e mostram o destino; as imagens ficam de fora, e os diagramas aparecem na seção própria. */
export function StorageView({ body, label }: { body: string; label: string }) {
  const tree = useMemo(() => parseStorage(body), [body]);
  return (
    <article className="page-preview" aria-label={label}>
      {render(tree)}
    </article>
  );
}
