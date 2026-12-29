/**
 * The only way the app gets a number.
 *
 * Every figure on screen comes from a file in /queries, which asks the semantic model for a measure.
 * The app never adds, averages or compares race figures itself, so it can't disagree with Power BI.
 * tools/dax_check.py runs these same files against the lakehouse.
 */
import { useMemo } from "react";
import { useSemanticModelQuery } from "@/hooks/use-semantic-model-query";

const files = import.meta.glob("../../queries/*.dax", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
const text = Object.fromEntries(Object.entries(files).map(([path, body]) => [path.split("/").pop()!.replace(".dax", ""), body]));

export type Value = string | number | boolean | null;
export type Row = Record<string, Value>;

export interface WhatIf { pitLoss: number | null; wear: number | null }

/** Fill in a query. Only whole numbers are ever inserted, so nothing a user types can become DAX. */
export function build(name: string, values: Record<string, number> = {}, whatIf?: WhatIf): string {
    let query = text[name];
    if (!query) throw new Error(`Unknown query: ${name}`);
    for (const [key, value] of Object.entries(values)) {
        if (!Number.isInteger(value)) throw new Error(`${key} must be a whole number`);
        query = query.replaceAll(`{{${key}}}`, String(value));
    }
    let extra = "";
    // The model takes tenths of a second and thousandths of wear, because decimals can miss a filter.
    if (whatIf?.pitLoss != null) extra += `,\n    TREATAS ( { ${Math.round(whatIf.pitLoss * 10)} }, 'What-if pit loss'[Tenths] )`;
    if (whatIf?.wear != null) extra += `,\n    TREATAS ( { ${Math.round(whatIf.wear * 1000)} }, 'What-if wear'[Thousandths] )`;
    return query.replaceAll("{{WHAT_IF}}", extra);
}

/** Rows as objects. "Race[Season]" and "[Calls made]" become "Season" and "Calls made". */
export function toRows(table: { columns: readonly { name: string }[]; rows: readonly (readonly unknown[])[] }): Row[] {
    const names = table.columns.map((c) => /\[(.+)\]$/.exec(c.name)?.[1] ?? c.name);
    return table.rows.map((r) => Object.fromEntries(names.map((n, i) => [n, (r[i] ?? null) as Value])));
}

export interface Loaded { rows: Row[]; loading: boolean; error?: string; retry: () => void }

/** Ask a question. Pass null to wait, for example until a race has been picked. */
export function useRows(query: string | null): Loaded {
    const { data, isLoading, error, refetch } = useSemanticModelQuery({ connection: "raceModel", query: query ?? "" });
    const rows = useMemo(() => (data?.status === "success" ? toRows(data.table) : []), [data]);
    return { rows, loading: Boolean(query) && !error && (isLoading || !data), error: error?.message, retry: () => void refetch() };
}

export const raceName = (r: Row): string => `${r.Circuit} ${r.Season}`;
export const num = (v: Value | undefined): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
export const fixed = (v: Value | undefined, digits: number): string => (num(v) == null ? "–" : num(v)!.toFixed(digits));
export const percent = (v: Value | undefined, digits = 0): string => (num(v) == null ? "–" : `${(num(v)! * 100).toFixed(digits)}%`);
export const signed = (v: Value | undefined, digits: number): string => (num(v) == null ? "–" : `${num(v)! > 0 ? "+" : ""}${num(v)!.toFixed(digits)}`);
export const day = (v: Value | undefined): string =>
    v == null ? "–" : new Date(String(v)).toLocaleDateString("en-CA", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
