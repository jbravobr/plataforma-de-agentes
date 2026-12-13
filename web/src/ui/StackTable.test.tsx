import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { StackTable } from "./StackTable";

describe("StackTable", () => {
  it("cada célula leva o rótulo da coluna, e a tabela declara os papéis para o leitor de tela", () => {
    render(
      <StackTable
        columns={[
          { header: "Issue", cell: (row: { key: string; status: string }) => row.key },
          { header: "Situação", cell: (row) => row.status },
        ]}
        rows={[{ key: "PSR-1", status: "Concluída" }]}
        rowKey={(row) => row.key}
      />,
    );

    const table = screen.getByRole("table");
    expect(table).toHaveAttribute("role", "table");
    expect(within(table).getAllByRole("columnheader").map((th) => th.textContent)).toEqual(["Issue", "Situação"]);
    const cells = within(table).getAllByRole("cell");
    expect(cells.map((cell) => [cell.dataset.label, cell.textContent])).toEqual([
      ["Issue", "PSR-1"],
      ["Situação", "Concluída"],
    ]);
    for (const row of within(table).getAllByRole("row")) expect(row).toHaveAttribute("role", "row");
  });
});
