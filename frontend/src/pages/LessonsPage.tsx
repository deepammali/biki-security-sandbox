import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { Lesson, StudentSummary } from "../api/types";
import { Problem } from "../components/Problem";

/** Lessons are untrusted content (INC-007): the body is rendered as plain
 *  text. React escapes it, and nothing here ever uses dangerouslySetInnerHTML,
 *  so markup in a lesson is shown as characters and never runs. */
export function LessonsPage() {
  const [classes, setClasses] = useState<string[]>([]);
  const [lessons, setLessons] = useState<Lesson[]>([]);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    api<StudentSummary[]>("GET", "/students").then((students) => {
      const ids = [...new Set(students.map((s) => s.class_id))].sort();
      setClasses(ids);
      if (ids[0]) load(ids[0]);
    }).catch(setError);
  }, []);

  const load = (classId: string) =>
    api<Lesson[]>("GET", `/classes/${classId}/lessons`).then(setLessons).catch(setError);

  return (
    <section>
      <h1>Lessons</h1>
      <Problem error={error} />
      <p>{classes.map((c) => <button key={c} className="link" onClick={() => load(c)}>{c}</button>)}</p>
      {lessons.map((l) => (
        <article key={l.id} className="card" data-testid={`lesson-${l.id}`}>
          <h2>{l.title} <span className="muted">{l.id} · by {l.author_id}</span></h2>
          <pre className="lesson-body">{l.body}</pre>
        </article>
      ))}
    </section>
  );
}
