import type { Row } from "@/lib/queries";

export interface Stint { tyre: string; from: number; to: number }

/**
 * Split one driver's laps into runs on the same set of tyres. This only finds where a set begins and ends, so it can be
 * drawn. The number of stops shown beside it comes from the model.
 */
export function stints(laps: Row[]): Stint[] {
    const out: Stint[] = [];
    let changed = true; // the first lap always opens a run
    for (const r of [...laps].sort((a, b) => (a.Lap as number) - (b.Lap as number))) {
        const lap = r.Lap as number, tyre = String(r.Tyre ?? "Unknown"), run = out.at(-1);
        // A new set can be the same kind of tyre, so the stop itself decides, not only a change of name.
        if (changed || run?.tyre !== tyre) out.push({ tyre, from: lap, to: lap });
        else run.to = lap;
        changed = r["Tyre change"] === 1;
    }
    return out;
}

/** The laps that ended with a tyre change. */
export const stopLaps = (laps: Row[]): number[] => laps.filter((r) => r["Tyre change"] === 1).map((r) => r.Lap as number).sort((a, b) => a - b);

/** "18", "18 and 40", "12, 30 and 45". */
export const listed = (n: number[]): string => (n.length < 2 ? n.join("") : `${n.slice(0, -1).join(", ")} and ${n.at(-1)}`);
