import { useMemo, useState } from "react";
import { Ready } from "@/components/ui";
import { build, day, num, useRows } from "@/lib/queries";
import { BeforeRace } from "@/pages/BeforeRace";
import { Decisions } from "@/pages/Decisions";
import { Drivers } from "@/pages/Drivers";
import { ExtraStop } from "@/pages/ExtraStop";
import { Protection } from "@/pages/Protection";
import { StopChance } from "@/pages/StopChance";
import { Teams } from "@/pages/Teams";
import { Trust } from "@/pages/Trust";
import { Tyres } from "@/pages/Tyres";

const TABS = ["One more stop", "Before the race", "Stop chance", "Tyres", "Drivers", "Teams", "Trust", "Decisions", "Protection"] as const;
type Tab = (typeof TABS)[number];
const STALE_DAYS = 21; // the same limit as the pipeline's own freshness check

export function App() {
    const [tab, setTab] = useState<Tab>("One more stop");
    const [picked, setPicked] = useState<number>();
    const races = useRows(build("races"));
    const status = useRows(build("data_status"));
    const race = races.rows.find((r) => r["Race key"] === picked) ?? races.rows[0];
    const seasons = useMemo(() => [...new Set(races.rows.map((r) => r.Season as number))], [races.rows]);
    const age = num(status.rows[0]?.["Days since check"]);
    const choose = (key: number) => { setPicked(key); window.scrollTo({ top: 0 }); };

    return (
        <>
            <header className="top">
                <div>
                    <p className="name">Pit Stop Desk</p>
                    {race && (
                        <div className="row">
                            <span className="pair"><label htmlFor="season">Season</label>
                            <select id="season" value={String(race.Season)} onChange={(e) => choose(races.rows.find((r) => String(r.Season) === e.target.value)!["Race key"] as number)}>
                                {seasons.map((s) => <option key={s}>{s}</option>)}
                            </select></span>
                            <span className="pair"><label htmlFor="race">Race</label>
                            <select id="race" value={String(race["Race key"])} onChange={(e) => choose(Number(e.target.value))}>
                                {races.rows.filter((r) => r.Season === race.Season).map((r) => <option key={String(r["Race key"])} value={String(r["Race key"])}>{r.Circuit}, {day(r["Race date"])}</option>)}
                            </select></span>
                        </div>
                    )}
                    <nav aria-label="Pages">{TABS.map((t) => <button key={t} aria-current={t === tab ? "page" : undefined} onClick={() => setTab(t)}>{t}</button>)}</nav>
                </div>
            </header>
            <main>
                {import.meta.env.VITE_SAMPLE === "1" && <p className="notice"><strong>Simulated data.</strong> No figure here is from a real race.</p>}
                {age != null && age > STALE_DAYS && <p className="notice">This data was last refreshed {age} days ago. Newer races may be missing.</p>}
                {tab === "Trust" ? <Trust /> : tab === "Decisions" ? <Decisions /> : tab === "Protection" ? <Protection /> : (
                    <Ready data={races} empty="No races are loaded.">
                        <div className="stack" style={{ gap: "var(--s5)" }}>
                            {/* The key resets a page's inputs when the race changes, so one race's what-if can't leak into another. */}
                            {race && tab === "One more stop" && <ExtraStop key={String(race["Race key"])} race={race} onPick={choose} />}
                            {race && tab === "Before the race" && <BeforeRace circuit={String(race.Circuit)} onPick={(k, look) => { choose(k); if (look) setTab("One more stop"); }} />}
                            {race && tab === "Stop chance" && <StopChance key={String(race["Race key"])} race={race} />}
                            {race && tab === "Tyres" && <Tyres race={race} />}
                            {race && tab === "Drivers" && <Drivers race={race} />}
                            {race && tab === "Teams" && <Teams key={String(race.Season)} season={race.Season as number} onPick={(k) => { choose(k); setTab("Drivers"); }} />}
                        </div>
                    </Ready>
                )}
            </main>
        </>
    );
}
