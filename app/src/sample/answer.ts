/** Answers the app's queries from simulated races. Development and tests only; it is not part of a deployment. */
import type { SemanticModelQueryResult } from "@microsoft/rayfin-connector-fabric-semanticmodel";
import { build, type Row } from "@/lib/queries";
import data from "./sample.json";

const all = data as unknown as Record<string, Row[]>;
const after = (query: string, column: string) => { const m = new RegExp(`\\{ (\\d+) \\}, ${column.replace(/[[\]]/g, "\\$&")}`).exec(query); return m ? Number(m[1]) : undefined; };

function extra(d: Row, pit: number, wear: number | null): Row {
    const n = (k: string) => d[k] as number, saved = n("age_laps_saved");
    const low = (pit - (n("pit_loss_s") - n("pit_loss_low_s"))) / saved, high = (pit + (n("pit_loss_high_s") - n("pit_loss_s"))) / saved;
    const call = wear == null ? "No dry wear measured" : wear > high ? "Pays off" : wear < low ? "Does not pay off" : "Too close to call";
    return { "Race key": d.race_key, Race: d.race, Circuit: d.circuit, "Race date": d.race_date, "Pit loss used": pit, "Circuit pit loss": n("pit_loss_s"), "Wear used": wear, "Measured wear": d.measured_wear_s,
        "Break-even wear": pit / saved, "Break-even low": low, "Break-even high": high, "Net gain": wear == null ? null : wear * saved - pit, Call: call, "Typical stops": d.typical_stops };
}

function rowsFor(query: string): Row[] {
    const race = after(query, "Race[Race key]"), season = after(query, "Race[Season]");
    if (query.includes('"Circuit pit loss"')) {
        const from = after(query, "'Break-even'[From stops]"), pit = after(query, "'What-if pit loss'[Tenths]"), wear = after(query, "'What-if wear'[Thousandths]");
        return all.break_even.filter((d) => d.race_key === race && d.from_stops === from)
            .map((d) => extra(d, pit == null ? (d.pit_loss_s as number) : pit / 10, wear == null ? (d.measured_wear_s as number | null) : wear / 1000));
    }
    for (const name of ["teams", "team_races"]) if (season != null && query === build(name, { SEASON: season })) return all[`${name}:${season}`] ?? [];
    if (season != null) return all.break_even.filter((d) => d.season === season && d.from_stops === 1).map((d) => extra(d, d.pit_loss_s as number, d.measured_wear_s as number | null));
    if (query === build("decision_review")) return all.break_even.filter((d) => d.from_stops === 1).map((d) => ({ "Race key": d.race_key, Circuit: d.circuit, Season: d.season, "Race date": d.race_date, "Typical stops": d.typical_stops }));
    for (const name of ["races", "calibration", "rule_check", "track_history", "tracks", "plan_check", "tyres", "models", "data_status", "failed_checks"]) if (query === build(name)) return all[name];
    for (const name of ["race_desk", "driver_cards", "wear"]) if (race != null && query === build(name, { RACE: race })) return all[`${name}:${race}`] ?? [];
    throw new Error("No simulated answer for this query");
}

export async function answer(query: string): Promise<SemanticModelQueryResult> {
    await new Promise((r) => setTimeout(r, 60));
    // ?fail=1 in the address shows the error state of every panel.
    if (new URLSearchParams(location.search).has("fail")) return { status: "error", error: { category: "network", message: "Simulated failure" } } as SemanticModelQueryResult;
    const rows = rowsFor(query), names = Object.keys(rows[0] ?? {});
    return { status: "success", table: { columns: names.map((n) => ({ name: `[${n}]`, dataType: "unknown" })), rows: rows.map((r) => names.map((n) => r[n])) } } as unknown as SemanticModelQueryResult;
}
