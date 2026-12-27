import { describe, expect, it } from "vitest";
import { calibrationGap, cheapest, decisions, fairness, findings, greens, guessMapping, headerOf, reasonsAt, target, type Report } from "./report";

const r: Report = {
  rows: 1000,
  default_rate: 0.2,
  metrics: { auc: 0.78, ks: 0.4, brier: 0.14 },
  calibration: [{ predicted: 0.1, actual: 0.12, n: 500 }, { predicted: 0.3, actual: 0.28, n: 500 }],
  histogram: { paid: [800], defaulted: [200] },
  cutoffs: [0.1, 0.2, 0.3],
  declined: [600, 300, 0],
  wrongly_declined: [420, 160, 0],
  missed_defaulters: [20, 60, 200],
  groups: [{ column: "sex", groups: [
    { name: "F", n: 500, approval_rate: [0.5, 0.8, 1], wrongly_declined_rate: [0.4, 0.2, 0] },
    { name: "M", n: 480, approval_rate: [0.3, 0.6, 1], wrongly_declined_rate: [0.5, 0.22, 0] },
    { name: "X", n: 20 },
  ] }],
  reasons: [{ reason: "Late", declined: [300, 200, 0] }, { reason: "High use", declined: [400, 90, 0] }],
  min_group: 200,
};

describe("reading the header", () => {
  it("handles quotes, commas, a byte-order mark and Windows line ends", () => {
    expect(headerOf('\uFEFFdefaulted,"risk, score","say ""hi""",sex\r\n1,0.2,a,F')).toEqual(["defaulted", "risk, score", 'say "hi"', "sex"]);
    expect(headerOf("a,b,\n1,2,")).toEqual(["a", "b"]);
    expect(headerOf("")).toEqual([]);
  });
  it("guesses columns", () => {
    expect(guessMapping(["customer_id", "defaulted", "risk_score", "sex", "age_band", "mileage", "reason_1"])).toEqual({
      outcome: "defaulted", score: "risk_score", groups: ["sex", "age_band"], reasons: ["reason_1"] });
  });
});

describe("numbers that follow the cut-off", () => {
  it("finds the cheapest cut-off for each cost", () => {
    expect(cheapest(r, 5)).toBe(1); // 520, 460, 1000
    expect(cheapest(r, 20)).toBe(0); // 820, 1360, 4000
  });
  it("counts decisions", () => {
    expect(decisions(r, 1)).toEqual({ approved: 700, approvalRate: 0.7, approvedDefaultRate: 60 / 700, wronglyDeclinedRate: 0.2 });
    expect(decisions({ ...r, declined: [1000, 300, 0] }, 0).approvedDefaultRate).toBeNull();
  });
  it("compares only groups that are large enough", () => {
    const f = fairness(r.groups[0].groups, 1)!;
    expect(f.ratio).toBeCloseTo(0.75);
    expect([f.lowest, f.highest]).toEqual(["M", "F"]);
    expect(f.wrongGap).toBeCloseTo(0.02);
    expect(fairness([r.groups[0].groups[0]], 1)).toBeNull();
  });
  it("orders reasons and survives a cut-off with no declines", () => {
    expect(reasonsAt(r, 1).map((x) => x.reason)).toEqual(["Late", "High use"]);
    expect(reasonsAt(r, 2)).toEqual([]);
  });
  it("flags what the numbers show", () => {
    expect(calibrationGap(r)).toBeCloseTo(0.02);
    expect(findings(r, 1).map((f) => f.ok)).toEqual([true, true, false]);
    expect(findings(r, 2).map((f) => f.ok)).toEqual([true, true, true]);
  });
  it("sets a target that does not reward approving everyone at any cost", () => {
    expect(greens(r, 2)).toBe(3);
    expect(target(r, 5)).toBe(2); // the all-green cut-off costs more than twice the cheapest
    expect(target({ ...r, missed_defaulters: [20, 60, 90] }, 5)).toBe(3); // now it is the cheapest
  });
});
