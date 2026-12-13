import { Fragment, useState } from "react";
import { api, type Formato, type Modelos, type ModeloEnviado, type ModeloVisto } from "../api";
import {
  Cabecalho,
  Campo,
  CampoSegredo,
  ComLeitura,
  MsgCampo,
  Rodape,
  enviarSegredo,
  idDe,
  ligar,
  segredoDe,
  segredoFicou,
  segredoNoEndereco,
  useAcoes,
  type Leitura,
  type Segredo,
} from "../pecas";

type Modo = "headless" | "gateway";

// O formulário guarda os dois modos; o rádio escolhe qual vai no corpo. "tokenEm" e "chaveEm"
// dizem para qual URL o segredo foi guardado.
type Form = {
  modo: Modo;
  headless: { url_da_ponte: string; token: Segredo; tokenEm: string | null };
  gateway: { url: string; chave: Segredo; chaveEm: string | null; formato: Formato; modelos: Modelos };
};

const NIVEIS = [
  ["rapido", "Rápido", "haiku"],
  ["padrao", "Padrão", "sonnet"],
  ["forte", "Forte", "opus"],
] as const;

const MODOS: [Modo, string, string][] = [
  ["headless", "Claude Code (headless)", "Usa o Claude Code instalado na sua máquina, por uma ponte no host. Nenhuma chave de API fica na plataforma."],
  ["gateway", "Gateway corporativo (LiteLLM)", "Usa o gateway da empresa, com URL, chave e um mapa de modelos."],
];

const FORMATOS: [Formato, string][] = [
  ["anthropic", "Anthropic"],
  ["openai", "OpenAI"],
];

// Cada modo começa do guardado quando o guardado é dele; senão, vazio.
const formDe = (v: ModeloVisto): Form => ({
  modo: v?.modo ?? "headless",
  headless:
    v?.modo === "headless"
      ? { url_da_ponte: v.url_da_ponte, token: segredoDe(v.token_guardado), tokenEm: v.token_guardado ? v.url_da_ponte : null }
      : { url_da_ponte: "", token: segredoDe(false), tokenEm: null },
  gateway:
    v?.modo === "gateway"
      ? { url: v.url, chave: segredoDe(v.chave_guardada), chaveEm: v.chave_guardada ? v.url : null, formato: v.formato, modelos: v.modelos }
      : { url: "", chave: segredoDe(false), chaveEm: null, formato: "anthropic", modelos: { rapido: "", padrao: "", forte: "" } },
});

const enviado = ({ modo, headless: h, gateway: g }: Form): ModeloEnviado =>
  modo === "headless"
    ? { modo, url_da_ponte: h.url_da_ponte, token: enviarSegredo(h.token) }
    : { modo, url: g.url, chave: enviarSegredo(g.chave), formato: g.formato, modelos: g.modelos };

export const rotuloDoModelo = (v: ModeloVisto) =>
  v === null
    ? "Modelo não configurado"
    : v.modo === "headless"
      ? "Claude Code (headless)"
      : `Gateway corporativo (LiteLLM) · ${FORMATOS.find(([f]) => f === v.formato)?.[1]}`;

type Props = { leitura: Leitura<ModeloVisto>; aoSalvar: (v: ModeloVisto) => void; avisar: (t: string) => void };

export function TelaModelo({ leitura, aoSalvar, avisar }: Props) {
  return (
    <>
      <Cabecalho
        eyebrow="Configurações"
        titulo="Modelo"
        lead="Como a plataforma chega ao LLM. Os agentes pedem um nível (rápido, padrão ou forte), e esta tela diz qual modelo atende cada nível."
      />
      <ComLeitura leitura={leitura}>{(v) => <FormModelo visto={v} aoSalvar={aoSalvar} avisar={avisar} />}</ComLeitura>
    </>
  );
}

function FormModelo({ visto, aoSalvar, avisar }: { visto: ModeloVisto } & Omit<Props, "leitura">) {
  const [f, setF] = useState(() => formDe(visto));
  const acoes = useAcoes(api.testarModelo, api.salvarModelo, (v) => {
    setF(formDe(v));
    aoSalvar(v);
    avisar("Configuração salva.");
  });
  const erro = acoes.campos;
  const h = (p: Partial<Form["headless"]>) => setF({ ...f, headless: { ...f.headless, ...p } });
  const g = (p: Partial<Form["gateway"]>) => setF({ ...f, gateway: { ...f.gateway, ...p } });

  return (
    <>
      <div className="op" role="radiogroup" aria-label="Acesso ao modelo">
        {MODOS.map(([modo, titulo, texto]) => (
          <label key={modo}>
            <input
              type="radio"
              name="modo"
              value={modo}
              checked={f.modo === modo}
              onChange={() => setF({ ...f, modo })}
              aria-labelledby={`modo-${modo}`}
              aria-describedby={`modo-${modo}-texto`}
            />
            <b id={`modo-${modo}`}>{titulo}</b>
            <small id={`modo-${modo}-texto`}>{texto}</small>
          </label>
        ))}
      </div>
      <form
        className="form"
        style={{ marginTop: 28 }}
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          void acoes.salvar(enviado(f));
        }}
      >
        {f.modo === "headless" ? (
          <>
            <Campo
              campo="url_da_ponte"
              rotulo="URL da ponte"
              dica="Endereço do host visto de dentro do contêiner. No Podman da WSL, use o IP do Windows, por exemplo http://192.168.80.1:8765."
              erro={erro.url_da_ponte}
            >
              {(l) => (
                <input
                  id="url_da_ponte"
                  type="url"
                  aria-label="URL da ponte"
                  placeholder="http://host.docker.internal:8765"
                  value={f.headless.url_da_ponte}
                  onChange={(e) =>
                    h({ url_da_ponte: e.target.value, token: segredoNoEndereco(f.headless.token, e.target.value, f.headless.tokenEm) })
                  }
                  {...l}
                />
              )}
            </Campo>
            <Campo
              campo="token"
              rotulo="Token da ponte"
              dica={
                segredoFicou(f.headless.token, f.headless.tokenEm)
                  ? "A URL mudou. Cole o token de novo: o guardado só vai para a URL antiga."
                  : "A ponte imprime o token toda vez que sobe."
              }
              erro={erro.token}
            >
              {(l) => <CampoSegredo campo="token" rotulo="Token da ponte" valor={f.headless.token} mudar={(token) => h({ token })} ligacao={l} />}
            </Campo>
            <Campo campo="niveis" rotulo="Níveis" dica="O Claude Code escolhe o modelo pelo nome do nível.">
              {() => (
                <div className="mapa">
                  {NIVEIS.map(([k, nome, claude]) => (
                    <Fragment key={k}>
                      <b>{nome}</b>
                      <span>{claude}</span>
                    </Fragment>
                  ))}
                </div>
              )}
            </Campo>
          </>
        ) : (
          <>
            <Campo campo="url" rotulo="URL do gateway" erro={erro.url}>
              {(l) => (
                <input
                  id="url"
                  type="url"
                  aria-label="URL do gateway"
                  value={f.gateway.url}
                  onChange={(e) => g({ url: e.target.value, chave: segredoNoEndereco(f.gateway.chave, e.target.value, f.gateway.chaveEm) })}
                  {...l}
                />
              )}
            </Campo>
            <Campo
              campo="chave"
              rotulo="Chave"
              dica={
                segredoFicou(f.gateway.chave, f.gateway.chaveEm)
                  ? "A URL mudou. Informe a chave de novo: a guardada só vai para a URL antiga."
                  : "A chave virtual que o time de plataforma liberou para você."
              }
              erro={erro.chave}
            >
              {(l) => <CampoSegredo campo="chave" rotulo="Chave" valor={f.gateway.chave} mudar={(chave) => g({ chave })} ligacao={l} />}
            </Campo>
            <Campo campo="formato" rotulo="Formato" dica="O formato de API que o gateway expõe." erro={erro.formato}>
              {(l) => (
                <div className="seg" role="radiogroup" aria-label="Formato da API" {...l}>
                  {FORMATOS.map(([formato, nome]) => (
                    <label key={formato}>
                      <input type="radio" name="formato" value={formato} checked={f.gateway.formato === formato} onChange={() => g({ formato })} />
                      {nome}
                    </label>
                  ))}
                </div>
              )}
            </Campo>
            <Campo campo="modelos" rotulo="Mapa de modelos" dica="O nome de cada nível no gateway.">
              {() => (
                <div className="mapa">
                  {NIVEIS.map(([k, nome]) => {
                    const campo = `modelos.${k}`;
                    return (
                      <Fragment key={k}>
                        <label htmlFor={idDe(campo)}>
                          <b>{nome}</b>
                        </label>
                        <input
                          id={idDe(campo)}
                          type="text"
                          value={f.gateway.modelos[k]}
                          onChange={(e) => g({ modelos: { ...f.gateway.modelos, [k]: e.target.value } })}
                          {...ligar(campo, erro[campo], false)}
                        />
                        <MsgCampo campo={campo} erro={erro[campo]} />
                      </Fragment>
                    );
                  })}
                </div>
              )}
            </Campo>
          </>
        )}
        <Rodape acoes={acoes} aoTestar={() => void acoes.testar(enviado(f))} />
      </form>
    </>
  );
}
