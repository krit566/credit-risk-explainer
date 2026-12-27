import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { BadUpload, buildReport, makeReport, parseCsv, readTable } from "./engine";
import type { Mapping } from "./report";

const read = (name: string) => readFileSync(new URL(`./fixtures/${name}`, import.meta.url), "utf8");
const csv = read("scored.csv");
const m: Mapping = { outcome: "defaulted", score: "risk_score", groups: ["sex", "age"], reasons: ["reason_1", "reason_2"] };
const [head, ...lines] = csv.trim().split("\n");
const withRow = (row: string) => [head, row, ...lines].join("\n");

function expectClose(actual: unknown, expected: unknown, path = "report") {
  if (typeof expected === "number") expect(actual, path).toBeCloseTo(expected, 4);
  else if (expected && typeof expected === "object") {
    expect(Object.keys(actual as object).sort(), path).toEqual(Object.keys(expected).sort());
    for (const [k, v] of Object.entries(expected)) expectClose((actual as Record<string, unknown>)[k], v, `${path}.${k}`);
  } else expect(actual, path).toBe(expected);
}

it("gives the same report as the Python reference", () => {
  expectClose(buildReport(readTable(csv, m), m), JSON.parse(read("expected.json")));
});

it("reads quoted commas, quotes, line breaks and Windows line ends", () => {
  expect(parseCsv('\uFEFFa,b\r\n"x, y","say ""hi""\nthere"\r\n\r\n1,')).toEqual([["a", "b"], ["x, y", 'say "hi"\nthere'], ["1", ""]]);
});

describe("files that cannot be used", () => {
  const cases: [string, string, Mapping, RegExp][] = [
    ["too few rows", [head, ...lines.slice(0, 50)].join("\n"), m, /between 500/],
    ["a percentage score", withRow("0,18,F,30,Late,"), m, /between 0 and 1/],
    ["an empty score", withRow("0,,F,30,Late,"), m, /between 0 and 1/],
    ["a wrong outcome", withRow("2,0.1,F,30,Late,"), m, /must be 1/],
    ["an empty outcome", withRow(",0.1,F,30,Late,"), m, /must be 1/],
    ["a missing column", csv, { ...m, groups: ["region"] }, /no column called: region/],
    ["a column used twice", csv, { ...m, groups: ["risk_score"] }, /only be used once/],
    ["too many values in a row", withRow("0,0.1,F,30,Late,,extra"), m, /more values/],
    ["an open quote", `${csv}"`, m, /never closed/],
    ["nothing", "", m, /column names/],
    ["only good customers", [head, ...lines.map((l) => l.replace(/^1/, "0"))].join("\n"), m, /at least 30/],
    ["an ID as a group", [head, ...lines.map((l, i) => l.replace(/,[FMX],/, `,id${i},`))].join("\n"), m, /different values/],
    ["free text as a reason", [head, ...lines.map((l, i) => l.replace(/[^,]*$/, `note ${i}`))].join("\n"), m, /different reasons/],
  ];
  it.each(cases)("%s", (_, text, mapping, message) => {
    expect(() => readTable(text, mapping)).toThrow(BadUpload);
    expect(() => readTable(text, mapping)).toThrow(message);
  });
  it("a picture and a very large file", async () => {
    await expect(makeReport(new File([new Uint8Array([0x89, 0x50, 0xff, 0xfe])], "a.csv"), m)).rejects.toThrow(/UTF-8/);
    await expect(makeReport(new File([new Uint8Array(21 * 1024 * 1024)], "a.csv"), m)).rejects.toThrow(/20 MB/);
  });
});
