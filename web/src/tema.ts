const CHAVE = "tema";

export const TEMAS = { light: "Claro", dark: "Escuro", sistema: "Sistema" } as const;
export type Tema = keyof typeof TEMAS;

export function temaEscolhido(): Tema {
  const t = document.documentElement.dataset.theme;
  return t === "light" || t === "dark" ? t : "sistema";
}

export function escolherTema(t: Tema) {
  if (t === "sistema") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = t;
  try {
    localStorage.setItem(CHAVE, t);
  } catch {}
}
