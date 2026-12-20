import { useState } from "react";
import { dismiss, isOfflineMode, setOfflineMode, type QueueItem } from "../offline/queue";

/** Offline / sync status (feature 27, brief E). */
export function SyncPage({ items, lastMessage, onSync, onChanged }: {
  items: QueueItem[]; lastMessage: string; onSync: () => void; onChanged: () => void;
}) {
  const [offline, setOffline] = useState(isOfflineMode());
  return (
    <section>
      <h1>Offline / sync</h1>
      <label className="switch">
        <input type="checkbox" checked={offline} aria-label="work offline"
          onChange={(e) => { setOfflineMode(e.target.checked); setOffline(e.target.checked); if (!e.target.checked) onSync(); }} />
        Work offline (simulate no connection)
      </label>
      <p><button onClick={onSync}>Sync now</button> <span className="muted" data-testid="sync-message">{lastMessage}</span></p>
      {items.length === 0 && <p className="muted" data-testid="queue-empty">Nothing waiting to be sent</p>}
      <table>
        <tbody>
          {items.map((i) => (
            <tr key={i.id} data-testid="queue-item">
              <td>{i.assessmentId}</td>
              <td className={i.status === "failed" ? "problem" : "warn"} data-testid="queue-status">{i.status}</td>
              <td className="muted">{i.lastError}</td>
              <td>{i.status === "failed" && <button onClick={() => dismiss(i.id).then(onChanged)}>Dismiss</button>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
