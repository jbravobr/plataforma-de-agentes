import { useEffect, useState } from "react";
import { api, type AtlassianEnviado, type AtlassianVisto } from "../api";
import {
  Cabecalho,
  Campo,
  CampoSegredo,
  ComLeitura,
  Rodape,
  enviarSegredo,
  segredoDe,
  segredoFicou,
  segredoNoEndereco,
  useAcoes,
  type Leitura,
  type Segredo,
} from "../pecas";

// "tokenEm" é o nome do site para o qual o token foi guardado.
type Form = { site: string; email: string; token: Segredo; tokenEm: string | null };

// "empresa", "empresa.atlassian.net" ou "https://empresa.atlassian.net/wiki/..." viram "empresa".
// Outro texto volta como veio, sem espaços nas pontas, e a API diz se não serve.
export const nomeDoSite = (s: string) => /^\s*(?:https?:\/\/)?([^./\s]+)\.atlassian\.net(?:[/?#:]\S*)?\s*$/i.exec(s)?.[1] ?? s.trim();

const formDe = (v: AtlassianVisto): Form => ({
  site: v ? nomeDoSite(v.site) : "",
  email: v?.email ?? "",
  token: segredoDe(v?.token_guardado ?? false),
  tokenEm: v?.token_guardado ? nomeDoSite(v.site).toLowerCase() : null,
});

const enviado = (f: Form): AtlassianEnviado => {
  const nome = nomeDoSite(f.site);
  return { site: nome ? `https://${nome}.atlassian.net` : "", email: f.email, token: enviarSegredo(f.token) };
};

export function TelaAtlassian({ avisar }: { avisar: (t: string) => void }) {
  const [leitura, setLeitura] = useState<Leitura<AtlassianVisto>>({ tipo: "carregando" });
  useEffect(() => {
    let viva = true;
    void api.lerAtlassian().then((r) => viva && setLeitura(r));
    return () => {
      viva = false;
    };
  }, []);
  return (
    <>
      <Cabecalho
        eyebrow="Configurações"
        titulo="Atlassian Cloud"
        lead="A plataforma lê cards do Jira e páginas do Confluence, comenta nos cards e publica páginas com anexos. Tudo com a sua conta."
      />
      <ComLeitura leitura={leitura}>{(v) => <FormAtlassian visto={v} avisar={avisar} />}</ComLeitura>
    </>
  );
}

function FormAtlassian({ visto, avisar }: { visto: AtlassianVisto; avisar: (t: string) => void }) {
  const [f, setF] = useState(() => formDe(visto));
  const acoes = useAcoes(api.testarAtlassian, api.salvarAtlassian, (v) => {
    setF(formDe(v));
    avisar("Configuração salva.");
  });
  const erro = acoes.campos;
  return (
    <form
      className="form"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        void acoes.salvar(enviado(f));
      }}
    >
      <Campo campo="site" rotulo="Site" dica="O endereço do Jira e do Confluence da empresa." erro={erro.site}>
        {(l) => (
          <div className="suf">
            <input
              id="site"
              type="text"
              aria-label="Site"
              placeholder="empresa"
              value={f.site}
              onChange={(e) =>
                setF({ ...f, site: e.target.value, token: segredoNoEndereco(f.token, nomeDoSite(e.target.value).toLowerCase(), f.tokenEm) })
              }
              onBlur={() => setF({ ...f, site: nomeDoSite(f.site) })}
              {...l}
            />
            <span>.atlassian.net</span>
          </div>
        )}
      </Campo>
      <Campo campo="email" rotulo="E-mail" dica="O e-mail da sua conta Atlassian." erro={erro.email}>
        {(l) => <input id="email" type="email" aria-label="E-mail" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} {...l} />}
      </Campo>
      <Campo
        campo="token"
        rotulo="API token"
        dica={
          segredoFicou(f.token, f.tokenEm)
            ? "O site mudou. Cole o API token de novo: o guardado só vai para o site antigo."
            : "Crie em id.atlassian.com, em Segurança, Tokens de API."
        }
        erro={erro.token}
      >
        {(l) => <CampoSegredo campo="token" rotulo="API token" valor={f.token} mudar={(token) => setF({ ...f, token })} ligacao={l} />}
      </Campo>
      <Rodape acoes={acoes} aoTestar={() => void acoes.testar(enviado(f))} />
    </form>
  );
}
