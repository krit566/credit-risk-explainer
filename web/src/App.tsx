import { type DragEvent, useEffect, useRef, useState } from "react";
import { Bars, CalibrationChart, ScoreChart } from "./charts";
import { BadUpload, makeReport } from "./engine";
import { cheapest, costAt, count, decisions, fairness, findings, guessMapping, headerOf, type Mapping, pct, plain, reasonsAt, target, type Report } from "./report";

const GAME_URL = "https://credit-quest-krit566.streamlit.app";

type Loaded = { file: File; columns: string[]; mapping: Mapping; demo: boolean };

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

  async function load(file: File, demo = false): Promise<Loaded> {
    const columns = headerOf(await file.slice(0, 64_000).text());
    if (columns.length < 2) throw new BadUpload("This does not look like a CSV file with column names in the first line.");
    const next = { file, columns, mapping: guessMapping(columns), demo };
    setLoaded(next);
    setReport(null);
    return next;
  }

  const make = (l: Loaded) => run(async () => setReport(await makeReport(l.file, l.mapping)));
  const sample = () => run(async () => {
    const res = await fetch("/sample_scores.csv");
    if (!res.ok) throw new BadUpload("The sample file could not be loaded.");
    const l = await load(new File([await res.blob()], "sample_scores.csv"), true);
    setReport(await makeReport(l.file, l.mapping));
  });
  const restart = () => { setLoaded(null); setReport(null); setError(""); };

  return (
    <>
      <header>
        <div>
          <h1>Lender model report</h1>
          <p>Is your credit AI accurate and fair?</p>
        </div>
        {loaded && <button className="quiet no-print" onClick={restart}>Start over</button>}
      </header>
      <main>
        {error && <p className="error" role="alert">{error}</p>}
        {!loaded && <Upload busy={busy} onFile={(f) => run(async () => void (await load(f)))} onSample={sample} />}
        {loaded && !report && <Columns loaded={loaded} busy={busy} onChange={(mapping) => setLoaded({ ...loaded, mapping })} onMake={() => make(loaded)} />}
        {loaded && report && <ReportView r={report} name={loaded.file.name} demo={loaded.demo} />}
      </main>
      <footer className="no-print">
        New to this? <a href={GAME_URL} target="_blank" rel="noreferrer">💜 Play Credit Quest</a>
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
        <div className="big" aria-hidden="true">📊</div>
        <h2>Test a credit AI in one minute</h2>
        <div className="row center">
          <button className="large" disabled={busy} onClick={onSample}>{busy ? "Working..." : "▶ Try the demo"}</button>
          <button className="quiet large" disabled={busy} onClick={() => input.current?.click()}>Use my file</button>
        </div>
        <p className="muted">🔒 Your file stays on your device.</p>
        <input ref={input} type="file" accept=".csv,text/csv" hidden onChange={(e) => { if (e.target.files?.[0]) onFile(e.target.files[0]); e.target.value = ""; }} />
      </div>
      <details>
        <summary>What goes in my file?</summary>
        <p>A CSV with one row for each past customer. Leave out names, phone numbers and IDs.</p>
        <table>
          <tbody>
            <tr><th>What happened</th><td>1 did not pay, 0 paid</td></tr>
            <tr><th>Risk score</th><td>0 to 1</td></tr>
            <tr><th>Groups (optional)</th><td>Such as sex or age band</td></tr>
            <tr><th>Reasons (optional)</th><td>Up to six columns</td></tr>
          </tbody>
        </table>
      </details>
      <p className="muted">Demo data: <a href="https://archive.ics.uci.edu/dataset/350/default+of+credit+card+clients" target="_blank" rel="noreferrer">UCI Default of Credit Card Clients</a> (Yeh and Lien, 2009), CC BY 4.0, with scores and reasons added.</p>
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
      <p className="muted">Here is our guess. Tap to fix it.</p>
      <div className="row">{pick("outcome", "What happened (1 did not pay, 0 paid)")}{pick("score", "Risk score (0 to 1)")}</div>
      {toggles("groups", "reasons", "Groups to check for fairness")}
      {toggles("reasons", "groups", "Decline reasons")}
      <button disabled={busy || !ready} onClick={onMake}>{busy ? "Working..." : "Make the report"}</button>
    </section>
  );
}

function ReportView({ r, name, demo }: { r: Report; name: string; demo: boolean }) {
  const [ratio, setRatio] = useState(5);
  // The demo starts at a plain 50%, which leaves something to improve. A real report starts at the cheapest line.
  const [index, setIndex] = useState(() => (demo ? 49 : cheapest(r, 5)));
  const [column, setColumn] = useState(0);
  const d = decisions(r, index);
  const best = cheapest(r, ratio);
  const checks = findings(r, index);
  const green = checks.filter((c) => c.ok).length;
  const goal = target(r, ratio);
  const extra = costAt(r, index, ratio) / costAt(r, best, ratio) - 1;
  const won = green >= goal && extra <= 0.05;
  const reasons = reasonsAt(r, index);
  const group = r.groups[column];
  const fair = group && fairness(group.groups, index);

  // A printed report shows everything, also the parts that are closed on screen
  useEffect(() => {
    let opened: HTMLDetailsElement[] = [];
    const open = () => { opened = [...document.querySelectorAll<HTMLDetailsElement>("details:not([open])")]; opened.forEach((d) => { d.open = true; }); };
    const close = () => opened.forEach((d) => { d.open = false; });
    window.addEventListener("beforeprint", open);
    window.addEventListener("afterprint", close);
    return () => { window.removeEventListener("beforeprint", open); window.removeEventListener("afterprint", close); };
  }, []);

  return (
    <>
      <div className="title-row">
        <div>
          <h2 className="no-print">👆 Drag the line. How green can you get?</h2>
          <h2 className="print-only">{green} of {checks.length} checks passed</h2>
          <p className="muted print-only">{name}, {count(r.rows)} customers, {pct(r.default_rate, 1)} did not pay. Report made on {new Date().toLocaleDateString("en-IN", { dateStyle: "long" })} at a {pct(r.cutoffs[index])} cut-off.</p>
        </div>
        <button className="quiet no-print" onClick={() => window.print()}>🖨️ Save</button>
      </div>

      <section className="card">
        <div className={`goal no-print ${won ? "won" : ""}`} role="status">
          <span className="lamps" aria-hidden="true">{checks.map((c) => <i key={c.title} className={c.ok ? "on" : ""} />)}</span>
          <b>{won ? `🎉 Best balance! ${green} of ${checks.length} green` : extra > 0.05 && green >= goal ? "Green, but it costs too much. Find a cheaper line!" : `${green} green. Can you reach ${goal}?`}</b>
        </div>
        <ScoreChart r={r} index={index} onChange={setIndex} />
        <dl className="tiles">
          <div><dt>👍 Get a yes</dt><dd>{pct(d.approvalRate)}</dd></div>
          <div><dt>💸 Got a yes, didn't pay</dt><dd>{d.approvedDefaultRate === null ? "None" : pct(d.approvedDefaultRate, 1)}</dd></div>
          <div><dt>😞 Good payers told no</dt><dd>{pct(d.wronglyDeclinedRate, 1)}</dd></div>
        </dl>
        <div className="cost">
          <label><span>1 unpaid loan hurts as much as losing <b>{ratio}</b> good {ratio === 1 ? "customer" : "customers"}</span>
            <input type="range" min={1} max={20} value={ratio} onChange={(e) => setRatio(Number(e.target.value))} />
          </label>
          {best === index ? <p>💰 Cheapest line</p> : <button className="quiet no-print" onClick={() => setIndex(best)}>💰 {pct(extra)} extra cost. Show the cheapest</button>}
        </div>
      </section>

      <section className="checks">
        {checks.map((c, i) => (
          <details key={i} className={`card check ${c.ok ? "ok" : "look"}`}>
            <summary><span className="mark" aria-hidden="true">{c.ok ? "✓" : "!"}</span>{c.title}</summary>
            <p>{c.detail}</p>
          </details>
        ))}
      </section>

      <div className="two">
        {group && (
          <section className="card">
            <h2>Who gets a yes?</h2>
            <div className="tabs no-print">
              {r.groups.map((g, i) => <button key={g.column} aria-pressed={i === column} onClick={() => setColumn(i)}>{plain(g.column)}</button>)}
            </div>
            <p className="print-only">Group: {plain(group.column)}</p>
            <Bars rows={group.groups.filter((g) => g.approval_rate).map((g) => ({ label: g.name, value: g.approval_rate![index], note: `${count(g.n)} customers` }))} />
            {fair && <p>Good payers told no: up to {(100 * fair.wrongGap).toFixed(1)} points apart.</p>}
            {group.groups.some((g) => !g.approval_rate) && (
              <p className="muted">Too few to compare: {group.groups.filter((g) => !g.approval_rate).map((g) => `${g.name} (${g.n})`).join(", ")}.</p>
            )}
          </section>
        )}
        {r.reasons.length > 0 && (
          <section className="card">
            <h2>Why do people get a no?</h2>
            <p className="muted">{count(r.declined[index])} people. One person can have several reasons.</p>
            {reasons.length ? <Bars rows={reasons.slice(0, 8).map((x) => ({ label: x.reason, value: x.share, note: `${count(x.n)} customers` }))} /> : <p>Nobody is declined at this cut-off.</p>}
            {reasons.length > 8 && <p className="muted">{reasons.length - 8} less common reasons are not shown.</p>}
          </section>
        )}
      </div>

      <details className="card">
        <summary>🔬 For your risk team</summary>
        <h2>Does predicted risk match what happened?</h2>
        <p className="muted">Ten equal groups of customers, from lowest to highest predicted risk.</p>
        <CalibrationChart r={r} />
          <table>
            <thead><tr><th>Customers</th><th>Predicted</th><th>Actual</th></tr></thead>
            <tbody>{r.calibration.map((b, i) => <tr key={i}><td>{count(b.n)}</td><td>{pct(b.predicted, 1)}</td><td>{pct(b.actual, 1)}</td></tr>)}</tbody>
          </table>
          <p className="muted">ROC-AUC {r.metrics.auc.toFixed(3)}, KS {r.metrics.ks.toFixed(3)}, Brier score {r.metrics.brier.toFixed(3)}.</p>
      </details>
      <p className="muted">Checks use common rules of thumb. This does not replace an independent validation or legal advice.</p>
    </>
  );
}
