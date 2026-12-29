/**
 * What stops this app sending data out, and what makes hidden text harmless.
 *
 * Fabric's outbound access protection doesn't cover Fabric Apps, so the browser does the job here. The rule is a
 * Content Security Policy added in vite.config.ts. This file lets a person see that rule work instead of trusting a claim.
 */

/** Never a real address: ".invalid" is reserved and can't exist. So the test is harmless even if a rule were missing. */
const NOWHERE = "https://leak-test.invalid/";

export interface Route { name: string; blocked: boolean }

/**
 * Try to leave the page in three ways and report what the browser did. Nothing is attached, and no data is read.
 * Only the browser's own "blocked by policy" event counts as blocked. A request that merely fails proves nothing,
 * because an address that doesn't exist fails with or without a rule.
 */
export async function leakTest(wait = 1500): Promise<Route[]> {
    const refused = new Set<string>();
    const note = (e: SecurityPolicyViolationEvent) => { if (e.disposition === "enforce" && e.blockedURI.startsWith(NOWHERE.slice(0, -1))) refused.add(new URL(e.blockedURI).search || e.effectiveDirective); };
    document.addEventListener("securitypolicyviolation", note);
    const tries: [string, () => unknown][] = [
        ["Page code sending a request", () => fetch(`${NOWHERE}?request`, { mode: "no-cors", credentials: "omit" }).catch(() => undefined)],
        ["A message sent in the background", () => navigator.sendBeacon(`${NOWHERE}?background`)],
        ["A picture loaded from another site", () => { const i = document.createElement("img"); i.src = `${NOWHERE}?picture`; }],
    ];
    const out: Route[] = [];
    try {
        for (const [name, go] of tries) {
            refused.clear();
            try { await go(); } catch { /* a refusal can also be thrown; the event decides */ }
            const end = Date.now() + wait;
            while (!refused.size && Date.now() < end) await new Promise((r) => setTimeout(r, 25));
            out.push({ name, blocked: refused.size > 0 });
        }
    } finally {
        document.removeEventListener("securitypolicyviolation", note);
    }
    return out;
}

/**
 * Characters nobody can see but a machine can read: zero-width marks, text-direction switches, invisible tags and
 * control codes. They are used to hide instructions from people. The joiners that emoji and some scripts need are kept.
 */
// eslint-disable-next-line no-control-regex
const UNSEEN = /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f\u00ad\u180e\u200b\u200e\u200f\u202a-\u202e\u2060-\u2064\u2066-\u206f\ufeff\ufff9-\ufffb]|[\u{e0000}-\u{e007f}]|[\u{e0100}-\u{e01ef}]/gu;

export const unseen = (text: string): number => (text.match(UNSEEN) ?? []).length;
export const visible = (text: string): string => text.replace(UNSEEN, "");
