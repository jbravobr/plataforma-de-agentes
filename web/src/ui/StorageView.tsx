import { createElement, Fragment, useMemo, type ReactNode } from "react";
import { parseStorage, type StorageNode } from "../domain/storage";

function render(nodes: StorageNode[]): ReactNode {
  return nodes.map((node, index) => {
    if (node.kind === "text") return <Fragment key={index}>{node.text}</Fragment>;
    if (node.kind === "macro") return <pre key={index} className="page-text">{node.code}</pre>;
    return node.tag === "br"
      ? <br key={index} />
      : createElement(node.tag, { key: index }, render(node.children));
  });
}

/** A página como o Confluence vai mostrar: títulos, listas e tabelas, sem imagem nem link. */
export function StorageView({ body, label }: { body: string; label: string }) {
  const tree = useMemo(() => parseStorage(body), [body]);
  return (
    <article className="page-preview" aria-label={label}>
      {render(tree)}
    </article>
  );
}
