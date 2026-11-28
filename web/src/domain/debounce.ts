import { useEffect, useState } from "react";

/** O valor depois de `ms` sem mudar: enquanto a pessoa digita, fica o último valor parado. */
export function useDebounced<T>(value: T, ms: number): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), ms);
    return () => clearTimeout(timer);
  }, [value, ms]);
  return settled;
}
