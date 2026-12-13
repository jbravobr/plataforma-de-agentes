import { useEffect, useRef, useState, type ReactNode } from "react";
import { semResposta, type Resposta, type ResultadoDoTeste } from "./api";

export type Problema = Exclude<Resposta<unknown>, { tipo: "ok" }>;
export type Leitura<T> = { tipo: "carregando" } | Resposta<T>;

export const mensagem = (p: Problema) => (p.tipo === "invalido" ? p.erro.erro : semResposta(p.status));

export function Cabecalho({ eyebrow, titulo, lead }: { eyebrow: string; titulo: string; lead?: string }) {
  return (
    <header className="cab">
      <p className="eyebrow">{eyebrow}</p>
      <h1>{titulo}</h1>
      {lead && <p className="lead">{lead}</p>}
    </header>
  );
}

// Mostra a leitura inicial de uma tela: carregando, falha ou o conteúdo.
export function ComLeitura<T>({ leitura, children }: { leitura: Leitura<T>; children: (v: T) => ReactNode }) {
  if (leitura.tipo === "carregando") return <p>Carregando…</p>;
  if (leitura.tipo === "ok") return children(leitura.corpo);
  return (
    <div className="erro" role="alert">
      {mensagem(leitura)}
    </div>
  );
}

// Atributos que ligam um controle à dica e ao erro do campo.
export type Ligacao = { "aria-describedby"?: string; "aria-invalid"?: true };

export const idDe = (campo: string) => campo.replaceAll(".", "-");

export function ligar(campo: string, erro: string | undefined, comDica: boolean): Ligacao {
  const id = idDe(campo);
  const ids = [comDica && `${id}-dica`, erro && `${id}-erro`].filter(Boolean).join(" ");
  return { "aria-describedby": ids || undefined, "aria-invalid": erro ? true : undefined };
}

export function MsgCampo({ campo, erro }: { campo: string; erro: string | undefined }) {
  return erro ? (
    <p className="msg-campo" id={`${idDe(campo)}-erro`}>
      {erro}
    </p>
  ) : null;
}

type PropsCampo = { campo: string; rotulo: string; dica?: string; erro?: string; children: (l: Ligacao) => ReactNode };

export function Campo({ campo, rotulo, dica, erro, children }: PropsCampo) {
  return (
    <div className="campo">
      <div className="rot">
        {rotulo}
        {dica && (
          <span className="hint" id={`${idDe(campo)}-dica`}>
            {dica}
          </span>
        )}
      </div>
      <div className="ctl">
        {children(ligar(campo, erro, !!dica))}
        <MsgCampo campo={campo} erro={erro} />
      </div>
    </div>
  );
}

// Um segredo guardado nunca volta da API. "guardado" envia null (manter);
// "digitado" envia o texto. "temGuardado" diz se há um para onde voltar.
export type Segredo = { tipo: "guardado" } | { tipo: "digitado"; valor: string; temGuardado: boolean };

export const segredoDe = (guardado: boolean): Segredo =>
  guardado ? { tipo: "guardado" } : { tipo: "digitado", valor: "", temGuardado: false };

export const enviarSegredo = (s: Segredo) => (s.tipo === "guardado" ? null : s.valor);

const semBarra = (u: string) => u.trim().replace(/\/+$/, "");

// O segredo guardado só vai para o endereço em que foi guardado, como na API. Com outro
// endereço, o campo pede o segredo de novo e não oferece manter o guardado; de volta ao
// endereço antigo, oferece de novo.
export const segredoNoEndereco = (s: Segredo, endereco: string, guardadoEm: string | null): Segredo => {
  const mesmo = guardadoEm !== null && semBarra(endereco) === semBarra(guardadoEm);
  if (s.tipo === "guardado") return mesmo ? s : { tipo: "digitado", valor: "", temGuardado: false };
  return { ...s, temGuardado: mesmo };
};

// O endereço mudou e o segredo guardado ficou para trás.
export const segredoFicou = (s: Segredo, guardadoEm: string | null) => guardadoEm !== null && s.tipo === "digitado" && !s.temGuardado;

type PropsSegredo = { campo: string; rotulo: string; valor: Segredo; mudar: (s: Segredo) => void; ligacao: Ligacao };

export function CampoSegredo({ campo, rotulo, valor, mudar, ligacao }: PropsSegredo) {
  const [visivel, setVisivel] = useState(false);
  const entrada = useRef<HTMLInputElement>(null);
  const trocar = useRef<HTMLButtonElement>(null);
  const focar = useRef(false);
  useEffect(() => {
    if (!focar.current) return;
    focar.current = false;
    (valor.tipo === "guardado" ? trocar : entrada).current?.focus();
  }, [valor.tipo]);
  const ir = (s: Segredo) => {
    focar.current = true;
    setVisivel(false);
    mudar(s);
  };

  if (valor.tipo === "guardado")
    return (
      <div className="olho">
        <span className="guardado">Guardado</span>
        <button ref={trocar} type="button" className="b lin sm" onClick={() => ir({ tipo: "digitado", valor: "", temGuardado: true })}>
          Trocar
        </button>
      </div>
    );
  return (
    <div className="olho">
      <input
        ref={entrada}
        id={idDe(campo)}
        type={visivel ? "text" : "password"}
        aria-label={rotulo}
        aria-required={!valor.temGuardado}
        autoComplete="off"
        value={valor.valor}
        onChange={(e) => mudar({ ...valor, valor: e.target.value })}
        {...ligacao}
      />
      <button type="button" className="b lin sm" aria-pressed={visivel} onClick={() => setVisivel(!visivel)}>
        {visivel ? "Esconder" : "Mostrar"}
      </button>
      {valor.temGuardado && (
        <button type="button" className="b txt" onClick={() => ir({ tipo: "guardado" })}>
          Manter o guardado
        </button>
      )}
    </div>
  );
}

type EstadoAcoes = { ocupado: "testando" | "salvando" | null; teste: ResultadoDoTeste | null; problema: Problema | null };

// Testar e salvar de um formulário de configuração. Os dois usam o mesmo corpo.
export function useAcoes<E, V>(
  testar: (c: E) => Promise<Resposta<ResultadoDoTeste>>,
  salvar: (c: E) => Promise<Resposta<V>>,
  aoSalvar: (v: V) => void,
) {
  const [estado, setEstado] = useState<EstadoAcoes>({ ocupado: null, teste: null, problema: null });
  return {
    ...estado,
    campos: estado.problema?.tipo === "invalido" ? estado.problema.erro.campos : {},
    async testar(c: E) {
      setEstado({ ocupado: "testando", teste: null, problema: null });
      const r = await testar(c);
      setEstado(r.tipo === "ok" ? { ocupado: null, teste: r.corpo, problema: null } : { ocupado: null, teste: null, problema: r });
    },
    async salvar(c: E) {
      setEstado((e) => ({ ...e, ocupado: "salvando", problema: null }));
      const r = await salvar(c);
      if (r.tipo === "ok") aoSalvar(r.corpo);
      setEstado((e) => ({ ...e, ocupado: null, problema: r.tipo === "ok" ? null : r }));
    },
  };
}

// Erro geral acima dos botões, os dois botões e o resultado do teste abaixo.
export function Rodape({ acoes, aoTestar }: { acoes: EstadoAcoes; aoTestar: () => void }) {
  const { ocupado, teste, problema } = acoes;
  return (
    <>
      {problema && (
        <div className="erro" role="alert" style={{ marginTop: 20 }}>
          {mensagem(problema)}
        </div>
      )}
      <div className="acoes" style={{ paddingTop: 20 }}>
        <button type="button" className="b" disabled={ocupado !== null} onClick={aoTestar}>
          Testar conexão
        </button>
        <button type="submit" className="b red" disabled={ocupado !== null}>
          Salvar
        </button>
      </div>
      <div style={{ marginTop: 16 }}>
        {ocupado === "testando" ? (
          <p>
            <span className="tag dot">Testando a conexão</span>
          </p>
        ) : (
          teste && (
            <div className={teste.ok ? "ok" : "erro"} role="status" data-estado={teste.ok ? "ok" : "falha"}>
              <p>
                <b>{teste.titulo}</b>
              </p>
              {teste.linhas.map((l, i) => (
                <p className="linha" key={i}>
                  {l}
                </p>
              ))}
            </div>
          )
        )}
      </div>
    </>
  );
}
