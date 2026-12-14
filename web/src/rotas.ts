import { useEffect, useSyncExternalStore } from "react";

// Registro das telas. A ordem define o menu; "unidade" marca as telas que ainda não chegaram.
export const ROTAS = {
  inicio: { grupo: "Trabalhar", nome: "Início", unidade: "U5" },
  conversa: { grupo: "Trabalhar", nome: "Conversa", unidade: null },
  artefato: { grupo: "Trabalhar", nome: "Artefato", unidade: null },
  execucoes: { grupo: "Trabalhar", nome: "Execuções", unidade: "U5" },
  agentes: { grupo: "Construir", nome: "Agentes", unidade: null },
  agente: { grupo: "Construir", nome: "Agente", unidade: null },
  skills: { grupo: "Construir", nome: "Skills", unidade: null },
  workflows: { grupo: "Construir", nome: "Workflows", unidade: "U5" },
  mandates: { grupo: "Construir", nome: "Mandates", unidade: null },
  "configuracoes-modelo": { grupo: "Configurações", nome: "Modelo", unidade: null },
  "configuracoes-atlassian": { grupo: "Configurações", nome: "Atlassian", unidade: null },
  pacotes: { grupo: "Configurações", nome: "Pacotes", unidade: null },
} as const;

export type Rota = keyof typeof ROTAS;

// Telas que não aparecem no menu: o menu marca a tela de onde elas saem.
export const DENTRO: Partial<Record<Rota, Rota>> = { agente: "agentes", artefato: "conversa" };

const eRota = (r: string): r is Rota => Object.hasOwn(ROTAS, r);

const assinar = (aviso: () => void) => {
  addEventListener("hashchange", aviso);
  return () => removeEventListener("hashchange", aviso);
};

// A rota vem do hash, com um parâmetro opcional depois da barra: #agente/3.
// Sem hash ou com hash desconhecido, a URL passa a #inicio.
export function useRota(): { rota: Rota; param: string } {
  const pedida = useSyncExternalStore(assinar, () => location.hash.slice(1));
  const [nome, ...resto] = pedida.split("/");
  const valida = eRota(nome);
  useEffect(() => {
    if (!valida) location.replace("#inicio");
  }, [valida]);
  return valida ? { rota: nome, param: resto.join("/") } : { rota: "inicio", param: "" };
}
