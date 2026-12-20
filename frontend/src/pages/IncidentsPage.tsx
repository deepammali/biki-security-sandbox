import { useEffect, useState, type FormEvent } from "react";
import { api } from "../api/client";
import type { Identity, Incident, IncidentDetail } from "../api/types";
import { Problem } from "../components/Problem";

/**
 * Incident view (Level 2 I, INC-011). Platform admin: every incident, and may
 * close one and lift the export restriction. School admin: their school's
 * incidents, read only. What is shown comes from the server.
 */
export function IncidentsPage({ identity }: { identity: Identity }) {
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [error, setError] = useState<unknown>(null);

  const load = () => { api<Incident[]>("GET", "/admin/incidents").then(setIncidents).catch(setError); };
  useEffect(load, []);

  return (
    <section>
      <h1>Incidents</h1>
      <Problem error={error} />
      <ul className="list">
        {incidents.length === 0 && <li className="muted">No incidents</li>}
        {incidents.map((i) => (
          <li key={i.id}>
            <button className={selected === i.id ? "link active" : "link"} onClick={() => setSelected(i.id)}>
              #{i.id} {i.subject_user_id} · <strong>{i.severity}</strong> · {i.status}
              <span className="muted"> {i.summary}</span>
            </button>
          </li>
        ))}
      </ul>
      {selected && <IncidentCard key={selected} id={selected} canClose={identity.role === "platform_admin"} onChange={load} />}
    </section>
  );
}

function IncidentCard({ id, canClose, onChange }: { id: number; canClose: boolean; onChange: () => void }) {
  const [detail, setDetail] = useState<IncidentDetail | null>(null);
  const [resolution, setResolution] = useState("");
  const [lift, setLift] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const load = () => { api<IncidentDetail>("GET", `/admin/incidents/${id}`).then(setDetail).catch(setError); };
  useEffect(load, [id]);

  async function close(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await api("POST", `/admin/incidents/${id}/close`, { resolution, lift_restrictions: lift });
      load();
      onChange();
    } catch (err) {
      setError(err);
    }
  }

  if (!detail) return <Problem error={error} />;
  const i = detail.incident;
  return (
    <div className="card" data-testid="incident-detail">
      <Problem error={error} />
      <h2>Incident #{i.id} <span className="muted">{i.status}</span></h2>
      <p>{i.summary}</p>
      <p className="muted">Rules: {i.rules.join(", ")} · Actions: {i.actions.join(", ") || "none"}</p>
      {i.resolution && <p>Resolution ({i.closed_by}): {i.resolution}</p>}
      <h3>Timeline</h3>
      <ol className="list">
        {detail.timeline.map((t, n) => (
          <li key={n}><span className="muted">{new Date(t.at).toLocaleString()}</span> {t.description}</li>
        ))}
      </ol>
      {canClose && i.status !== "closed" && (
        <form onSubmit={close}>
          <label>Resolution
            <textarea value={resolution} onChange={(e) => setResolution(e.target.value)} minLength={5} maxLength={1000} required />
          </label>
          <label><input type="checkbox" checked={lift} onChange={(e) => setLift(e.target.checked)} /> Lift export restriction</label>
          <button type="submit">Close incident</button>
        </form>
      )}
    </div>
  );
}
