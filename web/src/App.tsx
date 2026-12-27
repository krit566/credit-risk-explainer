import { type DragEvent, useRef, useState } from "react";
import { Bars, CalibrationChart, ScoreChart } from "./charts";
import { BadUpload, makeReport } from "./engine";
import { cheapest, costAt, count, decisions, fairness, findings, guessMapping, headerOf, type Mapping, pct, plain, reasonsAt, type Report } from "./report";

const GAME_URL = "https://krit566-credit-risk-explainer-appstreamlit-app-kpk2x9.streamlit.app";

type Loaded = { file: File; columns: string[]; mapping: Mapping };

export default function App() {
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await work();
    } catch (e) {
      if (!(e instanceof BadUpload)) console.error(e);
      setError(e instanceof BadUpload ? e.message : "Something went wrong while reading the file. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  async function load(file: File): Promise<Loaded> {
    const columns = headerOf(await file.slice(0, 64_000).text());
    if (columns.length < 2) throw new BadUpload("This does not look like a CSV file with column names in the first line.");
    const next = { file, columns, mapping: guessMapping(columns) };
    setLoaded(next);
    setReport(null);
    return next;
  }

  const make = (l: Loaded) => run(async () => setReport(await makeReport(l.file, l.mapping)));
  const sample = () => run(async () => {
    const res = await fetch("/sample_scores.csv");
    if (!res.ok) throw new BadUpload("The sample file could not be loaded.");
    const l = await load(new File([await res.blob()], "sample_scores.csv"));
    setReport(await makeReport(l.file, l.mapping));
  });
  const restart = () => { setLoaded(null); setReport(null); setError(""); };

  return (
    <>
      <header>
        <div>
          <h1>Lender model report</h1>
          <p>Check a credit model for accuracy, fairness and decline reasons.</p>
        </div>
        {loaded && <button className="quiet no-print" onClick={restart}>Check another file</button>}
      </header>
      <main>
        {error && <p className="error" role="alert">{error}</p>}
        {!loaded && <Upload busy={busy} onFile={(f) => run(async () => void (await load(f)))} onSample={sample} />}
        {loaded && !report && <Columns loaded={loaded} busy={busy} onChange={(mapping) => setLoaded({ ...loaded, mapping })} onMake={() => make(loaded)} />}
        {loaded && report && <ReportView r={report} name={loaded.file.name} />}
      </main>
      <footer className="no-print">
        New to credit models? <a href={GAME_URL} target="_blank" rel="noreferrer">Play Credit Quest</a>, a game about how a lender decides, explains and stays fair.
      </footer>
    </>
  );
}

function Upload({ busy, onFile, onSample }: { busy: boolean; onFile: (f: File) => void; onSample: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const drop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    if (e.dataTransfer.files[0]) onFile(e.dataTransfer.files[0]);
  };
  return (
    <section className="card upload">
      <div className={`drop ${over ? "over" : ""}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}>
        <h2>Add your model's results</h2>
        <p>Drop a CSV file here, with one row for each past customer.</p>
        <div className="row">
          <button disabled={busy} onClick={() => input.current?.click()}>Choose a file</button>
          <button className="quiet" disabled={busy} onClick={onSample}>{busy ? "Working..." : "Try the sample file"}</button>
        </div>
        <input ref={input} type="file" accept=".csv,text/csv" hidden onChange={(e) => { if (e.target.files?.[0]) onFile(e.target.files[0]); e.target.value = ""; }} />
      </div>
      <table>
        <caption>What the file needs</caption>
        <tbody>
          <tr><th>What happened</th><td>1 if the customer did not pay, 0 if they paid</td></tr>
          <tr><th>Risk score</th><td>The model's prediction, from 0 to 1</td></tr>
          <tr><th>Groups (optional)</th><td>Such as sex or age band, to check fairness</td></tr>
          <tr><th>Reasons (optional)</th><td>Up to six columns with the reasons given for a decline</td></tr>
        </tbody>
      </table>
      <p className="muted">Your file stays in this browser. It is not uploaded or saved. Even so, leave out names, phone numbers and IDs.</p>
      <p className="muted">Sample file: <a href="https://archive.ics.uci.edu/dataset/350/default+of+credit+card+clients" target="_blank" rel="noreferrer">UCI Default of Credit Card Clients</a> (Yeh and Lien, 2009), CC BY 4.0, with scores and reasons added by this project's model.</p>
    </section>
  );
}

function Columns({ loaded, busy, onChange, onMake }: { loaded: Loaded; busy: boolean; onChange: (m: Mapping) => void; onMake: () => void }) {
  const { columns, mapping: m } = loaded;
  const pick = (key: "outcome" | "score", label: string) => (
    <label>{label}
      <select value={m[key]} onChange={(e) => {
        const v = e.target.value;
        onChange({ ...m, [key]: v, groups: m.groups.filter((c) => c !== v), reasons: m.reasons.filter((c) => c !== v) });
      }}>
        <option value="">Choose a column</option>
        {columns.map((c) => <option key={c}>{c}</option>)}
      </select>
    </label>
  );
  const toggles = (key: "groups" | "reasons", other: "groups" | "reasons", label: string) => (
    <fieldset>
      <legend>{label}</legend>
      <div className="chips">
        {columns.filter((c) => c !== m.outcome && c !== m.score).map((c) => {
          const on = m[key].includes(c);
          return (
            <label key={c} className={on ? "chip on" : "chip"}>
              <input type="checkbox" checked={on} disabled={!on && m[key].length >= 6}
                onChange={() => onChange({ ...m, [key]: on ? m[key].filter((v) => v !== c) : [...m[key], c], [other]: m[other].filter((v) => v !== c) })} />{c}
            </label>
          );
        })}
      </div>
    </fieldset>
  );
  const ready = m.outcome && m.score && m.outcome !== m.score;
  return (
    <section className="card">
      <h2>Which column is which?</h2>
      <p className="muted">We made a first guess for {loaded.file.name}. Only the columns you choose are used.</p>
      <div className="row">{pick("outcome", "What happened (1 did not pay, 0 paid)")}{pick("score", "Risk score (0 to 1)")}</div>
      {toggles("groups", "reasons", "Groups to check for fairness")}
      {toggles("reasons", "groups", "Decline reasons")}
      <button disabled={busy || !ready} onClick={onMake}>{busy ? "Working..." : "Make the report"}</button>
    </section>
  );
}

function ReportView({ r, name }: { r: Report; name: string }) {
  const [ratio, setRatio] = useState(5);
  const [index, setIndex] = useState(() => cheapest(r, 5));
  const [column, setColumn] = useState(0);
  const d = decisions(r, index);
  const best = cheapest(r, ratio);
  const checks = findings(r, index);
  const flagged = checks.filter((c) => !c.ok).length;
  const reasons = reasonsAt(r, index);
  const group = r.groups[column];
  const fair = group && fairness(group.groups, index);

  return (
    <>
      <div className="title-row">
        <div>
          <h2>{flagged === 0 ? "No issues flagged" : `${flagged} of ${checks.length} checks need a look`}</h2>
          <p className="muted">{name}, {count(r.rows)} customers, {pct(r.default_rate, 1)} did not pay. Report made on {new Date().toLocaleDateString("en-IN", { dateStyle: "long" })} at a {pct(r.cutoffs[index])} cut-off.</p>
        </div>
        <button className="quiet no-print" onClick={() => window.print()}>Print or save as PDF</button>
      </div>

      <section className="checks">
        {checks.map((c) => (
          <article key={c.title} className={`card check ${c.ok ? "ok" : "look"}`}>
            <h3><span aria-hidden="true">{c.ok ? "✓" : "!"}</span>{c.title}</h3>
            <p>{c.detail}</p>
          </article>
        ))}
      </section>

      <section className="card">
        <h2>Who gets approved</h2>
        <p className="muted no-print">Drag the cut-off. Customers at or above it are declined, and the whole report follows.</p>
        <ScoreChart r={r} index={index} onChange={setIndex} />
        <dl className="tiles">
          <div><dt>Approved</dt><dd>{pct(d.approvalRate)}</dd></div>
          <div><dt>Approved who did not pay</dt><dd>{d.approvedDefaultRate === null ? "None approved" : pct(d.approvedDefaultRate, 1)}</dd></div>
          <div><dt>Good payers wrongly declined</dt><dd>{pct(d.wronglyDeclinedRate, 1)}</dd></div>
        </dl>
        <div className="cost">
          <label><span>One customer who does not pay costs as much as <b>{ratio}</b> wrongly declined good {ratio === 1 ? "payer" : "payers"}</span>
            <input type="range" min={1} max={20} value={ratio} onChange={(e) => setRatio(Number(e.target.value))} />
          </label>
          <p>{best === index ? "This is the cheapest cut-off for that cost." : `The cheapest cut-off is ${pct(r.cutoffs[best])}. Yours costs ${pct(costAt(r, index, ratio) / costAt(r, best, ratio) - 1)} more.`}</p>
          {best !== index && <button className="quiet no-print" onClick={() => setIndex(best)}>Use {pct(r.cutoffs[best])}</button>}
        </div>
      </section>

      <div className="two">
        {group && (
          <section className="card">
            <h2>Approval rate by group</h2>
            <div className="tabs no-print">
              {r.groups.map((g, i) => <button key={g.column} aria-pressed={i === column} onClick={() => setColumn(i)}>{plain(g.column)}</button>)}
            </div>
            <p className="print-only">Group: {plain(group.column)}</p>
            <Bars rows={group.groups.filter((g) => g.approval_rate).map((g) => ({ label: g.name, value: g.approval_rate![index], note: `${count(g.n)} customers` }))} />
            {fair && <p>Good payers are wrongly declined at rates up to {(100 * fair.wrongGap).toFixed(1)} percentage points apart.</p>}
            {group.groups.some((g) => !g.approval_rate) && (
              <p className="muted">Not shown, because there are fewer than {r.min_group} customers or nobody paid: {group.groups.filter((g) => !g.approval_rate).map((g) => `${g.name} (${g.n})`).join(", ")}.</p>
            )}
          </section>
        )}
        {r.reasons.length > 0 && (
          <section className="card">
            <h2>Why customers are declined</h2>
            <p className="muted">Share of the {count(r.declined[index])} declined customers given each reason. One customer can have several.</p>
            {reasons.length ? <Bars rows={reasons.slice(0, 8).map((x) => ({ label: x.reason, value: x.share, note: `${count(x.n)} customers` }))} /> : <p>Nobody is declined at this cut-off.</p>}
            {reasons.length > 8 && <p className="muted">{reasons.length - 8} less common reasons are not shown.</p>}
          </section>
        )}
      </div>

      <section className="card">
        <h2>Does predicted risk match what happened?</h2>
        <p className="muted">Customers are split into ten equal groups, from lowest to highest predicted risk.</p>
        <CalibrationChart r={r} />
        <details>
          <summary>See the numbers</summary>
          <table>
            <thead><tr><th>Customers</th><th>Predicted</th><th>Actual</th></tr></thead>
            <tbody>{r.calibration.map((b, i) => <tr key={i}><td>{count(b.n)}</td><td>{pct(b.predicted, 1)}</td><td>{pct(b.actual, 1)}</td></tr>)}</tbody>
          </table>
          <p className="muted">For your risk team: ROC-AUC {r.metrics.auc.toFixed(3)}, KS {r.metrics.ks.toFixed(3)}, Brier score {r.metrics.brier.toFixed(3)}.</p>
        </details>
      </section>
      <p className="muted">The limits used in the checks are common rules of thumb. This report does not replace an independent validation or legal advice.</p>
    </>
  );
}
