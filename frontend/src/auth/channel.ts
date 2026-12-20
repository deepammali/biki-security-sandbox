/**
 * Cross-tab sign-in/sign-out messages (DESIGN_DECISIONS 4.3).
 *
 * When one tab signs out, every other tab of this site clears its screen and
 * in-memory data immediately. A tab that misses the message still re-checks
 * the session with the server when it regains focus (App.tsx).
 */

export type AuthMessage = { type: "logout" } | { type: "login"; userId: string };

const channel = typeof BroadcastChannel === "undefined" ? null : new BroadcastChannel("biki-auth");

export function announce(message: AuthMessage): void {
  channel?.postMessage(message);
}

export function onAuthMessage(handler: (message: AuthMessage) => void): () => void {
  if (!channel) return () => undefined;
  const listener = (event: MessageEvent<AuthMessage>) => handler(event.data);
  channel.addEventListener("message", listener);
  return () => channel.removeEventListener("message", listener);
}
