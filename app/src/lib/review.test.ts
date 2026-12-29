import { expect, test } from "vitest";
import { review, tally } from "./review";

const races = [{ Circuit: "Alpha", Season: 2026, "Typical stops": 2 }, { Circuit: "Wet", Season: 2026, "Typical stops": null }];
const d = { race: "Alpha 2026", question: "A second stop?", callShown: "Does not pay off", choice: "Make the stop" };

test("compares a choice with the app and with teams", () => {
    expect(review(d, races)).toEqual({ withApp: false, withTeams: true, teams: 2 });
    expect(review({ ...d, choice: "Don’t make the stop" }, races)).toEqual({ withApp: true, withTeams: false, teams: 2 });
    expect(review({ ...d, question: "A third stop?" }, races).withTeams).toBe(false);
});

test("doesn't score what can't be compared", () => {
    expect(review({ ...d, choice: "Wait for more information" }, races)).toMatchObject({ withApp: null, withTeams: null });
    expect(review({ ...d, callShown: "Too close to call" }, races).withApp).toBeNull();
    expect(review({ ...d, race: "Wet 2026" }, races).withTeams).toBeNull();
    expect(review({ ...d, race: "Gone 2020" }, races).withTeams).toBeNull();
    expect(tally([true, null, false])).toEqual({ yes: 1, of: 2 });
});
