import { useState } from "react";
import { Panel, Ready } from "@/components/ui";
import { build, day, fixed, num, percent, signed, useRows, type Row, type Value } from "@/lib/queries";

const REACH = 5; // places shown either side of zero; every team uses the same scale

/** Who gains places on race day, and whether that is more than luck. One season at a time, because teams change. */
export function Teams({ season, onPick }: { season: number; onPick: (race: number) => void }) {
    const [picked, setPicked] = useState<string>();
    const teams = useRows(build("teams", { SEASON: season })), races = useRows(build("team_races", { SEASON: season }));
    const ranked = [...teams.rows].sort((a, b) => (num(b["Places gained"]) ?? -99) - (num(a["Places gained"]) ?? -99));
    const team = picked ?? String(ranked[0]?.Team ?? "");
    const judged = ranked.filter((r) => num(r["Places gained low"]) != null).length;
    const clear = ranked.filter((r) => r.Call === "Gains places" || r.Call === "Loses places").length;
    return (
        <>
            <Panel title={`Which teams gained places on race day in ${season}?`} note="Each finish is compared with what drivers in the same position after lap 1 usually manage, over all seasons. So a driver who starts first isn’t marked down for having nowhere to go. Mostly, this shows how fast a car is in the race, not how good the tactics were.">
                <Ready data={teams} empty="No results for this season.">
                    <div className="stack">
                        <p>{judged === 0 ? <strong>Too few results yet to judge any team.</strong> : <><strong>{clear === 0 ? "No team stands out." : `${clear} of ${ranked.length} teams ${clear === 1 ? "stands" : "stand"} out.`}</strong> {clear === judged ? "" : "For the rest, the difference could be luck."}</>}</p>
                        <div className="scroll"><table>
                            <thead><tr><th>Team</th><th>Places gained a race, with likely range</th><th className="n">Average</th><th>Verdict</th><th className="n">Average finish</th><th className="n">Finished</th><th className="n">Stops a race</th><th className="n">Under safety car</th></tr></thead>
                            <tbody>{ranked.map((r) => (
                                <tr key={String(r.Team)} className={r.Team === team ? "on" : undefined}>
                                    <td><button className="link" aria-pressed={r.Team === team} onClick={() => setPicked(String(r.Team))}>{r.Team}</button></td>
                                    <td><Range mid={r["Places gained"]} low={r["Places gained low"]} high={r["Places gained high"]} /></td>
                                    <td className="n">{signed(r["Places gained"], 1)}</td><td style={{ whiteSpace: "nowrap" }}>{r.Call}</td>
                                    <td className="n">{fixed(r["Average finish"], 1)}</td><td className="n">{percent(r["Finish rate"])}</td><td className="n">{fixed(r["Stops per finish"], 1)}</td><td className="n">{percent(r["Safety car share"])}</td>
                                </tr>))}
                            </tbody>
                        </table></div>
                        <p className="soft small">Left of the centre line is worse than usual, right is better. The bar shows where the true average probably lies, about 95% of the time. With this many teams, chance alone could still make one stand out now and then.</p>
                    </div>
                </Ready>
            </Panel>
            <Panel title={team ? `${team}, race by race` : "Race by race"} note="Pick a team above. Pick a race to see every driver’s tyre plan.">
                <Ready data={races} empty="No races for this season.">
                    <div className="scroll"><table>
                        <thead><tr><th>Race</th><th>Driver</th><th className="n">After lap 1</th><th className="n">Usual finish</th><th className="n">Finish</th><th className="n">Places gained</th></tr></thead>
                        <tbody>{races.rows.filter((r) => r.Team === team).map((r) => (
                            <tr key={`${r["Race key"]}-${r.Code}`}>
                                <td><button className="link" onClick={() => onPick(r["Race key"] as number)}>{r.Circuit}</button> <span className="soft small">{day(r["Race date"])}</span></td>
                                <td>{r.Code}</td><td className="n">{fixed(r["After lap 1"], 0)}</td><td className="n">{fixed(r["Usual finish"], 1)}</td><td className="n">{outcome(r)}</td><td className="n">{signed(r["Places gained"], 1)}</td>
                            </tr>))}
                        </tbody>
                    </table></div>
                </Ready>
            </Panel>
            <Panel title="How far to trust this">
                <ul className="stack tight" style={{ paddingLeft: "1.2em" }}>
                    <li>A fast car passes slower ones whatever its tactics. Driver, pit work and luck are mixed in, and it can’t separate them.</li>
                    <li>Retirements are left out of places gained and shown under Finished instead.</li>
                    <li>So use it to find races worth studying, not to rank strategists.</li>
                    <li>A stop under a safety car costs less time. A high share can be good timing or plain luck.</li>
                </ul>
            </Panel>
        </>
    );
}

const outcome = (r: Row) => (num(r.Finish) == null ? (r.Result === "Unknown" ? "No result" : r.Result) : fixed(r.Finish, 0));

/** A team's average against zero. Text beside it gives the same figures, so nothing depends on the drawing. */
function Range({ mid, low, high }: { mid: Value; low: Value; high: Value }) {
    const [m, a, b] = [num(mid), num(low), num(high)];
    if (m == null) return null;
    const at = (v: number) => ((Math.max(-REACH, Math.min(REACH, v)) + REACH) / (2 * REACH)) * 100;
    return (
        <div className="range" role="img" aria-label={a == null || b == null ? "Too few results for a range" : `Likely between ${signed(a, 1)} and ${signed(b, 1)} places`}>
            <i className="range-zero" />
            {a != null && b != null && <i className="range-bar" data-clear={a > 0 || b < 0 ? "yes" : undefined} style={{ left: `${at(a)}%`, width: `${at(b) - at(a)}%` }} />}
            <i className="range-mid" style={{ left: `${at(m)}%` }} />
        </div>
    );
}
