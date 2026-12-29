import { Panel, Ready } from "@/components/ui";
import { WearScale } from "@/components/WearScale";
import { build, fixed, num, percent, useRows, type Row } from "@/lib/queries";

/** The model's call for the latest dry race, said as a plan for the next visit. */
const PLAN: Record<string, [string, string]> = {
    "Pays off": ["Plan for two stops or more", "Tyre wear was above the whole break-even range, so by this estimate a second stop pays for itself."],
    "Does not pay off": ["Plan for one stop", "Tyre wear was below the whole break-even range, so by this estimate a second stop costs more than it wins back."],
    "Too close to call": ["Keep both plans open", "Tyre wear was inside the break-even range, so the last visit doesn’t settle it."],
};

/** What past visits to a circuit suggest for the next one, and how often such a guess has been right. */
export function BeforeRace({ circuit, onPick }: { circuit: string; onPick: (race: number, look: boolean) => void }) {
    const history = useRows(build("track_history")), tracks = useRows(build("tracks")), check = useRows(build("plan_check"));
    const past = history.rows.filter((r) => r.Circuit === circuit); // newest first
    const guide = lastDry(past), plan = PLAN[String(guide?.Call)];
    const cars = tracks.rows.find((r) => r.Circuit === circuit), c = check.rows[0] ?? {};
    const circuits = [...new Set(history.rows.map((r) => String(r.Circuit)))];

    return (
        <>
            <Panel title={`Next visit to ${circuit}: how many stops?`} note="Uses only what past races here showed. The tyres and the weather on the day can change it.">
                <Ready data={history} empty="No past races are loaded.">
                    <div className="stack">
                        <div className="stack tight">
                            <p className="call">{plan ? plan[0] : "No dry race to go by"}</p>
                            <p>{plan ? `Going by ${guide!.Season}, the latest dry race here. ${plan[1]}` : "Every race loaded for this circuit was wet, so tyre wear couldn’t be measured."}</p>
                        </div>
                        {guide && <WearScale wear={guide["Measured wear"]} low={guide["Break-even low"]} high={guide["Break-even high"]} />}
                        <dl className="facts">
                            <div><dt>Races here</dt><dd>{fixed(cars?.Visits, 0)}</dd></div>
                            <div><dt>With a safety car</dt><dd>{fixed(cars?.["Safety cars"], 0)}</dd></div>
                            <div><dt>This kind of guess was right in</dt><dd>{percent(c["By wear"])} <span className="soft small">of dry races, all circuits</span></dd></div>
                            <div><dt>Usual pit loss</dt><dd>{fixed(past[0]?.["Pit loss"], 1)} s</dd></div>
                        </dl>
                    </div>
                </Ready>
            </Panel>
            <Panel title="Would this have worked before?" note="Expected uses only tyre wear from the visit before. Both races must be dry. Pick a season to look closer.">
                <Ready data={history} empty="No past races are loaded.">
                    <div className="scroll"><table>
                        <thead><tr><th>Season</th><th>Expected stops</th><th className="n">Teams made</th><th>Right?</th><th>Wear against break-even</th><th>Safety car</th></tr></thead>
                        <tbody>{past.map((r) => (
                            <tr key={String(r["Race key"])}>
                                <td><button className="link" onClick={() => onPick(r["Race key"] as number, true)}>{r.Season}</button></td>
                                <td>{r["Expected before"] ?? <span className="soft">{why(r, past)}</span>}</td>
                                <td className="n">{fixed(r["Typical stops"], 0)}</td>
                                <td>{num(r.Right) == null ? "–" : num(r.Right) === 1 ? "Yes" : "No"}</td>
                                <td><WearScale small wear={r["Measured wear"]} low={r["Break-even low"]} high={r["Break-even high"]} /></td>
                                <td>{r["Had safety car"] ? "Yes" : "No"}</td>
                            </tr>))}
                        </tbody>
                    </table></div>
                </Ready>
            </Panel>
            <Panel title="Is the last visit a good guide?" note="Every circuit and season, scored on what teams then did: one stop, or two or more. Every race gets an answer here, even a close one.">
                <Ready data={check} empty="Not checked yet.">
                    <div className="stack">
                        <div className="scroll"><table>
                            <thead><tr><th>Question</th><th>Way of guessing</th><th className="n">Right</th></tr></thead>
                            <tbody>
                                <tr className="on"><td>One stop, or more?</td><td>Tyre wear from the last visit (used above)</td><td className="n">{percent(c["By wear"])}</td></tr>
                                <tr><td /><td>The number of stops made last time</td><td className="n">{percent(c["By stops"])}</td></tr>
                                <tr><td /><td>The same answer for every race</td><td className="n">{percent(c["Constant stops"])}</td></tr>
                                <tr><td>Safety car?</td><td>The same as last time</td><td className="n">{percent(c["Safety car by last visit"])}</td></tr>
                                <tr><td /><td>The same answer for every race</td><td className="n">{percent(c["Constant safety car"])}</td></tr>
                            </tbody>
                        </table></div>
                        <ul className="stack tight" style={{ paddingLeft: "1.2em" }}>
                            <li><strong>{verdict(c)}</strong></li>
                            <li>This rests on {fixed(c["Dry visits"], 0)} pairs of dry races for stops and {fixed(c["Return visits"], 0)} pairs for safety cars. On so few, a gap of a few points can be luck.</li>
                            <li>Pit loss is the circuit’s usual figure over all seasons, including later ones, so the test is slightly kinder than a real forecast.</li>
                            <li>New car rules, new tyres or a new track surface can break the pattern.</li>
                        </ul>
                    </div>
                </Ready>
            </Panel>
            <Panel title="Every circuit" note="Stops made at each dry or wet visit, oldest first. A w marks a wet race. Pick a circuit to plan for it.">
                <Ready data={history} empty="No past races are loaded.">
                    <div className="scroll"><table>
                        <thead><tr><th>Circuit</th><th>Next visit</th><th>Stops at past visits</th><th className="n">Safety cars</th></tr></thead>
                        <tbody>{circuits.map((name) => {
                            const rows = history.rows.filter((r) => r.Circuit === name), t = tracks.rows.find((r) => r.Circuit === name);
                            return (
                                <tr key={name} className={name === circuit ? "on" : undefined}>
                                    <td><button className="link" aria-pressed={name === circuit} onClick={() => onPick(rows[0]["Race key"] as number, false)}>{name}</button></td>
                                    <td>{PLAN[String(lastDry(rows)?.Call)]?.[0] ?? "No dry race to go by"}</td>
                                    <td>{[...rows].reverse().map((r) => `${fixed(r["Typical stops"], 0)}${r["Wet tyres used"] ? "w" : ""}`).join(", ")}</td>
                                    <td className="n">{fixed(t?.["Safety cars"], 0)} of {fixed(t?.Visits, 0)}</td>
                                </tr>);
                        })}</tbody>
                    </table></div>
                </Ready>
            </Panel>
        </>
    );
}

const lastDry = (rows: Row[]) => rows.find((r) => num(r["Measured wear"]) != null);
const why = (r: Row, past: Row[]) => (r === past[past.length - 1] ? "First visit" : "Rain, here or last time");

/** Say in words whether last time helps, from the same figures as the table, so the text can't outlive the data. */
function verdict(c: Row): string {
    const [wear, same, car, always] = [c["By wear"], c["Constant stops"], c["Safety car by last visit"], c["Constant safety car"]].map((v) => num(v) ?? 0);
    const stops = wear > same ? "For stops, the last visit helps." : "For stops, the last visit hasn’t helped.";
    return `${stops} ${car > always ? "For safety cars, it helps too." : "For safety cars, it doesn’t: ignore what happened last time."}`;
}
