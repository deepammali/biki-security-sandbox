import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { ChildSummary, ConsentState, ConsentStates } from "../api/types";
import { Problem } from "../components/Problem";

const PURPOSES: (keyof ConsentStates)[] = ["tutoring", "assessment_processing", "learning_analytics"];

/** Guardian: approved summaries of verified children and consent per purpose. */
export function GuardianPage() {
  const [children, setChildren] = useState<ChildSummary[]>([]);
  const [error, setError] = useState<unknown>(null);
  const load = () => api<ChildSummary[]>("GET", "/guardian/summary").then(setChildren).catch(setError);
  useEffect(() => { load(); }, []);

  return (
    <section>
      <h1>My children</h1>
      <Problem error={error} />
      {children.map((c) => <ChildCard key={c.student.id} child={c} onSaved={load} />)}
    </section>
  );
}

function ChildCard({ child, onSaved }: { child: ChildSummary; onSaved: () => void }) {
  const initial = Object.fromEntries(PURPOSES.map((p) => [p, child.consent[p] === "granted" ? "granted" : "withdrawn"]));
  const [choice, setChoice] = useState<Record<string, ConsentState>>(initial as Record<string, ConsentState>);
  const [error, setError] = useState<unknown>(null);

  async function save() {
    try {
      await api("PUT", `/students/${child.student.id}/consent`, choice);
      onSaved();
    } catch (e) {
      setError(e);
    }
  }
  return (
    <div className="card" data-testid={`child-${child.student.id}`}>
      <h2>{child.student.display_name} <span className="muted">{child.student.id}</span></h2>
      {child.reports.map((r) => <p key={r.id}>{r.academic_year}: mean score {r.mean_score}{r.is_stale && " (recalculation pending)"}</p>)}
      <p className="muted">{child.results.length} official results</p>
      <h3>Consent</h3>
      {PURPOSES.map((p) => (
        <label key={p} className="consent">{p.replace("_", " ")}: <b>{child.consent[p]}</b>
          <select aria-label={p} value={choice[p]} onChange={(e) => setChoice({ ...choice, [p]: e.target.value as ConsentState })}>
            <option value="granted">granted</option>
            <option value="withdrawn">withdrawn</option>
          </select>
        </label>
      ))}
      <button onClick={save}>Save consent</button>
      <Problem error={error} />
    </div>
  );
}
