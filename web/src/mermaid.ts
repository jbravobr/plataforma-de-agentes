// O Mermaid desenha o texto que a plataforma gera do modelo do diagrama. Ele carrega só quando um
// diagrama aparece na tela. O desenho usa texto em SVG, sem HTML dentro do SVG: assim o mesmo SVG
// vira PNG num canvas sem contaminá-lo, e o PNG sai com o que a tela mostra.
import type { Mermaid } from "mermaid";

const FONTE = "Arial, Helvetica, sans-serif";
const TINTA = "#000000";
const FUNDO = "#ffffff";
const SUAVE = "#f4f4f4";

const SEGURAS = [
  "secure",
  "securityLevel",
  "startOnLoad",
  "maxTextSize",
  "suppressErrorRendering",
  "maxEdges",
  "theme",
  "themeCSS",
  "themeVariables",
  "fontFamily",
  "htmlLabels",
] as const;

let carregado: Promise<Mermaid> | null = null;
let fila: Promise<unknown> = Promise.resolve();
let contador = 0;

function carregar(): Promise<Mermaid> {
  carregado ??= import("mermaid").then(({ default: mermaid }) => {
    mermaid.initialize({
      startOnLoad: false,
      securityLevel: "strict",
      // Uma diretiva %%{init: ...}%% no texto não muda estas chaves. A plataforma já neutraliza o
      // % dos rótulos; esta lista segura o CSS e o HTML se um texto escapar da neutralização.
      secure: [...SEGURAS],
      theme: "base",
      fontFamily: FONTE,
      htmlLabels: false,
      flowchart: { htmlLabels: false, curve: "linear" },
      sequence: { mirrorActors: false, actorMargin: 40, messageFontSize: 14, actorFontSize: 14 },
      c4: {
        c4ShapeInRow: 3,
        c4BoundaryInRow: 1,
        person_bg_color: TINTA,
        person_border_color: TINTA,
        system_bg_color: "#1f1f1f",
        external_system_bg_color: "#767676",
        external_system_border_color: "#5c5c5c",
        container_bg_color: "#2b2b2b",
        container_border_color: TINTA,
        container_db_bg_color: "#2b2b2b",
        container_db_border_color: TINTA,
        container_queue_bg_color: "#2b2b2b",
        container_queue_border_color: TINTA,
        external_container_bg_color: "#767676",
      },
      // O fundo do rótulo da ligação vem com opacidade 0,5 e a linha risca o texto.
      themeCSS: ".edgeLabel rect { opacity: 1 !important; }",
      themeVariables: {
        fontFamily: FONTE,
        fontSize: "15px",
        background: FUNDO,
        primaryColor: FUNDO,
        primaryTextColor: TINTA,
        primaryBorderColor: TINTA,
        lineColor: TINTA,
        secondaryColor: SUAVE,
        tertiaryColor: SUAVE,
        textColor: TINTA,
        mainBkg: FUNDO,
        nodeBorder: TINTA,
        clusterBkg: SUAVE,
        clusterBorder: TINTA,
        edgeLabelBackground: FUNDO,
        actorBkg: FUNDO,
        actorBorder: TINTA,
        actorTextColor: TINTA,
        actorLineColor: "#555555",
        signalColor: TINTA,
        signalTextColor: TINTA,
        labelBoxBkgColor: SUAVE,
        labelBoxBorderColor: TINTA,
        labelTextColor: TINTA,
        loopTextColor: TINTA,
        noteBkgColor: SUAVE,
        noteTextColor: TINTA,
        noteBorderColor: TINTA,
        sequenceNumberColor: FUNDO,
      },
    });
    return mermaid;
  });
  return carregado;
}

// Desenha um texto Mermaid e devolve o SVG. Um desenho por vez: o Mermaid usa o DOM da página.
export function desenhar(fonte: string): Promise<string> {
  const vez = fila.then(async () => {
    const mermaid = await carregar();
    const id = `mermaid-${++contador}`;
    try {
      return (await mermaid.render(id, fonte)).svg;
    } finally {
      document.getElementById(`d${id}`)?.remove();
    }
  });
  fila = vez.catch(() => undefined);
  return vez;
}

const ESCALA = 2;
const LADO_MAXIMO = 16_000;

type Natural = { svg: string; w: number; h: number };

// O SVG no tamanho do viewBox. O Mermaid o entrega com largura 100%, e um fluxo largo encolhe
// até o texto sumir; no tamanho natural, a tela rola e o PNG sai do mesmo tamanho.
export function emTamanhoNatural(svg: string): Natural {
  const raiz = new DOMParser().parseFromString(svg, "image/svg+xml").documentElement;
  const [, , largura, altura] = (raiz.getAttribute("viewBox") ?? "").split(/[\s,]+/).map(Number);
  if (!(largura > 0 && altura > 0)) throw new Error("o SVG não tem viewBox");
  const w = Math.ceil(largura);
  const h = Math.ceil(altura);
  raiz.setAttribute("width", String(w));
  raiz.setAttribute("height", String(h));
  raiz.removeAttribute("style");
  return { svg: new XMLSerializer().serializeToString(raiz), w, h };
}

// O PNG do SVG natural, num canvas com fundo branco.
export async function pngDoSvg({ svg, w, h }: Natural): Promise<Blob> {
  const url = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml" }));
  try {
    const imagem = new Image();
    imagem.src = url;
    await imagem.decode();
    const escala = Math.min(ESCALA, LADO_MAXIMO / Math.max(w, h));
    const tela = document.createElement("canvas");
    tela.width = Math.round(w * escala);
    tela.height = Math.round(h * escala);
    const pincel = tela.getContext("2d");
    if (!pincel) throw new Error("o navegador não deu o canvas");
    pincel.fillStyle = FUNDO;
    pincel.fillRect(0, 0, tela.width, tela.height);
    pincel.scale(escala, escala);
    pincel.drawImage(imagem, 0, 0, w, h);
    return await new Promise((pronto, falha) => tela.toBlob((b) => (b ? pronto(b) : falha(new Error("o canvas não gerou o PNG"))), "image/png"));
  } finally {
    URL.revokeObjectURL(url);
  }
}
