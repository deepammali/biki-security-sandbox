import { useEffect, useState, type FormEvent } from "react";
import { api } from "../api/client";
import type { ConsentResponse, Identity, Report, ResultItem, StudentSummary } from "../api/types";
import { Problem } from "../components/Problem";

/** Student records: the list shows only what the server allows this role to see. */
export function StudentsPage({ identity }: { identity: Identity }) {
  const [students, setStudents] = useState<StudentSummary[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    api<StudentSummary[]>("GET", "/students").then((list) => {
      setStudents(list);
      if (identity.role === "student" && list[0]) setSelected(list[0].id);
    }).catch(setError);
  }, [identity]);

  return (
    <section>
      <h1>{identity.role === "student" ? "My records" : "Students"}</h1>
      <Problem error={error} />
      {identity.role !== "student" && (
        <ul className="list">
          {students.length === 0 && <li className="muted">No students visible to this account</li>}
          {students.map((s) => (
            <li key={s.id}>
              <button className={selected === s.id ? "link active" : "link"} onClick={() => setSelected(s.id)}>
                {s.display_name} <span className="muted">{s.id} · {s.class_id}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {selected && <StudentDetail key={selected} studentId={selected} identity={identity} />}
    </section>
  );
}

function StudentDetail({ studentId, identity }: { studentId: string; identity: Identity }) {
  const [profile, setProfile] = useState<StudentSummary | null>(null);
  const [results, setResults] = useState<ResultItem[]>([]);
  const [reports, setReports] = useState<Report[]>([]);
  const [consent, setConsent] = useState<ConsentResponse | null>(null);
  const [error, setError] = useState<unknown>(null);

  const load = () => {
    setError(null);
    api<StudentSummary>("GET", `/students/${studentId}`).then(setProfile).catch(setError);
    api<ResultItem[]>("GET", `/students/${studentId}/results`).then(setResults).catch(setError);
    api<Report[]>("GET", `/students/${studentId}/reports`).then(setReports).catch(setError);
    api<ConsentResponse>("GET", `/students/${studentId}/consent`).then(setConsent).catch(() => setConsent(null));
  };
  useEffect(load, [studentId]);

  return (
    <div className="card" data-testid="student-detail">
      <Problem error={error} />
      {profile && <h2>{profile.display_name} <span className="muted">{profile.id} · {profile.class_id}</span></h2>}
      {consent && (
        <p>Consent: tutoring <b>{consent.effective.tutoring}</b>, assessment processing{" "}
          <b>{consent.effective.assessment_processing}</b>, learning analytics <b>{consent.effective.learning_analytics}</b></p>
      )}
      <h3>Results</h3>
      <table>
        <thead><tr><th>Submission</th><th>Assessment</th><th>Attempt</th><th>Official score</th><th>Version</th>
          {identity.role === "teacher" && <th>Correct</th>}</tr></thead>
        <tbody>
          {results.map((r) => (
            <tr key={r.id} data-testid={`result-${r.id}`}>
              <td>{r.id}</td><td>{r.assessment_id}</td><td>{r.attempt_no}</td><td>{r.official_score}</td><td>{r.version}</td>
              {identity.role === "teacher" && <td><CorrectionForm result={r} onDone={load} /></td>}
            </tr>
          ))}
        </tbody>
      </table>
      <h3>Learning reports</h3>
      {reports.map((r) => (
        <p key={r.id}>{r.academic_year}: mean {r.mean_score}{" "}
          {r.is_stale ? <span className="warn">recalculation pending (not current)</span> : <span className="muted">current</span>}
        </p>
      ))}
    </div>
  );
}

function CorrectionForm({ result, onDone }: { result: ResultItem; onDone: () => void }) {
  const [score, setScore] = useState(String(result.official_score));
  const [reason, setReason] = useState("");
  const [error, setError] = useState<unknown>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    try {
      await api("POST", `/submissions/${result.id}/corrections`,
        { official_score: Number(score), reason, expected_version: result.version });
      setReason("");
      onDone();
    } catch (e) {
      setError(e);
    }
  }
  return (
    <form className="inline" onSubmit={submit}>
      <input aria-label="new score" type="number" min={0} max={100} value={score} onChange={(e) => setScore(e.target.value)} />
      <input aria-label="reason" placeholder="reason (10+ chars)" value={reason} onChange={(e) => setReason(e.target.value)} />
      <button type="submit">Save</button>
      <Problem error={error} />
    </form>
  );
}
