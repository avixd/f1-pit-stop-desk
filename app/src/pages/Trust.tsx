import { Panel, Ready } from "@/components/ui";
import { build, day, fixed, num, signed, useRows } from "@/lib/queries";

const ago = (days: number | null) => (days == null ? "–" : days <= 0 ? "Today" : days === 1 ? "Yesterday" : `${days} days ago`);

export function Trust() {
    const status = useRows(build("data_status")), models = useRows(build("models")), failed = useRows(build("failed_checks"));
    const s = status.rows[0] ?? {};
    return (
        <>
            <Panel title="Is the data fit to use?">
                <Ready data={status} empty="No status recorded.">
                    <div className="stack">
                        <p className="call" style={{ fontSize: "1.75rem" }}>{s.Status}</p>
                        <dl className="facts">
                            <div><dt>Latest race</dt><dd>{day(s["Last race"])}</dd></div>
                            <div><dt>Source last checked</dt><dd>{ago(num(s["Days since check"]))}</dd></div>
                            <div><dt>Races loaded</dt><dd>{fixed(s.Races, 0)}</dd></div>
                            <div><dt>Checks failed</dt><dd>{fixed(s["Checks failed"], 0)} of {fixed(s["Checks run"], 0)}</dd></div>
                        </dl>
                    </div>
                </Ready>
                {num(s["Checks failed"]) !== 0 && <Ready data={failed} empty="">
                    <div className="scroll"><table>
                        <thead><tr><th>Warning</th><th className="n">Found</th><th>Limit</th></tr></thead>
                        <tbody>{failed.rows.map((r) => <tr key={String(r["Check key"])}><td>{r.Check}</td><td className="n">{num(r.Observed)?.toLocaleString("en-CA", { maximumFractionDigits: 2 })}</td><td>{String(r.Expected).replace("<=", "at most").replace("<", "under")}</td></tr>)}</tbody>
                    </table></div>
                </Ready>}
            </Panel>
            <Panel title="Did machine learning earn its place?" note="Each model had to beat the best of five simple rules by 10% on 2025. The target was set first and never lowered.">
                <Ready data={models} empty="No training run recorded.">
                    <div className="stack">
                        <div className="scroll"><table>
                            <thead><tr><th>Predicting</th><th>Season</th><th className="n">Best simple rule</th><th className="n">Machine learning</th><th className="n">Better by</th><th>Used in this app</th></tr></thead>
                            <tbody>{models.rows.filter((r) => r.Use !== "Training").map((r) => (
                                <tr key={String(r["Check key"])}><td>{r.Model}</td><td>{r.Seasons}</td><td className="n">{fixed(r["Best simple rule error"], 3)}</td><td className="n">{fixed(r["Model error"], 3)}</td>
                                    <td className="n">{num(r.Improvement) == null ? "–" : `${signed(num(r.Improvement)! * 100, 1)}%`}</td><td>{r["Rule in use"] === "lightgbm" ? "Machine learning" : "Simple rule"}</td></tr>))}
                            </tbody>
                        </table></div>
                        <p className="soft small">Lower error is better. Tyre wear is in seconds; stop prediction is in log loss, so compare across a row, not down a column.</p>
                    </div>
                </Ready>
            </Panel>
            <Panel title="What this can’t tell you">
                <ul className="stack tight" style={{ paddingLeft: "1.2em" }}>
                    <li>When a safety car will come. It makes a stop far cheaper, and nobody can see one coming.</li>
                    <li>Whether a driver would rejoin in traffic, or what a rival would do in reply.</li>
                    <li>What would have happened. Every gain is an estimate, not lost time that was measured.</li>
                </ul>
                <p className="soft small">Race data: OpenF1, CC BY-NC-SA 4.0, for non-commercial use. This project isn’t connected with Formula 1 or any team.</p>
            </Panel>
        </>
    );
}
