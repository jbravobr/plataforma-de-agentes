/* eslint-disable jsx-a11y/no-redundant-roles, jsx-a11y/no-interactive-element-to-noninteractive-role --
 * os papéis só parecem redundantes: o CSS do celular põe display: block na tabela, e o papel
 * explícito é o que mantém a tabela visível ao leitor de tela. */
import type { ReactNode } from "react";

export type Column<T> = { header: string; cell: (row: T) => ReactNode };

/** Tabela que vira um bloco por linha no celular. O cabeçalho e o rótulo de cada célula saem da
 * mesma coluna, e os papéis ARIA ficam explícitos: com `display: block`, alguns navegadores
 * deixam de expor a tabela ao leitor de tela. */
export function StackTable<T>({ columns, rows, rowKey }: { columns: Column<T>[]; rows: T[]; rowKey: (row: T) => string }) {
  return (
    <div className="table-wrap">
      <table className="stack-mobile" role="table">
        <thead role="rowgroup">
          <tr role="row">
            {columns.map((column) => (
              <th key={column.header} scope="col" role="columnheader">
                {column.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody role="rowgroup">
          {rows.map((row) => (
            <tr key={rowKey(row)} role="row">
              {columns.map((column) => (
                <td key={column.header} role="cell" data-label={column.header}>
                  {column.cell(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
