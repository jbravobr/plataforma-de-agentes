import { useEffect, useState } from "react";
import { ARTEFATOS, artefatos, urlDoArquivo, type ArquivoDoArtefato, type ArtefatoEntregue, type ArtefatoVisto, type VersaoDoArtefato } from "../api";
import { TextoMarkdown } from "../Markdown";
import { desenhar, emTamanhoNatural, pngDoSvg } from "../mermaid";
import { Cabecalho, ComLeitura, data, setasNasAbas, useLeitura } from "../pecas";

const ORIGENS = { conversa: "Conversa", execucao: "Execução" } as const;
const ROTULOS: Record<ArquivoDoArtefato["formato"], string> = {
  md: "Markdown",
  mmd: "texto Mermaid",
  drawio: "abre no draw.io para editar",
  png: "imagem",
};

const arquivo = (v: VersaoDoArtefato, formato: ArquivoDoArtefato["formato"]) => v.arquivos.find((a) => a.formato === formato);

// A tela de um artefato: #artefato/7 mostra a versão mais nova; #artefato/7/1, a versão 1.
export function TelaArtefato({ param }: { param: string }) {
  const [, id, pedida] = /^(\d+)(?:\/(\d+))?$/.exec(param) ?? [];
  if (!id) return <p className="vazio">Abra um artefato pela conversa em que ele nasceu.</p>;
  return <ArtefatoAberto key={id} id={Number(id)} pedida={pedida ? Number(pedida) : null} />;
}

function ArtefatoAberto({ id, pedida }: { id: number; pedida: number | null }) {
  const [leitura] = useLeitura(() => artefatos.ler(id));
  return (
    <ComLeitura leitura={leitura}>
      {(a) => {
        const v = a.versoes.find((x) => x.versao === pedida) ?? a.versoes[a.versoes.length - 1];
        return (
          <>
            <Cabecalho
              eyebrow={
                <>
                  <a href={`#${a.origem.tipo}/${a.origem.id}`}>
                    {ORIGENS[a.origem.tipo]} #{a.origem.id}
                  </a>{" "}
                  · {ARTEFATOS[a.tipo]}
                </>
              }
              titulo={v.titulo}
              lead={`Versão ${v.versao} de ${a.versoes.length} · entregue por ${v.autor.nome} em ${data(v.em)}${v.nota ? ` · ajuste: “${v.nota}”` : ""}`}
            />
            {a.versoes.length > 1 && (
              <nav className="versoes" aria-label="Versões">
                {a.versoes.map((x) => (
                  <a key={x.versao} href={`#artefato/${a.id}/${x.versao}`} aria-current={x.versao === v.versao ? "page" : undefined}>
                    Versão {x.versao}
                  </a>
                ))}
              </nav>
            )}
            <VisorDoArtefato artefato={a} versao={v} />
          </>
        );
      }}
    </ComLeitura>
  );
}

// O conteúdo de uma versão e os arquivos dela. O documento aparece em Markdown; o diagrama,
// desenhado, com as abas do fonte Mermaid e do draw.io.
// `aoGerarPng` avisa quem mostra o visor, como a revisão, que espera o PNG para liberar a entrega.
export function VisorDoArtefato({ artefato, versao, aoGerarPng }: { artefato: ArtefatoVisto; versao: VersaoDoArtefato; aoGerarPng?: () => void }) {
  const md = arquivo(versao, "md")?.texto;
  const [pngPronto, setPngPronto] = useState(arquivo(versao, "png")?.pronto ?? false);
  return (
    <div className="visor">
      {md != null ? (
        <div className="doc">
          <TextoMarkdown texto={md} rebaixar={1} />
        </div>
      ) : (
        <Diagrama
          artefato={artefato.id}
          versao={versao}
          aoGerarPng={() => {
            setPngPronto(true);
            aoGerarPng?.();
          }}
          pngPronto={pngPronto}
        />
      )}
      <Arquivos artefato={artefato.id} versao={versao} pngPronto={pngPronto} />
    </div>
  );
}

type Desenho = { tipo: "desenhando" } | { tipo: "ok"; svg: string } | { tipo: "erro" };
const ABAS = ["Desenho", "Fonte Mermaid", "draw.io"] as const;

function Diagrama({ artefato, versao, pngPronto, aoGerarPng }: { artefato: number; versao: VersaoDoArtefato; pngPronto: boolean; aoGerarPng: () => void }) {
  const mmd = arquivo(versao, "mmd")?.texto ?? "";
  const drawio = arquivo(versao, "drawio");
  const [aba, setAba] = useState<(typeof ABAS)[number]>("Desenho");
  const [desenho, setDesenho] = useState<Desenho>({ tipo: "desenhando" });
  useEffect(() => {
    let viva = true;
    desenhar(mmd).then(
      async (bruto) => {
        if (!viva) return;
        const natural = emTamanhoNatural(bruto);
        setDesenho({ tipo: "ok", svg: natural.svg });
        // O PNG nasce aqui, do mesmo SVG da tela, e fica guardado para baixar e para o Confluence.
        if (pngPronto) return;
        const png = await pngDoSvg(natural);
        const r = await artefatos.enviarPng(artefato, versao.versao, png);
        if (viva && r.tipo === "ok") aoGerarPng();
      },
      () => viva && setDesenho({ tipo: "erro" }),
    );
    return () => {
      viva = false;
    };
    // O desenho depende só do texto Mermaid; o PNG pronto não pede outro desenho.
  }, [mmd, artefato, versao.versao]);
  return (
    <div className="diagrama">
      <div className="abas" role="tablist" aria-label="Formato do diagrama" onKeyDown={setasNasAbas}>
        {ABAS.map((a) => (
          <button key={a} type="button" role="tab" aria-selected={a === aba} tabIndex={a === aba ? 0 : -1} onClick={() => setAba(a)}>
            {a}
          </button>
        ))}
      </div>
      {aba === "Desenho" &&
        (desenho.tipo === "ok" ? (
          <div className="diag" role="img" aria-label={versao.titulo} dangerouslySetInnerHTML={{ __html: desenho.svg }} />
        ) : (
          <div className="diag">
            <p className="hint">{desenho.tipo === "erro" ? "Não foi possível desenhar este diagrama. O fonte está na aba Fonte Mermaid." : "Desenhando…"}</p>
          </div>
        ))}
      {aba === "Fonte Mermaid" && <pre className="fonte">{mmd}</pre>}
      {aba === "draw.io" && (
        <>
          <pre className="fonte">{drawio?.texto}</pre>
          <p className="hint">Arquivo {drawio?.nome}. Abre no draw.io (diagrams.net) para editar.</p>
        </>
      )}
    </div>
  );
}

function Arquivos({ artefato, versao, pngPronto }: { artefato: number; versao: VersaoDoArtefato; pngPronto: boolean }) {
  return (
    <ul className="arquivos" aria-label="Arquivos para baixar">
      {versao.arquivos.map((a) => {
        const pronto = a.formato !== "png" || pngPronto;
        return (
          <li key={a.formato}>
            {pronto ? (
              <a href={urlDoArquivo(artefato, versao.versao, a.formato)} download={a.nome}>
                {a.nome}
              </a>
            ) : (
              <span>{a.nome}</span>
            )}
            <span className="hint">{pronto ? ROTULOS[a.formato] : "gerando a imagem…"}</span>
          </li>
        );
      })}
    </ul>
  );
}

// O artefato que o agente entregou, na versão daquela entrega: numa resposta da conversa ou numa
// fase da execução. Abrir desenha o diagrama e gera o PNG que ainda não existe.
export function ArtefatoEntregueNaTela({ entregue, onde }: { entregue: ArtefatoEntregue; onde: string }) {
  const [leitura] = useLeitura(() => artefatos.ler(entregue.id));
  return (
    <section className="art" aria-label={`${ARTEFATOS[entregue.tipo]}: ${entregue.titulo}`}>
      <p>
        <b>
          {ARTEFATOS[entregue.tipo]} · {entregue.titulo}
        </b>{" "}
        <span className="hint">{onde}</span>
      </p>
      <ComLeitura leitura={leitura}>
        {(a) => {
          const v = a.versoes.find((x) => x.versao === entregue.versao);
          return v ? <VisorDoArtefato artefato={a} versao={v} /> : <p className="hint">Esta versão não existe mais.</p>;
        }}
      </ComLeitura>
      <div className="acoes">
        <a className="b sm" href={`#artefato/${entregue.id}/${entregue.versao}`}>
          Abrir o artefato
        </a>
      </div>
    </section>
  );
}
