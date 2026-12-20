/**
 * Offline submission queue in IndexedDB, per account (DESIGN_DECISIONS 4.1).
 *
 * Stores only what is needed to resend a submission: assessment id, answers
 * and the retry key (logical_request_id). No tokens, no records, no names.
 *
 * Lifecycle of an item:
 *   pending  → sent successfully (201 created / 200 already stored) → removed
 *   pending  → refused (403/404/409/422)  → failed (kept so the learner sees
 *              why; never retried automatically: "failed responses remain failed")
 *   pending  → no answer (offline, lost response, 5xx, 429, 401) → stays
 *              pending and is retried later with the SAME retry key, so the
 *              server answers "already stored" instead of creating a duplicate.
 * Wiped on logout and when a different account signs in (1.17d).
 */

import { api, ApiError, NetworkError } from "../api/client";
import type { SubmitResponse } from "../api/types";

export interface QueueItem {
  id: string;
  userId: string;
  assessmentId: string;
  logicalRequestId: string;
  answers: Record<string, string>;
  status: "pending" | "failed";
  lastError?: string;
  createdAt: string;
}

const DB_NAME = "biki-offline";
const STORE = "pending";
const FINAL_REFUSALS = new Set([403, 404, 409, 422]);

/** Demo switch: when true, nothing is sent (simulates being offline). */
let offlineMode = false;
export const setOfflineMode = (on: boolean) => { offlineMode = on; };
export const isOfflineMode = () => offlineMode;

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, 1);
    request.onupgradeneeded = () => {
      const store = request.result.createObjectStore(STORE, { keyPath: "id" });
      store.createIndex("userId", "userId");
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function run<T>(mode: IDBTransactionMode, work: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await open();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE, mode);
    const request = work(tx.objectStore(STORE));
    tx.oncomplete = () => { db.close(); resolve(request.result); };
    tx.onerror = () => { db.close(); reject(tx.error); };
  });
}

export function listItems(userId: string): Promise<QueueItem[]> {
  return run("readonly", (s) => s.index("userId").getAll(userId) as IDBRequest<QueueItem[]>);
}

async function allItems(): Promise<QueueItem[]> {
  return run("readonly", (s) => s.getAll() as IDBRequest<QueueItem[]>);
}

const put = (item: QueueItem) => run("readwrite", (s) => s.put(item));
const remove = (id: string) => run("readwrite", (s) => s.delete(id));

export async function enqueue(userId: string, assessmentId: string, answers: Record<string, string>): Promise<QueueItem> {
  const item: QueueItem = {
    id: crypto.randomUUID(),
    userId,
    assessmentId,
    logicalRequestId: `REQ-${crypto.randomUUID()}`, // generated once, reused on every resend
    answers,
    status: "pending",
    createdAt: new Date().toISOString(),
  };
  await put(item);
  return item;
}

/** Remove everything stored for this user (logout). */
export async function wipeUser(userId: string): Promise<void> {
  for (const item of await listItems(userId)) await remove(item.id);
}

/** Remove everything NOT belonging to this user (a different account signed in). */
export async function wipeOthers(userId: string): Promise<void> {
  for (const item of await allItems()) if (item.userId !== userId) await remove(item.id);
}

export async function dismiss(id: string): Promise<void> {
  await remove(id);
}

export type SendOutcome =
  | { kind: "sent"; item: QueueItem; response: SubmitResponse }
  | { kind: "failed"; item: QueueItem; reason: string }
  | { kind: "still pending"; item: QueueItem; reason: string };

/** Try to send every pending item of this user once. */
export async function sync(userId: string): Promise<SendOutcome[]> {
  const outcomes: SendOutcome[] = [];
  if (offlineMode || !navigator.onLine) return outcomes;
  for (const item of await listItems(userId)) {
    if (item.status !== "pending") continue;
    try {
      const response = await api<SubmitResponse>("POST", `/assessments/${item.assessmentId}/submissions`,
        { logical_request_id: item.logicalRequestId, answers: item.answers });
      await remove(item.id);
      outcomes.push({ kind: "sent", item, response });
    } catch (error) {
      if (error instanceof ApiError && FINAL_REFUSALS.has(error.status)) {
        const failed: QueueItem = { ...item, status: "failed", lastError: error.detail };
        await put(failed);
        outcomes.push({ kind: "failed", item: failed, reason: error.detail });
      } else {
        const reason = error instanceof NetworkError ? "no answer from the server"
          : error instanceof ApiError ? error.detail : "unexpected error";
        await put({ ...item, lastError: reason });
        outcomes.push({ kind: "still pending", item, reason });
      }
    }
  }
  return outcomes;
}
