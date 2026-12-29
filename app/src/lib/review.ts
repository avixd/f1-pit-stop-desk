/** Sets a saved decision beside what the app said and what teams did. It judges agreement, never who was right. */
import type { SavedDecision } from "@/lib/decisions";
import { num, raceName, type Row } from "@/lib/queries";

export interface Review { withApp: boolean | null; withTeams: boolean | null; teams: number | null }

const MADE = "Make the stop", NOT = "Don’t make the stop";
const SAID: Record<string, string> = { "Pays off": MADE, "Does not pay off": NOT };

/** null means there is nothing to compare: the person waited, the app gave no clear call, or the race isn't loaded. */
export function review(d: Pick<SavedDecision, "race" | "question" | "callShown" | "choice">, races: Row[]): Review {
    const chose = d.choice === MADE || d.choice === NOT ? d.choice : null;
    const said = SAID[d.callShown] ?? null;
    const teams = num(races.find((r) => raceName(r) === d.race)?.["Typical stops"]);
    const asked = d.question.includes("third") ? 3 : d.question.includes("second") ? 2 : null;
    const did = teams == null || asked == null ? null : teams >= asked ? MADE : NOT;
    return { withApp: chose && said ? chose === said : null, withTeams: chose && did ? chose === did : null, teams };
}

export const tally = (all: (boolean | null)[]): { yes: number; of: number } => ({ yes: all.filter((x) => x === true).length, of: all.filter((x) => x != null).length });
