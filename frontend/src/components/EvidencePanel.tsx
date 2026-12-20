import { useEffect, useState } from "react";
import { onEvidence, type Call } from "../api/client";

/** Last API requests and responses, for demos (DESIGN_DECISIONS 4.4).
 *  Memory only, passwords redacted, cleared on logout. */
export function EvidencePanel() {
  const [calls, setCalls] = useState<Call[]>([]);
  useEffect(() => onEvidence(setCalls), []);
  return (
    <aside className="evidence" aria-label="Evidence panel">
      <h2>Evidence panel</h2>
      {calls.length === 0 && <p className="muted">No requests yet</p>}
      {calls.map((c, i) => (
        <details key={c.at + i} open={i === 0}>
          <summary>
            <span className={`status s${String(c.status)[0]}`}>{c.status}</span> {c.method} {c.path}
          </summary>
          {c.request !== undefined && <pre>{JSON.stringify(c.request, null, 2)}</pre>}
          <pre>{JSON.stringify(c.response, null, 2)}</pre>
        </details>
      ))}
    </aside>
  );
}
