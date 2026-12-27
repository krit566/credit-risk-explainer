// The report's shape, and every calculation that depends on the cut-off or the cost setting.

export type GroupRow = { name: string; n: number; approval_rate?: number[]; wrongly_declined_rate?: number[] };
export type Report = {
  rows: number;
  default_rate: number;
  metrics: { auc: number; ks: number; brier: number };
  calibration: { predicted: number; actual: number; n: number }[];
  histogram: { paid: number[]; defaulted: number[] };
  cutoffs: number[];
  declined: number[];
  wrongly_declined: number[];
  missed_defaulters: number[];
  groups: { column: string; groups: GroupRow[] }[];
  reasons: { reason: string; declined: number[] }[];
  min_group: number;
};

export type Mapping = { outcome: string; score: string; groups: string[]; reasons: string[] };
export type Finding = { ok: boolean; title: string; detail: string };

export const pct = (x: number, digits = 0) => `${(100 * x).toFixed(digits)}%`;
export const count = (x: number) => x.toLocaleString("en-IN");

/** A column name as words: age_band becomes "age band". */
export const plain = (column: string) => column.replace(/_/g, " ");

/** Column names from the first line of a CSV, including quoted names. */
export function headerOf(text: string): string[] {
  const line = text.replace(/^\uFEFF/, "").split(/\r?\n/, 1)[0];
  const cells = line.match(/("([^"]|"")*"|[^,]*)(,|$)/g) ?? [];
  const names = cells.map((c) => c.replace(/,$/, "").replace(/^"|"$/g, "").replace(/""/g, '"'));
  if (!line.endsWith(",")) names.pop(); // the pattern matches once more at the end of the line
  return names.filter((n) => n.trim() !== "");
}

/** A first guess at which column is which. The person can change it. */
export function guessMapping(columns: string[]): Mapping {
  const find = (pattern: RegExp) => columns.find((c) => pattern.test(c)) ?? "";
  const outcome = find(/default|outcome|target|bad_?flag|npa/i);
  const score = columns.find((c) => c !== outcome && /score|prob|risk|^pd$/i.test(c)) ?? "";
  const rest = columns.filter((c) => c !== outcome && c !== score);
  return {
    outcome,
    score,
    reasons: rest.filter((c) => /reason/i.test(c)).slice(0, 6),
    groups: rest.filter((c) => /^(sex|gender|age|age_?(band|group)|education|marriage|marital(_status)?|region|state)$/i.test(c)).slice(0, 6),
  };
}

export const costAt = (r: Report, i: number, ratio: number) =>
  (ratio * r.missed_defaulters[i] + r.wrongly_declined[i]) / r.rows;

/** Index of the cut-off with the lowest cost, when one missed defaulter costs `ratio` wrongly declined payers. */
export function cheapest(r: Report, ratio: number): number {
  let best = 0;
  r.cutoffs.forEach((_, i) => {
    if (costAt(r, i, ratio) < costAt(r, best, ratio)) best = i;
  });
  return best;
}

export function decisions(r: Report, i: number) {
  const approved = r.rows - r.declined[i];
  const payers = Math.round(r.rows * (1 - r.default_rate));
  return {
    approved,
    approvalRate: approved / r.rows,
    approvedDefaultRate: approved ? r.missed_defaulters[i] / approved : null,
    wronglyDeclinedRate: r.wrongly_declined[i] / payers,
  };
}

/** Lowest approval rate divided by the highest, and the gap in wrong declines, over groups that are large enough. */
export function fairness(groups: GroupRow[], i: number) {
  const big = groups.filter((g) => g.approval_rate && g.wrongly_declined_rate);
  if (big.length < 2) return null;
  const byRate = [...big].sort((a, b) => a.approval_rate![i] - b.approval_rate![i]);
  const [low, high] = [byRate[0], byRate[byRate.length - 1]];
  const wrong = big.map((g) => g.wrongly_declined_rate![i]);
  const top = high.approval_rate![i];
  return { ratio: top > 0 ? low.approval_rate![i] / top : null, lowest: low.name, highest: high.name, wrongGap: Math.max(...wrong) - Math.min(...wrong) };
}

/** Average distance between predicted and actual risk, weighted by customers. */
export const calibrationGap = (r: Report) =>
  r.calibration.reduce((sum, b) => sum + Math.abs(b.predicted - b.actual) * b.n, 0) / r.rows;

export function reasonsAt(r: Report, i: number) {
  return r.reasons
    .map((x) => ({ reason: x.reason, n: x.declined[i], share: r.declined[i] ? x.declined[i] / r.declined[i] : 0 }))
    .filter((x) => x.n > 0)
    .sort((a, b) => b.n - a.n);
}

/** Plain-language checks. The limits are common rules of thumb, not legal tests. */
export function findings(r: Report, i: number): Finding[] {
  const auc = r.metrics.auc;
  const gap = calibrationGap(r);
  const out: Finding[] = [
    {
      ok: auc >= 0.7,
      title: auc >= 0.7 ? "Spots risky customers" : "Struggles to spot risky customers",
      detail: `Given one customer who paid and one who did not, it scores the second one as riskier ${pct(auc)} of the time. We flag anything under 70%.`,
    },
    {
      ok: gap <= 0.03,
      title: gap <= 0.03 ? "Predictions match reality" : "Predictions miss reality",
      detail: `On average the prediction is ${(100 * gap).toFixed(1)} percentage points away. We flag anything over 3.`,
    },
  ];
  for (const { column, groups } of r.groups) {
    const f = fairness(groups, i);
    if (!f || f.ratio === null) {
      out.push({ ok: false, title: `Cannot compare by ${plain(column)}`, detail: `This needs two groups of at least ${r.min_group} customers, and some approvals.` });
      continue;
    }
    const ok = f.ratio >= 0.8 && f.wrongGap <= 0.05;
    out.push({
      ok,
      title: ok ? `Balanced by ${plain(column)}` : `Uneven by ${plain(column)}`,
      detail: `${f.lowest} is approved ${f.ratio.toFixed(2)} times as often as ${f.highest}. Good payers are wrongly declined at rates up to ${(100 * f.wrongGap).toFixed(1)} percentage points apart. We flag a ratio under 0.80 or a gap over 5.`,
    });
  }
  return out;
}

export const greens = (r: Report, i: number) => findings(r, i).filter((f) => f.ok).length;

/** The most checks that can pass at a cut-off costing at most 5% more than the cheapest one. */
export function target(r: Report, ratio: number): number {
  const limit = 1.05 * costAt(r, cheapest(r, ratio), ratio);
  return Math.max(...r.cutoffs.map((_, i) => (costAt(r, i, ratio) <= limit ? greens(r, i) : 0)));
}
