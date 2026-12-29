import { Panel, Ready, Tyre } from "@/components/ui";
import { build, fixed, num, raceName, signed, useRows, type Row } from "@/lib/queries";

export function Tyres({ race }: { race: Row }) {
    const wear = useRows(build("wear", { RACE: race["Race key"] as number }));
    const tyres = useRows(build("tyres"));
    const measured = tyres.rows.filter((r) => num(r.Wear) != null);
    return (
        <>
            <Panel title={`Expected tyre wear at ${raceName(race)}`} note="Estimate, at the track temperature of the race. Lines stop at the longest stint teams normally run.">
                <Ready data={wear} empty="No estimate for this race."><Lines rows={wear.rows} /></Ready>
            </Panel>
            <Panel title="Measured across all races" note="Drivers are compared on the same lap, so fuel and track condition cancel out. “Give or take” is one standard error.">
                <Ready data={tyres} empty="Nothing measured yet.">
                    <div className="scroll">
                        <table>
                            <thead><tr><th>Tyre</th><th className="n">New-tyre pace against medium, s a lap</th><th className="n">Give or take</th><th className="n">Wear, s per lap of age</th><th className="n">Give or take</th></tr></thead>
                            <tbody>{measured.map((r) => (
                                <tr key={String(r.Tyre)}><td><span className="row"><Tyre name={String(r.Tyre)} />{r.Tyre}</span></td><td className="n">{signed(r["Fresh pace"], 3)}</td><td className="n">{fixed(r["Fresh pace error"], 3)}</td>
                                    <td className="n">{fixed(r.Wear, 3)}</td><td className="n">{fixed(r["Wear error"], 3)}</td></tr>))}
                            </tbody>
                        </table>
                    </div>
                </Ready>
                <p className="soft small">The supplier brings different rubber to each circuit under the same three names, so these are averages. Teams stop before a tyre fails, so heavy wear is rarely seen and the true figure is probably higher.</p>
            </Panel>
        </>
    );
}

function Lines({ rows }: { rows: Row[] }) {
    const W = 760, H = 300, left = 44, right = 96, top = 12, bottom = 44;
    const tyres = [...new Set(rows.map((r) => String(r.Tyre)))];
    const ages = Math.max(...rows.map((r) => r["Tyre age"] as number));
    const most = Math.max(...rows.map((r) => num(r["Expected wear"]) ?? 0));
    const step = [0.25, 0.5, 1, 2, 5].find((s) => most <= s * 5) ?? 10; // round numbers on the axis
    const peak = step * Math.max(1, Math.ceil(most / step));
    const x = (v: number) => left + (v / ages) * (W - left - right), y = (v: number) => H - bottom - (v / peak) * (H - top - bottom);
    const ends = tyres.map((t) => { const p = rows.filter((r) => r.Tyre === t).at(-1)!; return { t, x: x(p["Tyre age"] as number), y: y(num(p["Expected wear"]) ?? 0) }; }).sort((a, b) => a.y - b.y);
    // Move labels apart when lines end close together.
    ends.forEach((e, i) => { if (i && e.y - ends[i - 1].y < 18 && Math.abs(e.x - ends[i - 1].x) < 70) e.y = ends[i - 1].y + 18; });
    const ticks = Array.from({ length: Math.round(peak / step) + 1 }, (_, i) => step * i);
    return (
        <div className="scroll"><svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Seconds lost per lap by tyre age" style={{ minWidth: 520 }}>
            {ticks.map((t) => <g key={t}><line x1={left} x2={W - right} y1={y(t)} y2={y(t)} stroke="var(--rule)" /><text x={left - 8} y={y(t) + 4} textAnchor="end">{t.toFixed(step < 1 ? 2 : 0)}</text></g>)}
            {[0, 5, 10, 15, 20, 25, 30, 35].filter((a) => a <= ages).map((a) => <text key={a} x={x(a)} y={H - bottom + 18} textAnchor="middle">{a}</text>)}
            <text x={left} y={H - 4}>Laps on the tyre. Height is seconds lost on that lap.</text>
            {tyres.map((t) => <polyline key={t} fill="none" strokeWidth="3" stroke={`var(--tyre-${t.toLowerCase()})`} strokeDasharray={t === "Hard" ? "7 4" : undefined}
                points={rows.filter((r) => r.Tyre === t).map((r) => `${x(r["Tyre age"] as number)},${y(num(r["Expected wear"]) ?? 0)}`).join(" ")} />)}
            {ends.map((e) => <text key={e.t} x={e.x + 8} y={e.y + 4} style={{ fill: "var(--ink)", fontWeight: 650 }}>{e.t}</text>)}
        </svg></div>
    );
}
