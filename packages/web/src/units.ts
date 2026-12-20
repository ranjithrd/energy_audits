import { useEffect, useState } from "react";
import { api } from "./api";

let cache: Promise<Record<string, Record<string, string>>> | null = null;

/** Input units per calculator, fetched once per page load. */
export function useCalculatorUnits(): Record<string, Record<string, string>> {
  const [units, setUnits] = useState<Record<string, Record<string, string>>>({});
  useEffect(() => {
    cache ??= api.calculatorUnits().catch(() => ({}));
    cache.then(setUnits);
  }, []);
  return units;
}
