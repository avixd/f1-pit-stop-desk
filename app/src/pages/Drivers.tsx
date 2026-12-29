import { useMemo, useState } from "react";
import { Panel, Ready } from "@/components/ui";
import { build, num, raceName, useRows, type Row } from "@/lib/queries";
import { listed, stints, stopLaps } from "@/lib/stints";

type Order = "result" | "stops";
const last = 99; // drivers without a finishing position go to the end

/** Every driver's race on one card: result, tyre plan, stop laps and position. Works for any season, because it holds no predictions. */
export function Drivers({ race }: { race: Row }) {
    const [order, setOrder] = useState<Order>("result");
    const key = { RACE: race["Race key"] as number };
    const cards = useRows(build("driver_cards", key)), desk = useRows(build("race_desk", key));
    const laps = useMemo(() => Map.groupBy(desk.rows, (r) => String(r.Code)), [desk.rows]);
    const total = race["Race laps"] as number, field = Math.max(2, ...desk.rows.map((r) => num(r.Position) ?? 0));
    const place = (r: Row) => num(r["Finish position"]) ?? last;
    const shown = [...cards.rows].sort((a, b) => (order === "stops" ? (num(a.Stops) ?? 0) - (num(b.Stops) ?? 0) : 0) || place(a) - place(b));
    return (
        <Panel title={`How each driver ran ${raceName(race)}`} note="Use it to compare tyre plans with results. A good result doesn’t prove a good plan: car speed and safety cars matter too.">
            <fieldset><legend>Order by</legend><div className="pick">
                {([["result", "Result"], ["stops", "Fewest stops"]] as const).map(([v, label]) => <label key={v}><input type="radio" name="order" checked={order === v} onChange={() => setOrder(v)} />{label}</label>)}
            </div></fieldset>
            <Ready data={cards} empty="No laps for this race.">
                <ul className="cards">{shown.map((r) => <Card key={String(r.Code)} r={r} laps={laps.get(String(r.Code)) ?? []} total={total} field={field} />)}</ul>
            </Ready>
            {desk.error && <Ready data={desk} empty="">{null}</Ready>}
            <p className="soft small">S, M and H are soft, medium and hard; I and W are intermediate and wet tyres. The line shows position, with first place at the top, measured at the start of each lap.</p>
        </Panel>
    );
}

function Card({ r, laps, total, field }: { r: Row; laps: Row[]; total: number; field: number }) {
    const place = num(r["Finish position"]), done = r.Result === "Finished", runs = stints(laps), stops = num(r.Stops) ?? 0, at = stopLaps(laps);
    const plan = runs.map((s) => `${s.tyre} from lap ${s.from} to ${s.to}`).join(", ");
    return (
        <li className="card">
            <div className="card-head">
                <span className="card-place">{done && place != null ? place : "–"}</span>
                <div>
                    <h3>{r.Driver}</h3>
                    <p className="soft small">{r.Team}, car {r["Car number"]}</p>
                </div>
            </div>
            {!done && <p className="small"><strong>{r.Result === "Unknown" ? "No official result" : r.Result}</strong>{r.Result === "Did not finish" && num(r["Driver laps"]) != null && ` after ${num(r["Driver laps"])} ${num(r["Driver laps"]) === 1 ? "lap" : "laps"}`}</p>}
            {runs.length > 0 && <>
                <div className="plan" role="img" aria-label={`Tyre plan: ${plan}`}>
                    {runs.map((s) => <span key={s.from} data-tyre={s.tyre.toLowerCase()} title={`${s.tyre}, laps ${s.from} to ${s.to}`} style={{ left: `${((s.from - 1) / total) * 100}%`, width: `${((s.to - s.from + 1) / total) * 100}%` }}>{(s.to - s.from + 1) / total > 0.07 ? s.tyre[0] : ""}</span>)}
                </div>
                <Trace laps={laps} total={total} field={field} />
            </>}
            <p className="small">{stops === 0 ? "No tyre change" : `${stops} tyre ${stops === 1 ? "change" : "changes"}, after lap ${listed(at)}`}</p>
        </li>
    );
}

/** Position lap by lap. First place is at the top, and every card uses the same scale. */
function Trace({ laps, total, field }: { laps: Row[]; total: number; field: number }) {
    const known = laps.filter((r) => num(r.Position) != null).sort((a, b) => (a.Lap as number) - (b.Lap as number));
    if (known.length < 2) return null;
    const W = 260, H = 44, x = (v: number) => ((v - 0.5) / total) * W, y = (v: number) => 4 + ((v - 1) / (field - 1)) * (H - 8);
    const first = num(known[0].Position)!, end = num(known.at(-1)!.Position)!;
    return (
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Ran in position ${first} on lap ${known[0].Lap} and position ${end} on lap ${known.at(-1)!.Lap}`}>
            <line x1={0} x2={W} y1={y(1)} y2={y(1)} stroke="var(--rule)" /><line x1={0} x2={W} y1={y(field)} y2={y(field)} stroke="var(--rule)" />
            <polyline fill="none" stroke="var(--brand)" strokeWidth="2" strokeLinejoin="round" points={known.map((r) => `${x(r.Lap as number)},${y(num(r.Position)!)}`).join(" ")} />
        </svg>
    );
}
