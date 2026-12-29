import { useMemo, useState } from "react";
import { Panel, Ready, Tyre } from "@/components/ui";
import { build, num, percent, raceName, useRows, type Row } from "@/lib/queries";

/** Who is likely to stop in the next three laps, lap by lap, for a race the model was not trained on. */
export function StopChance({ race }: { race: Row }) {
    const scored = num(race["Calls made"]) != null;
    const total = race["Race laps"] as number;
    const [lap, setLap] = useState(() => Math.max(1, Math.round(total / 4)));
    const [reveal, setReveal] = useState(false);
    const desk = useRows(scored ? build("race_desk", { RACE: race["Race key"] as number }) : null);
    const bands = useRows(build("calibration"));
    // The whole race is already here, so moving the slider only picks rows.
    const byLap = useMemo(() => Map.groupBy(desk.rows, (r) => r.Lap as number), [desk.rows]);
    const now = [...(byLap.get(lap) ?? [])].sort((a, b) => (num(a.Position) ?? 99) - (num(b.Position) ?? 99));
    const last = total - 3;

    if (!scored) return <Panel title={`Stop chances for ${raceName(race)}`}><p>There are none for this race. The {String(race.Season)} season was used to fit the formula, so a chance here would flatter it. Pick a race from 2025 or 2026.</p></Panel>;
    return (
        <>
            <Panel title={`Who is likely to stop in the next three laps at ${raceName(race)}?`} note="Each chance uses only what was known when that lap ended.">
                <Ready data={desk} empty="No laps for this race.">
                    <div className="stack">
                        <div className="stack tight">
                            <label htmlFor="lap">Lap {lap} of {total}</label>
                            <input id="lap" type="range" min={1} max={last} value={Math.min(lap, last)} onChange={(e) => { setLap(e.target.valueAsNumber); setReveal(false); }} />
                        </div>
                        <div className="row">
                            <button className="btn plain" disabled={lap <= 1} onClick={() => { setLap(lap - 1); setReveal(false); }}>Lap back</button>
                            <button className="btn plain" disabled={lap >= last} onClick={() => { setLap(lap + 1); setReveal(false); }}>Lap forward</button>
                            <button className="btn" aria-pressed={reveal} onClick={() => setReveal(!reveal)}>{reveal ? "Hide what happened" : "Show what happened"}</button>
                        </div>
                        {now.some((r) => r["Safety car"] === true) && <p className="notice">Safety car, virtual safety car or red flag on this lap. Stops are much cheaper now, and many teams take them.</p>}
                        <div className="scroll">
                            <table>
                                <thead><tr><th className="n">Pos.</th><th>Driver</th><th>Tyre</th><th className="n">Tyre age</th><th>Chance of a stop</th><th className="n"></th>{reveal && <th>Within three laps</th>}</tr></thead>
                                <tbody>
                                    {now.map((r) => (
                                        <tr key={String(r.Code)}>
                                            <td className="n">{num(r.Position) ?? "–"}</td>
                                            <td>{r.Code} <span className="soft small wide-only">{r.Team}</span></td>
                                            <td><Tyre name={String(r.Tyre)} /></td>
                                            <td className="n">{num(r["Tyre age"]) ?? "–"}</td>
                                            <td style={{ width: "30%" }}>{num(r["Stop chance"]) != null && <span className="bar"><i style={{ width: `${num(r["Stop chance"])! * 100}%` }} /></span>}</td>
                                            <td className="n">{r["Tyre change"] === 1 ? "In the pits" : percent(r["Stop chance"])}</td>
                                            {reveal && <td>{num(r["Stopped soon"]) == null ? "–" : r["Stopped soon"] === 1 ? <strong>Stopped</strong> : "Stayed out"}</td>}
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                        <p className="soft small">A dash means no call was made: the driver’s tyre record has a gap.</p>
                    </div>
                </Ready>
            </Panel>
            <Panel title="How often these chances were right" note="All 2025 and 2026 races. The formula was fitted on 2023 and 2024 only.">
                <Ready data={bands} empty="No calls to check."><Bands rows={bands.rows} /></Ready>
            </Panel>
        </>
    );
}

export function Bands({ rows }: { rows: Row[] }) {
    const seasons = [...new Set(rows.map((r) => r.Season as number))].filter((s) => rows.some((r) => r.Season === s && num(r["Calls made"]) != null)).sort();
    const names = [...new Map(rows.filter((r) => r["Chance band"] != null).map((r) => [r["Band key"] as number, String(r["Chance band"])]))].sort((a, b) => a[0] - b[0]);
    const cell = (s: number, k: number) => rows.find((r) => r.Season === s && r["Band key"] === k);
    return (
        <div className="scroll">
            <table>
                <thead><tr><th>Chance given</th>{seasons.flatMap((s) => [<th key={`${s}a`} className="n">{s}: average chance</th>, <th key={`${s}b`} className="n">{s}: really stopped</th>, <th key={`${s}c`} className="n wide-only">{s}: calls</th>])}</tr></thead>
                <tbody>{names.map(([k, name]) => (
                    <tr key={k}><td>{name}</td>{seasons.flatMap((s) => {
                        const r = cell(s, k);
                        return [<td key={`${s}a`} className="n">{percent(r?.["Average stop chance"], 1)}</td>, <td key={`${s}b`} className="n"><strong>{percent(r?.["Actual stop rate"], 1)}</strong></td>,
                            <td key={`${s}c`} className="n wide-only">{num(r?.["Calls made"])?.toLocaleString("en-CA") ?? "–"}</td>];
                    })}</tr>))}
                </tbody>
            </table>
        </div>
    );
}
