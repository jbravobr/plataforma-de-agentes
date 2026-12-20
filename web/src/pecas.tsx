import { useCallback, useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { semResposta, type Resposta, type ResultadoDoTeste } from "./api";

export type Problema = Exclude<Resposta<unknown>, { tipo: "ok" }>;
export type Leitura<T> = { tipo: "carregando" } | Resposta<T>;

export const mensagem = (p: Problema) => (p.tipo === "invalido" ? p.erro.erro : p.tipo === "recusado" ? p.erro : semResposta(p.status));

type PropsCabecalho = { eyebrow?: ReactNode; titulo: string; lead?: ReactNode; acoes?: ReactNode };

export function Cabecalho({ eyebrow, titulo, lead, acoes }: PropsCabecalho) {
  return (
    <header className="cab">
      {eyebrow && <p className="eyebrow">{eyebrow}</p>}
      <h1>{titulo}</h1>
      {lead && <p className="lead">{lead}</p>}
      {acoes && <div className="acoes">{acoes}</div>}
    </header>
  );
}

// Lê uma vez ao montar. "recarregar" lê de novo e devolve a leitura nova.
export function useLeitura<T>(ler: () => Promise<Resposta<T>>) {
  const [leitura, setLeitura] = useState<Leitura<T>>({ tipo: "carregando" });
  const lerAgora = useRef(ler);
  const recarregar = useCallback(async () => {
    const r = await lerAgora.current();
    setLeitura(r);
    return r;
  }, []);
  useEffect(() => {
    let viva = true;
    void lerAgora.current().then((r) => viva && setLeitura(r));
    return () => {
      viva = false;
    };
  }, []);
  return [leitura, recarregar] as const;
}

export function setasNasAbas(e: KeyboardEvent<HTMLElement>) {
  const abas = [...e.currentTarget.querySelectorAll<HTMLElement>("[role=tab]")];
  const i = abas.indexOf(document.activeElement as HTMLElement);
  const destino = { ArrowDown: i + 1, ArrowRight: i + 1, ArrowUp: i - 1, ArrowLeft: i - 1, Home: 0, End: -1 }[e.key];
  if (i < 0 || destino === undefined) return;
  e.preventDefault();
  const aba = abas.at(destino % abas.length)!;
  aba.focus();
  aba.click();
}

// Os campos com erro de uma resposta 422; vazio para os outros desfechos.
export const camposDe = (p: Problema | null): Record<string, string> => (p?.tipo === "invalido" ? p.erro.campos : {});

// O erro de um campo ou do primeiro item dele (fontes.confluence.0 conta para fontes.confluence).
export const erroDe = (campos: Record<string, string>, campo: string) =>
  campos[campo] ?? Object.entries(campos).find(([k]) => k.startsWith(`${campo}.`))?.[1];

// Excluir com confirmação na própria página. "excluir" devolve o problema, ou null quando deu certo.
export function Excluir({ pergunta, excluir }: { pergunta: string; excluir: () => Promise<Problema | null> }) {
  const [estado, setEstado] = useState<"fechado" | "perguntando" | "excluindo">("fechado");
  const [problema, setProblema] = useState<Problema | null>(null);
  const cancelar = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (estado === "perguntando") cancelar.current?.focus();
  }, [estado]);
  if (estado === "fechado")
    return (
      <button type="button" className="b txt" onClick={() => setEstado("perguntando")}>
        Excluir
      </button>
    );
  return (
    <div className="alerta falha confirmar" role="group" aria-label="Confirmar exclusão">
      <p>{pergunta}</p>
      {problema && (
        <div className="erro" role="alert">
          {mensagem(problema)}
        </div>
      )}
      <div className="acoes">
        <button
          type="button"
          className="b perigo"
          disabled={estado === "excluindo"}
          onClick={async () => {
            setEstado("excluindo");
            const p = await excluir();
            setProblema(p);
            setEstado(p ? "perguntando" : "fechado");
          }}
        >
          Sim, excluir
        </button>
        <button
          ref={cancelar}
          type="button"
          className="b"
          onClick={() => {
            setProblema(null);
            setEstado("fechado");
          }}
        >
          Cancelar
        </button>
      </div>
    </div>
  );
}

export const plural = (n: number, um: string, varios: string) => `${n} ${n === 1 ? um : varios}`;
export const data = (iso: string) => new Date(iso).toLocaleDateString("pt-BR");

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

// O campo com o rótulo em cima, como nos formulários de cadastro do protótipo.
export function CampoEmPilha({ campo, rotulo, dica, erro, children }: PropsCampo) {
  const id = idDe(campo);
  return (
    <div className="f">
      <div className="rotulo">
        <label htmlFor={id}>{rotulo}</label>
        {dica && (
          <span className="hint" id={`${id}-dica`}>
            {dica}
          </span>
        )}
      </div>
      {children(ligar(campo, erro, !!dica))}
      <MsgCampo campo={campo} erro={erro} />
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
        <button ref={trocar} type="button" className="b sm" onClick={() => ir({ tipo: "digitado", valor: "", temGuardado: true })}>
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
      <button type="button" className="b sm" aria-pressed={visivel} onClick={() => setVisivel(!visivel)}>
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
        <button type="submit" className="b pri" disabled={ocupado !== null}>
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
