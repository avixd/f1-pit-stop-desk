/** Saved decisions. They live in the app's own database, never in the race data. */
import { visible } from "@/lib/protection";
import { getRayfinClient } from "@/lib/rayfin-client";

export interface NewDecision { race: string; question: string; callShown: string; choice: string; reason: string; pitLoss: number; wear: number }
export interface SavedDecision extends NewDecision { id: string; createdAt: Date }

const FIELDS = ["id", "race", "question", "callShown", "choice", "reason", "pitLoss", "wear", "createdAt"] as const;
const sample = import.meta.env.VITE_SAMPLE === "1";
let kept: SavedDecision[] = [];

export async function listDecisions(): Promise<SavedDecision[]> {
    if (sample) return [...kept].reverse();
    return (await getRayfinClient().data.Decision.select([...FIELDS]).orderBy({ createdAt: "desc" }).execute()) as SavedDecision[];
}

export async function saveDecision(typed: NewDecision): Promise<void> {
    // Hidden characters can carry instructions that no reader would see, so they are never stored.
    const d = { ...typed, reason: visible(typed.reason).trim() };
    if (!d.reason) throw new Error("Write a reason first.");
    if (sample) { kept.push({ ...d, id: crypto.randomUUID(), createdAt: new Date() }); return; }
    const client = getRayfinClient();
    const { user } = client.auth.getSession();
    if (!user) throw new Error("Sign in again to save.");
    await client.data.Decision.create({ ...d, createdAt: new Date(), user_id: user.id });
}

export async function deleteDecision(id: string): Promise<void> {
    if (sample) { kept = kept.filter((d) => d.id !== id); return; }
    await getRayfinClient().data.Decision.delete({ id });
}
