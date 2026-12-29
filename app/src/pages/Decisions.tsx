import { useCallback, useEffect, useState } from "react";
import { Panel, Ready } from "@/components/ui";
import { deleteDecision, listDecisions, type SavedDecision } from "@/lib/decisions";

/** The reader's own calendar day. Race dates use UTC, but "when did I decide" is a local question. */
const savedOn = (at: Date) => new Date(at).toLocaleDateString("en-CA", { day: "numeric", month: "short", year: "numeric" });

export function Decisions() {
    const [rows, setRows] = useState<SavedDecision[]>();
    const [error, setError] = useState<string>();
    const [asking, setAsking] = useState<string>();
    const load = useCallback(() => {
        listDecisions().then((r) => { setRows(r); setError(undefined); }, (e: unknown) => setError(e instanceof Error ? e.message : String(e)));
    }, []);
    useEffect(load, [load]);
    const remove = (id: string) => deleteDecision(id).then(load, (e: unknown) => setError(e instanceof Error ? e.message : String(e)));
    return (
        <Panel title="Your decisions" note="Each one keeps the figures as they were when you saved it.">
            <Ready data={{ rows: (rows ?? []) as unknown as [], loading: !rows && !error, error, retry: load }} empty="Nothing saved yet. Record one from the One more stop tab.">
                <div className="scroll"><table>
                    <thead><tr><th>Race</th><th>The app said</th><th>You chose</th><th>Why</th><th>Saved</th><th></th></tr></thead>
                    <tbody>{rows?.map((d) => (
                        <tr key={d.id}>
                            <td>{d.race}<br /><span className="soft small">{d.question}</span></td>
                            <td>{d.callShown}<br /><span className="soft small">Pit loss {Number(d.pitLoss).toFixed(1)} s, wear {Number(d.wear).toFixed(3)}</span></td>
                            <td>{d.choice}</td><td style={{ minWidth: 180, overflowWrap: "anywhere" }}>{d.reason}</td><td>{savedOn(d.createdAt)}</td>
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
