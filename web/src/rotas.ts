import { useEffect, useSyncExternalStore } from "react";

// Registro das telas. A ordem define o menu; "unidade" marca as telas que ainda não chegaram.
export const ROTAS = {
  inicio: { grupo: "Trabalhar", nome: "Início", unidade: "U5" },
  conversa: { grupo: "Trabalhar", nome: "Conversa", unidade: "U3" },
  execucoes: { grupo: "Trabalhar", nome: "Execuções", unidade: "U5" },
  agentes: { grupo: "Construir", nome: "Agentes", unidade: "U2" },
  skills: { grupo: "Construir", nome: "Skills", unidade: "U2" },
  workflows: { grupo: "Construir", nome: "Workflows", unidade: "U5" },
  mandates: { grupo: "Construir", nome: "Mandates", unidade: "U2" },
  "configuracoes-modelo": { grupo: "Configurações", nome: "Modelo", unidade: null },
  "configuracoes-atlassian": { grupo: "Configurações", nome: "Atlassian", unidade: null },
  pacotes: { grupo: "Configurações", nome: "Pacotes", unidade: "U2" },
} as const;

export type Rota = keyof typeof ROTAS;

const eRota = (r: string): r is Rota => Object.hasOwn(ROTAS, r);

const assinar = (aviso: () => void) => {
  addEventListener("hashchange", aviso);
  return () => removeEventListener("hashchange", aviso);
};

// A rota vem do hash. Sem hash ou com hash desconhecido, a URL passa a #inicio.
export function useRota(): Rota {
  const pedida = useSyncExternalStore(assinar, () => location.hash.slice(1));
  const valida = eRota(pedida);
  useEffect(() => {
    if (!valida) location.replace("#inicio");
  }, [valida]);
  return valida ? pedida : "inicio";
}
