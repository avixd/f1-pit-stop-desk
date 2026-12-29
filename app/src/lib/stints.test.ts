import { describe, expect, it } from "vitest";
import { listed, stints, stopLaps } from "./stints";

const lap = (Lap: number, Tyre: string | null, change = 0) => ({ Lap, Tyre, "Tyre change": change });

describe("stints", () => {
    it("starts a new run after a stop, even onto the same kind of tyre", () => {
        const laps = [lap(1, "Hard"), lap(2, "Hard", 1), lap(3, "Hard"), lap(4, "Hard")];
        expect(stints(laps)).toEqual([{ tyre: "Hard", from: 1, to: 2 }, { tyre: "Hard", from: 3, to: 4 }]);
        expect(stopLaps(laps)).toEqual([2]);
    });
    it("doesn't depend on the order rows arrive in, and leaves the caller's rows alone", () => {
        const laps = [lap(3, "Soft"), lap(1, "Medium"), lap(2, "Medium", 1)];
        expect(stints(laps).map((s) => s.tyre)).toEqual(["Medium", "Soft"]);
        expect(laps[0].Lap).toBe(3);
    });
    it("shows an unknown tyre as unknown and copes with a missing lap", () => {
        expect(stints([lap(1, null), lap(3, null)])).toEqual([{ tyre: "Unknown", from: 1, to: 3 }]);
        expect(stints([])).toEqual([]);
    });
});

it("lists laps the way a person would", () => {
    expect([listed([]), listed([18]), listed([18, 40]), listed([12, 30, 45])]).toEqual(["", "18", "18 and 40", "12, 30 and 45"]);
});
