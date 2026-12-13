import { describe, expect, it } from "vitest";
import { parseStorage } from "./storage";

describe("parseStorage", () => {
  it("mantém títulos, parágrafos e listas", () => {
    expect(parseStorage("<h2>Contexto</h2><p>Texto <strong>forte</strong></p><ul><li>um</li></ul>")).toEqual([
      { kind: "element", tag: "h2", children: [{ kind: "text", text: "Contexto" }] },
      {
        kind: "element",
        tag: "p",
        children: [
          { kind: "text", text: "Texto " },
          { kind: "element", tag: "strong", children: [{ kind: "text", text: "forte" }] },
        ],
      },
      {
        kind: "element",
        tag: "ul",
        children: [{ kind: "element", tag: "li", children: [{ kind: "text", text: "um" }] }],
      },
    ]);
  });

  it("tira script, imagem e atributos, e troca link por texto com o destino à vista", () => {
    const nodes = parseStorage(
      '<p onclick="x()">a<script>alert(1)</script><img src="https://fora/x.png"/><a href="https://fora">link</a></p>',
    );
    expect(nodes).toEqual([
      {
        kind: "element",
        tag: "p",
        children: [
          { kind: "text", text: "a" },
          { kind: "link", href: "https://fora", children: [{ kind: "text", text: "link" }] },
        ],
      },
    ]);
  });

  it("mostra o texto de uma macro de corpo rico, como info ou expandir", () => {
    const body =
      '<ac:structured-macro ac:name="info"><ac:parameter ac:name="title">Atenção</ac:parameter>' +
      "<ac:rich-text-body><p>importante</p></ac:rich-text-body></ac:structured-macro>";
    expect(parseStorage(body)).toEqual([
      { kind: "box", name: "info", children: [{ kind: "element", tag: "p", children: [{ kind: "text", text: "importante" }] }] },
    ]);
  });

  it("vira bloco de código a macro com corpo e ignora os parâmetros", () => {
    const body =
      '<ac:structured-macro ac:name="code"><ac:parameter ac:name="language">text</ac:parameter>' +
      "<ac:plain-text-body><![CDATA[graph TD\nA-->B]]></ac:plain-text-body></ac:structured-macro>";
    expect(parseStorage(body)).toEqual([{ kind: "macro", name: "code", code: "graph TD\nA-->B" }]);
  });

  it("ignora a imagem anexada do Confluence", () => {
    expect(parseStorage('<p><ac:image><ri:attachment ri:filename="a.svg"/></ac:image></p>')).toEqual([
      { kind: "element", tag: "p", children: [] },
    ]);
  });
});
