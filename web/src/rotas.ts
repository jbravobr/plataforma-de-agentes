import { useEffect, useSyncExternalStore } from "react";

// Registro das telas. A ordem define o menu.
export const ROTAS = {
  inicio: { grupo: "Trabalhar", nome: "Início" },
  conversa: { grupo: "Trabalhar", nome: "Conversa" },
  artefato: { grupo: "Trabalhar", nome: "Artefato" },
  execucoes: { grupo: "Trabalhar", nome: "Execuções" },
  execucao: { grupo: "Trabalhar", nome: "Execução" },
  revisao: { grupo: "Trabalhar", nome: "Revisão" },
  agentes: { grupo: "Construir", nome: "Agentes" },
  agente: { grupo: "Construir", nome: "Agente" },
  skills: { grupo: "Construir", nome: "Skills" },
  workflows: { grupo: "Construir", nome: "Workflows" },
  workflow: { grupo: "Construir", nome: "Workflow" },
  mandates: { grupo: "Construir", nome: "Mandates" },
  "configuracoes-modelo": { grupo: "Configurações", nome: "Modelo" },
  "configuracoes-atlassian": { grupo: "Configurações", nome: "Atlassian" },
  pacotes: { grupo: "Configurações", nome: "Pacotes" },
} as const;

export type Rota = keyof typeof ROTAS;

// Telas que não aparecem no menu: o menu marca a tela de onde elas saem.
export const DENTRO: Partial<Record<Rota, Rota>> = {
  agente: "agentes",
  artefato: "conversa",
  workflow: "workflows",
  execucao: "execucoes",
  revisao: "execucoes",
};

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
