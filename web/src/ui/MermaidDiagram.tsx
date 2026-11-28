import { useEffect, useState } from "react";
import type { MermaidConfig } from "mermaid";
import { Loading } from "./status";

/** O texto do diagrama vem do modelo, então é dado não confiável: `strict` faz o Mermaid
 * escapar o HTML dos rótulos e desligar cliques, e `secure` impede que uma diretiva
 * `%%{init}%%` do texto troque o tema, o CSS ou as fontes. Além disso, a tela mostra o SVG como
 * imagem, onde script não roda e nada externo carrega. */
export const MERMAID_CONFIG: MermaidConfig = {
  startOnLoad: false,
  securityLevel: "strict",
  secure: [
    "secure",
    "securityLevel",
    "startOnLoad",
    "maxTextSize",
    "suppressErrorRendering",
    "maxEdges",
    "themeCSS",
    "themeVariables",
    "fontFamily",
    "altFontFamily",
  ],
};

/** SVG do diagrama. A lib carrega aqui, na primeira figura, fora do bundle principal. Texto
 * inválido rejeita com a mensagem do parser, sem desenhar nada. */
export async function drawMermaid(id: string, source: string): Promise<string> {
  const { default: mermaid } = await import("mermaid");
  mermaid.initialize(MERMAID_CONFIG);
  await mermaid.parse(source);
  const { svg } = await mermaid.render(id, source);
  return asXml(svg);
}

/** O Mermaid serializa os rótulos HTML como HTML (`<br>` sem fechar), e SVG em <img> só
 * desenha XML bem formado. O documento do DOMParser é inerte: nada dele executa. */
function asXml(svg: string): string {
  const root = new DOMParser().parseFromString(svg, "text/html").querySelector("svg");
  return root ? new XMLSerializer().serializeToString(root) : svg;
}

/** A largura em que o Mermaid desenhou: a imagem cabe na coluna sem passar dela e, em
 * tamanho real, rola dentro do quadro para o texto de um diagrama largo ficar legível. */
function svgWidth(svg: string): number | undefined {
  const width = Number(/viewBox="[\d.-]+ [\d.-]+ ([\d.]+) /.exec(svg)?.[1]);
  return width > 0 ? Math.ceil(width) : undefined;
}

export function svgDataUrl(svg: string): string {
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

type Drawing = { state: "drawing" } | { state: "drawn"; svg: string } | { state: "failed"; message: string };

/** Desenha o Mermaid no navegador. `id` vira id de elemento: só letras, dígitos e hífen. */
export function MermaidDiagram({ id, source, title }: { id: string; source: string; title: string }) {
  const [drawing, setDrawing] = useState<Drawing>({ state: "drawing" });
  const [actualSize, setActualSize] = useState(false);

  useEffect(() => {
    let current = true;
    setDrawing({ state: "drawing" });
    drawMermaid(id, source).then(
      (svg) => current && setDrawing({ state: "drawn", svg }),
      (error: unknown) =>
        current && setDrawing({ state: "failed", message: error instanceof Error ? error.message : String(error) }),
    );
    return () => {
      current = false;
    };
  }, [id, source]);

  if (drawing.state === "drawing") return <Loading label="Desenhando o diagrama…" />;
  if (drawing.state === "failed") {
    return (
      <div role="alert" className="notice notice-bad">
        <p className="notice-title">Não foi possível desenhar o diagrama</p>
        <p className="prewrap small">{drawing.message}</p>
        <p>O código Mermaid ao lado e os anexos continuam disponíveis.</p>
      </div>
    );
  }
  const width = svgWidth(drawing.svg);
  return (
    <div>
      <div className="diagram-frame">
        <img
          className="diagram"
          src={svgDataUrl(drawing.svg)}
          alt={`Diagrama: ${title}`}
          style={actualSize ? { width, maxWidth: "none" } : { maxWidth: width }}
        />
      </div>
      <button type="button" className="button link small" onClick={() => setActualSize(!actualSize)}>
        {actualSize ? "Ajustar à largura" : "Ver em tamanho real"}
      </button>
    </div>
  );
}
