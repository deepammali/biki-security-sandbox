import { useEffect, useState, type FormEvent } from "react";
import { api } from "../api/client";
import type { AssessmentDetail, AssessmentSummary, Identity } from "../api/types";
import { Problem } from "../components/Problem";
import { enqueue } from "../offline/queue";

const CHOICES = ["A", "B", "C", "D"];

/** Students answer here. Every submission goes through the offline queue
 *  first, so it survives a reload or a lost connection (feature 27). */
export function AssessmentsPage({ identity, onQueued }: { identity: Identity; onQueued: () => void }) {
  const [list, setList] = useState<AssessmentSummary[]>([]);
  const [open, setOpen] = useState<AssessmentDetail | null>(null);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => { api<AssessmentSummary[]>("GET", "/assessments").then(setList).catch(setError); }, []);

  const show = (id: string) => api<AssessmentDetail>("GET", `/assessments/${id}`).then(setOpen).catch(setError);

  return (
    <section>
      <h1>Assessments</h1>
      <Problem error={error} />
      <ul className="list">
        {list.map((a) => (
          <li key={a.id}><button className="link" onClick={() => show(a.id)}>{a.title}
            <span className="muted"> {a.id} · {a.class_id}</span></button></li>
        ))}
      </ul>
      {open && identity.role === "student" && (
        <AnswerForm key={open.id} assessment={open} userId={identity.id} onQueued={onQueued} />
      )}
      {open && identity.role !== "student" && (
        <div className="card"><h2>{open.title}</h2>
          {open.items.map((i) => <p key={i.id}>{i.position}. {i.prompt} <span className="muted">({i.points} points)</span></p>)}
        </div>
      )}
    </section>
  );
}

function AnswerForm({ assessment, userId, onQueued }: { assessment: AssessmentDetail; userId: string; onQueued: () => void }) {
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [done, setDone] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    await enqueue(userId, assessment.id, answers); // saved locally before anything is sent
    setDone(true);
    onQueued();
  }

  if (done) return <p className="card">Saved. Sending status is on the <b>Offline / sync</b> page.</p>;
  return (
    <form className="card" onSubmit={submit} aria-label="answer form">
      <h2>{assessment.title}</h2>
      {assessment.items.map((item) => (
        <fieldset key={item.id}>
          <legend>{item.position}. {item.prompt} <span className="muted">({item.points} points)</span></legend>
          {CHOICES.map((c) => (
            <label key={c} className="choice">
              <input type="radio" name={item.id} value={c} checked={answers[item.id] === c}
                onChange={() => setAnswers({ ...answers, [item.id]: c })} /> {c}
            </label>
          ))}
        </fieldset>
      ))}
      <button type="submit" disabled={Object.keys(answers).length === 0}>Submit</button>
    </form>
  );
}
