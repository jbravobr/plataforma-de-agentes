// A diferença entre duas versões de um texto, palavra a palavra, como no protótipo.

export type Trecho = { tipo: "igual" | "saiu" | "entrou"; texto: string };

// Acima disso a tabela da maior subsequência comum pesa demais; o texto inteiro troca.
const LIMITE = 4_000_000;

export function diferenca(antes: string, depois: string): Trecho[] {
  const x = antes.split(/(\s+)/);
  const y = depois.split(/(\s+)/);
  const n = x.length;
  const m = y.length;
  if (n * m > LIMITE) return juntar([{ tipo: "saiu", texto: antes }, { tipo: "entrou", texto: depois }]);
  const L = Array.from({ length: n + 1 }, () => new Uint32Array(m + 1));
  for (let i = n - 1; i >= 0; i--)
    for (let j = m - 1; j >= 0; j--) L[i][j] = x[i] === y[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const trechos: Trecho[] = [];
  let i = 0;
  let j = 0;
  while (i < n && j < m) {
    if (x[i] === y[j]) {
      trechos.push({ tipo: "igual", texto: x[i++] });
      j++;
    } else if (L[i + 1][j] >= L[i][j + 1]) trechos.push({ tipo: "saiu", texto: x[i++] });
    else trechos.push({ tipo: "entrou", texto: y[j++] });
  }
  while (i < n) trechos.push({ tipo: "saiu", texto: x[i++] });
  while (j < m) trechos.push({ tipo: "entrou", texto: y[j++] });
  return juntar(trechos);
}

// Trechos vizinhos do mesmo tipo viram um só, e os vazios somem.
function juntar(trechos: Trecho[]): Trecho[] {
  const juntos: Trecho[] = [];
  for (const t of trechos) {
    if (!t.texto) continue;
    const ultimo = juntos.at(-1);
    if (ultimo?.tipo === t.tipo) ultimo.texto += t.texto;
    else juntos.push({ ...t });
  }
  return juntos;
}
