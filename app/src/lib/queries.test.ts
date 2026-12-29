import { describe, expect, it } from "vitest";
import { build, toRows } from "./queries";

describe("build", () => {
    it("fills every placeholder and turns inputs into whole tenths and thousandths", () => {
        const q = build("extra_stop", { RACE: 9912, FROM_STOPS: 1 }, { pitLoss: 23.4, wear: 0.085 });
        expect(q).not.toContain("{{");
        expect(q).toContain("TREATAS ( { 234 }, 'What-if pit loss'[Tenths] )");
        expect(q).toContain("TREATAS ( { 85 }, 'What-if wear'[Thousandths] )");
    });
    it("adds no what-if filter unless the user entered something", () => {
        expect(build("extra_stop", { RACE: 1, FROM_STOPS: 1 })).not.toContain("What-if pit loss");
    });
    it("refuses anything but whole numbers, so typed text can't become DAX", () => {
        expect(() => build("race_desk", { RACE: 1.5 })).toThrow("whole number");
        expect(() => build("race_desk", { RACE: NaN })).toThrow("whole number");
        expect(() => build("race_desk", { RACE: "1 } )" as unknown as number })).toThrow("whole number");
        expect(() => build("nope")).toThrow("Unknown query");
    });
});

it("names columns by their last part and keeps blanks", () => {
    expect(toRows({ columns: [{ name: "Race[Season]" }, { name: "[Calls made]" }], rows: [[2025, undefined]] })).toEqual([{ Season: 2025, "Calls made": null }]);
});
