import { useCallback, useEffect, useState } from "react";
import { Panel, Ready } from "@/components/ui";
import { build, fixed, useRows } from "@/lib/queries";
import { review, tally } from "@/lib/review";
import { deleteDecision, listDecisions, type SavedDecision } from "@/lib/decisions";

/** The reader's own calendar day. Race dates use UTC, but "when did I decide" is a local question. */
const savedOn = (at: Date) => new Date(at).toLocaleDateString("en-CA", { day: "numeric", month: "short", year: "numeric" });

export function Decisions() {
    const [rows, setRows] = useState<SavedDecision[]>();
    const [error, setError] = useState<string>();
    const [asking, setAsking] = useState<string>();
    const races = useRows(build("decision_review"));
    const load = useCallback(() => {
        listDecisions().then((r) => { setRows(r); setError(undefined); }, (e: unknown) => setError(e instanceof Error ? e.message : String(e)));
    }, []);
    useEffect(load, [load]);
    const remove = (id: string) => deleteDecision(id).then(load, (e: unknown) => setError(e instanceof Error ? e.message : String(e)));
    const reviews = (rows ?? []).map((d) => review(d, races.rows));
    const app = tally(reviews.map((r) => r.withApp)), teams = tally(reviews.map((r) => r.withTeams));
    const agreed = (v: boolean | null) => (v == null ? "–" : v ? "Same" : "Different");
    return (
        <Panel title="Your decisions" note="Each one keeps the figures as they were when you saved it.">
            <Ready data={{ rows: (rows ?? []) as unknown as [], loading: !rows && !error, error, retry: load }} empty="Nothing saved yet. Record one from the One more stop tab.">
                <dl className="facts">
                    <div><dt>Saved</dt><dd>{rows?.length ?? 0}</dd></div>
                    <div><dt>Same as the app</dt><dd>{app.yes} of {app.of}</dd></div>
                    <div><dt>Same as the typical driver</dt><dd>{teams.yes} of {teams.of}</dd></div>
                </dl>
                <p className="soft small" style={{ marginBlock: "var(--s3)" }}>Agreeing doesn’t mean being right. Nobody can see how the other choice would have gone. Decisions to wait, and calls too close to make, aren’t counted.</p>
                <div className="scroll"><table>
                    <thead><tr><th>Race</th><th>The app said</th><th>You chose</th><th>Typical driver</th><th>Why</th><th>Saved</th><th></th></tr></thead>
                    <tbody>{rows?.map((d, i) => (
                        <tr key={d.id}>
                            <td>{d.race}<br /><span className="soft small">{d.question}</span></td>
                            <td>{d.callShown}<br /><span className="soft small">Pit loss {Number(d.pitLoss).toFixed(1)} s, wear {Number(d.wear).toFixed(3)}</span></td>
                            <td>{d.choice}<br /><span className="soft small">{agreed(reviews[i].withApp) === "–" ? "Not compared" : `${agreed(reviews[i].withApp)} as the app`.replace("Different as", "Different from")}</span></td><td>{fixed(reviews[i].teams, 0)} {reviews[i].teams === 1 ? "stop" : "stops"}<br /><span className="soft small">{agreed(reviews[i].withTeams) === "–" ? "Not compared" : `${agreed(reviews[i].withTeams)} as you`.replace("Different as", "Different from")}</span></td><td data-field="reason" style={{ minWidth: 180, overflowWrap: "anywhere" }}>{d.reason}</td><td>{savedOn(d.createdAt)}</td>
                            <td>{asking === d.id
                                ? <span className="row"><button className="link" onClick={() => void remove(d.id)}>Delete for good</button><button className="link" onClick={() => setAsking(undefined)}>Keep</button></span>
                                : <button className="link" aria-label={`Delete the decision for ${d.race}`} onClick={() => setAsking(d.id)}>Delete</button>}</td>
                        </tr>))}
                    </tbody>
                </table></div>
            </Ready>
        </Panel>
    );
}
