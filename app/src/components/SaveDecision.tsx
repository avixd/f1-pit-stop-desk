import { useState } from "react";
import { Panel } from "@/components/ui";
import { saveDecision, type NewDecision } from "@/lib/decisions";

const CHOICES = ["Make the stop", "Don’t make the stop", "Wait for more information"];

/** Records what the user decided beside what the app showed. Agreeing with the app isn't the default. */
export function SaveDecision({ draft, disabled }: { draft: Omit<NewDecision, "choice" | "reason">; disabled: boolean }) {
    const [choice, setChoice] = useState("");
    const [reason, setReason] = useState("");
    const [state, setState] = useState<"idle" | "saving" | "saved" | { error: string }>("idle");

    async function save() {
        setState("saving");
        try {
            await saveDecision({ ...draft, choice, reason: reason.trim() });
            setChoice(""); setReason(""); setState("saved");
        } catch (e) {
            setState({ error: e instanceof Error ? e.message : String(e) }); // keep what was typed
        }
    }
    return (
        <Panel title="Record your decision" note="Saved with the figures on screen now. Only you can see it.">
            <form className="stack" onSubmit={(e) => { e.preventDefault(); void save(); }}>
                <fieldset className="stack tight">
                    <legend>What would you do?</legend>
                    <div className="pick">{CHOICES.map((c) => <label key={c}><input type="radio" name="choice" required checked={choice === c} onChange={() => { setChoice(c); setState("idle"); }} />{c}</label>)}</div>
                </fieldset>
                <div className="stack tight">
                    <label htmlFor="reason">Why?</label>
                    <textarea id="reason" required maxLength={500} value={reason} onChange={(e) => { setReason(e.target.value); setState("idle"); }} />
                </div>
                <div className="row">
                    <button className="btn" disabled={disabled || state === "saving"}>{state === "saving" ? "Saving…" : "Save decision"}</button>
                    <span role="status">{state === "saved" && "Saved. See the Decisions tab."}</span>
                </div>
                {typeof state === "object" && <p className="notice bad" role="alert">Not saved: {state.error}</p>}
            </form>
        </Panel>
    );
}
