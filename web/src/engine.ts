// Turns a lender's CSV into a report, entirely in the browser. src/credit_risk/report.py is the reference version:
// both are tested against the same expected report in src/fixtures.
import type { GroupRow, Mapping, Report } from "./report";

const CUTOFFS = Array.from({ length: 99 }, (_, i) => (i + 1) / 100);
const MAX_BYTES = 20 * 1024 * 1024;
const [MIN_ROWS, MAX_ROWS] = [500, 200_000];
const MIN_EACH_OUTCOME = 30;
const MIN_GROUP = 200; // smaller groups give noisy rates and could point to individuals, so only their size is shown
const MAX_GROUPS = 12;
const MAX_REASONS = 50; // more than this looks like free text, which may hold personal details
const EMPTY = new Set(["", "NA", "N/A", "n/a", "NaN", "nan", "null", "NULL", "None"]);

/** The file cannot be used. The message never quotes a value from the file. */
export class BadUpload extends Error {}

/** Rows of a CSV. Handles quoted commas, quotes and line breaks. */
export function parseCsv(text: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let quoted = false;
  const endRow = () => {
    row.push(cell);
    if (row.length > 1 || row[0] !== "") rows.push(row);
    [row, cell] = [[], ""];
  };
  for (let i = text.charCodeAt(0) === 0xfeff ? 1 : 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c !== '"') cell += c;
      else if (text[i + 1] === '"') { cell += '"'; i++; }
      else quoted = false;
    } else if (c === '"' && cell === "") quoted = true;
    else if (c === ",") { row.push(cell); cell = ""; }
    else if (c === "\n") endRow();
    else if (c === "\r") { if (text[i + 1] !== "\n") endRow(); }
    else cell += c;
  }
  if (quoted) throw new BadUpload("The file has a quote mark that is never closed.");
  if (cell !== "" || row.length) endRow();
  return rows;
}

type Table = { y: number[]; p: number[]; groups: string[][]; reasons: (string | null)[][] };

const toNumber = (s: string | null) => (s === null || s.trim() === "" ? NaN : Number(s));

export function readTable(text: string, m: Mapping): Table {
  const [header, ...rows] = parseCsv(text);
  const wanted = [m.outcome, m.score, ...m.groups, ...m.reasons];
  if (new Set(wanted).size !== wanted.length) throw new BadUpload("Each column can only be used once.");
  if (!header || rows.some((r) => r.length > header.length)) throw new BadUpload("Some rows have more values than there are column names. Check that the file is a CSV.");
  const repeated = wanted.filter((c) => header.indexOf(c) !== header.lastIndexOf(c));
  if (repeated.length) throw new BadUpload(`More than one column is called: ${repeated.join(", ")}.`);
  const missing = wanted.filter((c) => !header.includes(c));
  if (missing.length) throw new BadUpload(`The file has no column called: ${missing.join(", ")}.`);
  if (rows.length < MIN_ROWS || rows.length > MAX_ROWS)
    throw new BadUpload(`The file has ${rows.length.toLocaleString("en-IN")} customers. Use between ${MIN_ROWS} and ${MAX_ROWS.toLocaleString("en-IN")}.`);

  const column = (name: string) => {
    const at = header.indexOf(name);
    return rows.map((r) => (EMPTY.has(r[at] ?? "") ? null : r[at]));
  };
  const y = column(m.outcome).map(toNumber);
  if (!y.every((v) => v === 0 || v === 1)) throw new BadUpload(`Every value in '${m.outcome}' must be 1 (did not pay) or 0 (paid).`);
  const bad = y.filter((v) => v === 1).length;
  if (Math.min(bad, y.length - bad) < MIN_EACH_OUTCOME)
    throw new BadUpload(`The file needs at least ${MIN_EACH_OUTCOME} customers who paid and ${MIN_EACH_OUTCOME} who did not.`);
  const p = column(m.score).map(toNumber);
  if (!p.every((v) => v >= 0 && v <= 1)) throw new BadUpload(`Every value in '${m.score}' must be a risk between 0 and 1, for example 0.18 for 18%.`);
  const reasons = m.reasons.map(column);
  if (new Set(reasons.flat().filter((v) => v !== null)).size > MAX_REASONS)
    throw new BadUpload(`The reason columns hold more than ${MAX_REASONS} different reasons. Use short, fixed reasons.`);
  return { y, p, groups: m.groups.map((g) => groupLabels(column(g), g)), reasons };
}

function groupLabels(values: (string | null)[], name: string): string[] {
  const given = values.filter((v) => v !== null);
  let labels = values;
  if (new Set(given).size > MAX_GROUPS) {
    const ages = given.map(toNumber);
    if (!/age/i.test(name) || !ages.every((a) => a >= 0 && a <= 130))
      throw new BadUpload(`'${name}' has more than ${MAX_GROUPS} different values. Use a column with a few groups.`);
    labels = values.map((v) => (v === null ? null : ageBand(Number(v))));
  }
  return labels.map((v) => v ?? "Not given");
}

const ageBand = (age: number) => (age < 25 ? "<25" : age < 35 ? "25-34" : age < 45 ? "35-44" : age < 60 ? "45-59" : "60+");

/** How many of these scores are at or above each cut-off. */
function declinedAt(p: number[]): number[] {
  const sorted = Float64Array.from(p).sort();
  let i = 0;
  return CUTOFFS.map((cut) => {
    while (i < sorted.length && sorted[i] < cut) i++;
    return sorted.length - i;
  });
}

/** AUC (ties count half) and KS, from one pass over the scores from high to low. */
function ranking(y: number[], p: number[], order: number[]) {
  const bad = y.reduce((a, b) => a + b, 0);
  const good = y.length - bad;
  let [seenBad, seenGood, area, ks] = [0, 0, 0, 0];
  for (let i = order.length - 1; i >= 0; ) {
    const score = p[order[i]];
    let [b, g] = [0, 0];
    for (; i >= 0 && p[order[i]] === score; i--) y[order[i]] ? b++ : g++;
    area += g * (seenBad + b / 2);
    seenBad += b;
    seenGood += g;
    ks = Math.max(ks, seenBad / bad - seenGood / good);
  }
  return { auc: area / (bad * good), ks };
}

const mean = (v: number[]) => v.reduce((a, b) => a + b, 0) / v.length;

function calibration(y: number[], p: number[], order: number[], bins = 10) {
  const [size, extra] = [Math.floor(order.length / bins), order.length % bins];
  let start = 0;
  return Array.from({ length: bins }, (_, b) => {
    const slice = order.slice(start, (start += size + (b < extra ? 1 : 0)));
    return { predicted: mean(slice.map((i) => p[i])), actual: mean(slice.map((i) => y[i])), n: slice.length };
  });
}

function histogram(p: number[]): number[] {
  const counts = new Array<number>(20).fill(0);
  for (const v of p) {
    let i = Math.min(19, Math.floor(v * 20));
    if (v < i * 0.05) i--; // floating point can land one bar off at an edge
    else if (i < 19 && v >= (i + 1) * 0.05) i++;
    counts[i]++;
  }
  return counts;
}

function groupTable(y: number[], p: number[], labels: string[]): GroupRow[] {
  const members = new Map<string, number[]>();
  labels.forEach((g, i) => members.get(g)?.push(i) ?? members.set(g, [i]));
  return [...members].sort((a, b) => b[1].length - a[1].length).map(([name, at]) => {
    const payers = at.filter((i) => y[i] === 0);
    if (at.length < MIN_GROUP || !payers.length) return { name, n: at.length };
    return {
      name,
      n: at.length,
      approval_rate: declinedAt(at.map((i) => p[i])).map((d) => 1 - d / at.length),
      wrongly_declined_rate: declinedAt(payers.map((i) => p[i])).map((d) => d / payers.length),
    };
  });
}

function reasonTable(p: number[], columns: (string | null)[][]) {
  const scores = new Map<string, number[]>();
  p.forEach((score, i) => {
    const given = new Set(columns.map((c) => c[i]).filter((v) => v !== null));
    for (const r of given) scores.get(r)?.push(score) ?? scores.set(r, [score]);
  });
  return [...scores].map(([reason, s]) => ({ reason, declined: declinedAt(s) }));
}

export function buildReport({ y, p, groups, reasons }: Table, m: Mapping): Report {
  const order = p.map((_, i) => i).sort((a, b) => p[a] - p[b]);
  const paid = p.filter((_, i) => y[i] === 0);
  const defaulted = p.filter((_, i) => y[i] === 1);
  return {
    rows: y.length,
    default_rate: defaulted.length / y.length,
    metrics: { ...ranking(y, p, order), brier: mean(p.map((v, i) => (v - y[i]) ** 2)) },
    calibration: calibration(y, p, order),
    histogram: { paid: histogram(paid), defaulted: histogram(defaulted) },
    cutoffs: CUTOFFS,
    declined: declinedAt(p),
    wrongly_declined: declinedAt(paid),
    missed_defaulters: declinedAt(defaulted).map((d) => defaulted.length - d),
    groups: groups.map((labels, i) => ({ column: m.groups[i], groups: groupTable(y, p, labels) })),
    reasons: reasonTable(p, reasons),
    min_group: MIN_GROUP,
  };
}

export async function makeReport(file: File, m: Mapping): Promise<Report> {
  if (file.size > MAX_BYTES) throw new BadUpload(`The file is larger than ${MAX_BYTES / 1024 ** 2} MB.`);
  let text: string;
  try {
    text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
  } catch {
    throw new BadUpload("This does not look like a CSV file saved as UTF-8.");
  }
  return buildReport(readTable(text, m), m);
}
