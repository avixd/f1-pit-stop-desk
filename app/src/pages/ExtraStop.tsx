import { useEffect, useState } from "react";
import { Panel, Ready } from "@/components/ui";
import { SaveDecision } from "@/components/SaveDecision";
import { WearScale } from "@/components/WearScale";
import { build, fixed, num, percent, raceName, signed, useRows, type Row, type WhatIf } from "@/lib/queries";

/** Wait until a slider rests before asking the model again. */
function useSettled<T>(value: T, ms: number): T {
    const [settled, set] = useState(value);
    useEffect(() => { const t = setTimeout(() => set(value), ms); return () => clearTimeout(t); }, [value, ms]);
    return settled;
}

const WHY: Record<string, string> = {
    "Pays off": "Tyre wear is above the whole break-even range, so fresh tyres win back more than the stop costs.",
    "Does not pay off": "Tyre wear is below the whole break-even range, so the stop costs more than fresh tyres win back.",
    "Too close to call": "Tyre wear is inside the break-even range. How well the stop itself goes would decide it.",
    "No dry wear measured": "Wet tyres were used, so dry wear couldn’t be measured. Enter a wear figure to get an answer.",
};
const NONE: WhatIf = { pitLoss: null, wear: null };

export function ExtraStop({ race, onPick }: { race: Row; onPick: (key: number) => void }) {
    const [from, setFrom] = useState(1);
    const [input, setInput] = useState<WhatIf>(NONE);
    const key = race["Race key"] as number;
    const settled = useSettled(input, 250);
    const answer = useRows(build("extra_stop", { RACE: key, FROM_STOPS: from }, settled));
    const season = useRows(build("extra_stop_season", { SEASON: race.Season as number }));
    const rule = useRows(build("rule_check"));
    const r = answer.rows[0] ?? {};
    const call = String(r.Call ?? "");
    const changed = input.pitLoss != null || input.wear != null;
    const pit = input.pitLoss ?? num(r["Circuit pit loss"]) ?? 22;
    const wear = input.wear ?? num(r["Measured wear"]) ?? 0;
    const nth = from === 1 ? "second" : "third";

    return (
        <>
            <div className="two">
                <Panel title={`Is a ${nth} stop worth it at ${raceName(race)}?`}>
                    <Ready data={answer} empty="No break-even figures for this race.">
                        <div className="stack">
                            <div className="stack tight" aria-live="polite">
                                <p className="call">{call}</p>
                                <p>{WHY[call]}</p>
                            </div>
                            <WearScale wear={r["Wear used"]} low={r["Break-even low"]} high={r["Break-even high"]} />
                            <dl className="facts">
                                <div><dt>Estimated gain over the race</dt><dd>{signed(r["Net gain"], 1)} s</dd></div>
                                <div><dt>Pit loss used</dt><dd>{fixed(r["Pit loss used"], 1)} s</dd></div>
                                <div><dt>What teams did</dt><dd>{fixed(r["Typical stops"], 0)} {num(r["Typical stops"]) === 1 ? "stop" : "stops"}</dd></div>
                            </dl>
                        </div>
                    </Ready>
                </Panel>
                <Panel title="Try your own figures" note="Starts from what was measured in this race.">
                    <fieldset className="stack tight">
                        <legend>Which stop?</legend>
                        <div className="pick">
                            {[1, 2].map((n) => <label key={n}><input type="radio" name="from" checked={from === n} onChange={() => setFrom(n)} />{n === 1 ? "A second" : "A third"}</label>)}
                        </div>
                    </fieldset>
                    <Slider label="Pit loss, seconds" hint="Lower it to see what a cheaper stop, such as under a safety car, would change." min={5} max={45} step={0.1} digits={1} value={pit}
                        onChange={(pitLoss) => setInput((v) => ({ ...v, pitLoss }))} />
                    <Slider label="Tyre wear, seconds per lap of tyre age" hint="Before a race, this is the figure you have to assume." min={0} max={0.3} step={0.001} digits={3} value={wear}
                        onChange={(w) => setInput((v) => ({ ...v, wear: w }))} />
                    <div><button className="btn plain" disabled={!changed} onClick={() => setInput(NONE)}>Back to measured figures</button></div>
                </Panel>
            </div>
            <Panel title={`Every ${race.Season} race`} note="The shaded band is break-even for a second stop. The dark line is the wear measured in the race. Pick a race to look closer.">
                <Ready data={season} empty="No races in this season.">
                    <div className="scroll">
                        <table>
                            <thead><tr><th>Race</th><th>Wear against break-even</th><th>Second stop</th><th className="n">Teams made</th></tr></thead>
                            <tbody>
                                {season.rows.map((s) => (
                                    <tr key={String(s["Race key"])} className={s["Race key"] === key ? "on" : undefined}>
                                        <td><button className="link" onClick={() => onPick(s["Race key"] as number)}>{s.Circuit}</button></td>
                                        <td><WearScale small wear={s["Measured wear"]} low={s["Break-even low"]} high={s["Break-even high"]} /></td>
                                        <td>{s.Call}</td>
                                        <td className="n">{fixed(s["Typical stops"], 0)}</td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                </Ready>
            </Panel>
            <div className="two">
                <Panel title="How far to trust this">
                    <Ready data={rule} empty="Not checked yet.">
                        <div className="stack tight">
                            <p>Break-even matched the typical number of stops in <strong>{percent(rule.rows[0]?.Agreement)}</strong> of {fixed(rule.rows[0]?.["Dry races"], 0)} dry races. Giving every race the same answer would score {percent(rule.rows[0]?.["Constant guess"])}.</p>
                            <p className="soft small">That check uses wear measured after each race. The estimate assumes equal stints, steady wear and one kind of tyre, and it ignores traffic. Real wear is probably higher, because teams stop before a tyre fails.</p>
                        </div>
                    </Ready>
                </Panel>
                {/* Save the figures exactly as shown. Storing more digits and rounding again later can show a different number. */}
                <SaveDecision disabled={!answer.rows.length || answer.loading || input !== settled} draft={{ race: raceName(race), question: `A ${nth} stop?`, callShown: call, pitLoss: Number((num(r["Pit loss used"]) ?? 0).toFixed(1)), wear: Number((num(r["Wear used"]) ?? 0).toFixed(3)) }} />
            </div>
        </>
    );
}

function Slider({ label, hint, min, max, step, digits, value, onChange }: { label: string; hint: string; min: number; max: number; step: number; digits: number; value: number; onChange: (v: number) => void }) {
    const id = label.replace(/\W+/g, "-");
    const put = (v: number) => { if (Number.isFinite(v)) onChange(Math.min(max, Math.max(min, v))); };
    return (
        <div className="stack tight">
            <label htmlFor={id}>{label}</label>
            <div className="row" style={{ flexWrap: "nowrap" }}>
                <input id={id} type="range" min={min} max={max} step={step} value={value} aria-describedby={`${id}-hint`} aria-valuetext={value.toFixed(digits)} onChange={(e) => put(e.target.valueAsNumber)} />
                <Typed label={label} min={min} max={max} step={step} text={value.toFixed(digits)} put={put} />
            </div>
            <p id={`${id}-hint`} className="soft small">{hint}</p>
        </div>
    );
}

/** A number box that accepts half-typed input and applies it on Enter or on leaving the box. */
function Typed({ label, text, put, ...limits }: { label: string; text: string; min: number; max: number; step: number; put: (v: number) => void }) {
    const [draft, setDraft] = useState<string | null>(null);
    const apply = () => { if (draft != null && draft !== "") put(Number(draft)); setDraft(null); };
    return <input type="number" aria-label={`${label}, typed`} {...limits} value={draft ?? text} onChange={(e) => setDraft(e.target.value)} onBlur={apply} onKeyDown={(e) => e.key === "Enter" && apply()} />;
}
