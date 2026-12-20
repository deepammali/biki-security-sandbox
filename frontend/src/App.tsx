/**
 * App shell: who is signed in, which page is shown, and the rules that keep a
 * shared browser safe (INC-006, DESIGN_DECISIONS 4.1, 4.3):
 *
 * - identity always comes from the server (GET /auth/me), never from storage;
 * - signing out clears the server session, this tab's state, the evidence
 *   panel and this user's offline queue, then tells every other tab;
 * - when a tab regains focus it re-checks the session: signed out or a
 *   different account means its screen is cleared;
 * - a different account signing in wipes any queue left by the previous one.
 */

import { useCallback, useEffect, useState } from "react";
import { api, clearEvidence } from "./api/client";
import type { Identity } from "./api/types";
import { announce, onAuthMessage } from "./auth/channel";
import { EvidencePanel } from "./components/EvidencePanel";
import { listItems, sync, wipeOthers, wipeUser, type QueueItem } from "./offline/queue";
import { AssessmentsPage } from "./pages/AssessmentsPage";
import { GuardianPage } from "./pages/GuardianPage";
import { IncidentsPage } from "./pages/IncidentsPage";
import { LessonsPage } from "./pages/LessonsPage";
import { LoginPage } from "./pages/LoginPage";
import { StudentsPage } from "./pages/StudentsPage";
import { SyncPage } from "./pages/SyncPage";

type Page = "overview" | "records" | "assessments" | "lessons" | "children" | "sync" | "incidents";

const PAGES: Record<Identity["role"], { id: Page; label: string }[]> = {
  student: [{ id: "overview", label: "Overview" }, { id: "records", label: "My records" },
    { id: "assessments", label: "Assessments" }, { id: "lessons", label: "Lessons" }, { id: "sync", label: "Offline / sync" }],
  teacher: [{ id: "overview", label: "Overview" }, { id: "records", label: "Students" },
    { id: "assessments", label: "Assessments" }, { id: "lessons", label: "Lessons" }],
  guardian: [{ id: "overview", label: "Overview" }, { id: "children", label: "My children" }],
  school_admin: [{ id: "overview", label: "Overview" }, { id: "records", label: "Students" },
    { id: "assessments", label: "Assessments" }, { id: "lessons", label: "Lessons" }, { id: "incidents", label: "Incidents" }],
  platform_admin: [{ id: "overview", label: "Overview" }, { id: "incidents", label: "Incidents" }],
};

const SYNC_EVERY_MS = 15000;

export function App() {
  const [identity, setIdentity] = useState<Identity | null | "checking">("checking");
  const [page, setPage] = useState<Page>("overview");
  const [queue, setQueue] = useState<QueueItem[]>([]);
  const [syncMessage, setSyncMessage] = useState("");
  const [confirmLogout, setConfirmLogout] = useState(false);

  const clearScreen = useCallback(() => {
    setIdentity(null);
    setPage("overview");
    setQueue([]);
    setSyncMessage("");
    setConfirmLogout(false);
    clearEvidence();
  }, []);

  const checkSession = useCallback(async () => {
    try {
      const me = await api<Identity>("GET", "/auth/me");
      setIdentity((current) => {
        if (current && current !== "checking" && current.id !== me.id) clearEvidence(); // account switched
        return me;
      });
    } catch {
      clearScreen();
    }
  }, [clearScreen]);

  const refreshQueue = useCallback(async (userId: string) => setQueue(await listItems(userId)), []);

  const runSync = useCallback(async (userId: string) => {
    const outcomes = await sync(userId);
    const last = outcomes[outcomes.length - 1];
    if (last?.kind === "sent") setSyncMessage(`${last.item.assessmentId}: ${last.response.outcome} (score ${last.response.submission.official_score})`);
    if (last?.kind === "failed") setSyncMessage(`${last.item.assessmentId}: refused — ${last.reason}`);
    if (last?.kind === "still pending") setSyncMessage(`${last.item.assessmentId}: will retry — ${last.reason}`);
    await refreshQueue(userId);
  }, [refreshQueue]);

  // First load and focus re-checks (4.3 backstop).
  useEffect(() => {
    checkSession();
    const onFocus = () => checkSession();
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [checkSession]);

  // Messages from other tabs (4.3).
  useEffect(() => onAuthMessage((message) => {
    if (message.type === "logout") clearScreen();
    if (message.type === "login") checkSession();
  }), [clearScreen, checkSession]);

  // Signed in: keep only this account's queue, then resume sending (survives reload).
  const userId = identity && identity !== "checking" ? identity.id : null;
  useEffect(() => {
    if (!userId) return;
    wipeOthers(userId).then(() => runSync(userId));
    const timer = window.setInterval(() => runSync(userId), SYNC_EVERY_MS);
    const online = () => runSync(userId);
    window.addEventListener("online", online);
    return () => { window.clearInterval(timer); window.removeEventListener("online", online); };
  }, [userId, runSync]);

  function onLogin(me: Identity) {
    setIdentity(me);
    setPage("overview");
    announce({ type: "login", userId: me.id });
  }

  async function logout(everywhere: boolean) {
    if (!userId) return;
    const pending = queue.filter((q) => q.status === "pending").length;
    if (pending > 0 && !confirmLogout) { setConfirmLogout(true); return; }
    try {
      await api("POST", everywhere ? "/auth/logout-all" : "/auth/logout");
    } catch {
      // already signed out on the server: still clear everything here
    }
    await wipeUser(userId);
    announce({ type: "logout" });
    clearScreen();
  }

  if (identity === "checking") return <p className="muted center">Loading…</p>;
  if (identity === null) return <LoginPage onLogin={onLogin} />;

  const pending = queue.filter((q) => q.status === "pending").length;
  return (
    <div className="shell">
      <header>
        <strong>AIRMAN AI / BIKI</strong>
        <span data-testid="whoami">{identity.id} · {identity.role}</span>
        <span>
          {pending > 0 && <span className="warn">{pending} unsent </span>}
          <button onClick={() => logout(false)}>Sign out</button>
          <button onClick={() => logout(true)}>Sign out everywhere</button>
        </span>
      </header>
      {confirmLogout && (
        <p className="problem banner" role="alert">
          {pending} unsent submission(s) will be deleted from this device if you sign out.{" "}
          <button onClick={() => logout(false)}>Sign out anyway</button>{" "}
          <button onClick={() => setConfirmLogout(false)}>Stay</button>
        </p>
      )}
      <nav>
        {PAGES[identity.role].map((p) => (
          <button key={p.id} className={page === p.id ? "active" : ""} onClick={() => setPage(p.id)}>{p.label}</button>
        ))}
      </nav>
      <main>
        {page === "overview" && <Overview identity={identity} />}
        {page === "records" && <StudentsPage identity={identity} />}
        {page === "assessments" && <AssessmentsPage identity={identity} onQueued={() => runSync(identity.id)} />}
        {page === "lessons" && <LessonsPage />}
        {page === "children" && <GuardianPage />}
        {page === "incidents" && <IncidentsPage identity={identity} />}
        {page === "sync" && <SyncPage items={queue} lastMessage={syncMessage}
          onSync={() => runSync(identity.id)} onChanged={() => refreshQueue(identity.id)} />}
      </main>
      <EvidencePanel />
    </div>
  );
}

function Overview({ identity }: { identity: Identity }) {
  const text: Record<Identity["role"], string> = {
    student: "Your own records, your class's assessments and lessons. Submissions are saved on this device first and sent when possible.",
    teacher: "Students, assessments and lessons of the classes you teach. You can correct scores with a reason.",
    guardian: "Approved summaries of your verified children, and their consent per purpose.",
    school_admin: "Students, assessments and lessons of your school.",
    platform_admin: "Operational administration. No routine access to children's records (break-glass only, via the API).",
  };
  return <section><h1>Signed in as {identity.id}</h1><p>{text[identity.role]}</p></section>;
}
