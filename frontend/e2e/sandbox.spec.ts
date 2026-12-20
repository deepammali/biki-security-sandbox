import { execFileSync } from "node:child_process";
import { envFile, REPO } from "./env";
/**
 * Browser checks through the real React app → proxy → FastAPI → PostgreSQL.
 * Nothing is mocked except, where stated, the network (to simulate offline
 * and lost responses).
 */
import { expect, test } from "@playwright/test";
import { openPage, signIn, signOut, submitAnswer } from "./helpers";

const STU1 = "learner01@example.invalid";
const STU2 = "learner02@example.invalid";
const STU4 = "learner04@example.invalid";

test("React → API: a student signs in and sees their own official results", async ({ page }) => {
  await signIn(page, STU1);
  await expect(page.getByTestId("whoami")).toHaveText("STU-001 · student");
  await openPage(page, "My records");
  await expect(page.getByTestId("result-SUB-001")).toContainText("40");   // INC-003 baseline score
  await expect(page.getByTestId("student-detail")).not.toContainText("STU-011");
});

test("INC-007: untrusted lesson markup is shown as text and never runs", async ({ page }) => {
  const dialogs: string[] = [];
  page.on("dialog", (d) => { dialogs.push(d.message()); d.dismiss(); });
  await signIn(page, STU1);
  await openPage(page, "Lessons");
  const lesson = page.getByTestId("lesson-LSN-001");
  await expect(lesson).toContainText("<script>window.__BIKI_INC007_MARKER__");
  await expect(lesson.locator("script, img")).toHaveCount(0);              // no elements were created
  expect(await page.evaluate(() => (window as unknown as Record<string, unknown>).__BIKI_INC007_MARKER__)).toBeUndefined();
  expect(dialogs).toEqual([]);
});

test("pages carry a strict Content-Security-Policy with no inline scripts allowed", async ({ page }) => {
  const response = await page.goto("/");
  const csp = response!.headers()["content-security-policy"];
  expect(csp).toContain("script-src 'self'");
  expect(csp).not.toContain("unsafe-inline");
  expect(response!.headers()["x-content-type-options"]).toBe("nosniff");
});

test("INC-006: after student 1 signs out, student 2 on the same browser sees none of student 1's data", async ({ page }) => {
  await signIn(page, STU1);
  await openPage(page, "My records");
  await expect(page.getByRole("heading", { name: /Demo Learner 01/ })).toBeVisible();
  await signOut(page);

  // nothing left on screen, in the evidence panel, or reachable by refresh/back
  await expect(page.getByText("Demo Learner 01")).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
  await page.goBack().catch(() => undefined);
  await expect(page.getByText("Demo Learner 01")).toHaveCount(0);

  await signIn(page, STU2);
  await openPage(page, "My records");
  await expect(page.getByRole("heading", { name: /Demo Learner 02/ })).toBeVisible();
  await expect(page.getByText("Demo Learner 01")).toHaveCount(0);
  const direct = await page.request.get("/api/students/STU-001");          // and the API refuses it
  expect(direct.status()).toBe(404);
});

test("cross-tab logout: signing out in one tab clears every other tab", async ({ context }) => {
  const first = await context.newPage();
  await signIn(first, STU1);
  const second = await context.newPage();
  await second.goto("/");
  await expect(second.getByTestId("whoami")).toHaveText("STU-001 · student");   // same session
  await openPage(second, "My records");
  await expect(second.getByRole("heading", { name: /Demo Learner 01/ })).toBeVisible();

  await signOut(first);
  await expect(second.getByRole("button", { name: "Sign in" })).toBeVisible({ timeout: 3000 });
  await expect(second.getByText("Demo Learner 01")).toHaveCount(0);
});

test("offline: pending work survives a reload and is sent once the connection returns", async ({ page }) => {
  await signIn(page, STU1);
  await page.route("**/api/assessments/*/submissions", (route) => route.abort("internetdisconnected"));
  await submitAnswer(page, "ASM-003");
  await openPage(page, "Offline / sync");
  await expect(page.getByTestId("queue-status")).toHaveText("pending");

  await page.reload();                                                     // survives a reload
  await openPage(page, "Offline / sync");
  await expect(page.getByTestId("queue-status")).toHaveText("pending");

  await page.unroute("**/api/assessments/*/submissions");                  // connection back
  await page.getByRole("button", { name: "Sync now" }).click();
  await expect(page.getByTestId("queue-empty")).toBeVisible();
  await expect(page.getByTestId("sync-message")).toContainText("ASM-003: created");
  await openPage(page, "My records");
  await expect(page.locator("[data-testid^=result-]")).toHaveCount(6);
});

test("lost acknowledgement: the server saves, the answer is lost, the retry creates no duplicate", async ({ page }) => {
  await signIn(page, STU2);
  let saved = 0;
  await page.route("**/api/assessments/*/submissions", async (route) => {
    const response = await route.fetch();          // the request really reaches the server…
    if (response.status() === 201) saved += 1;
    await route.abort("connectionreset");          // …but the acknowledgement is lost
  });
  await submitAnswer(page, "ASM-003");
  await openPage(page, "Offline / sync");
  await expect(page.getByTestId("queue-status")).toHaveText("pending");
  expect(saved).toBe(1);

  await page.unroute("**/api/assessments/*/submissions");
  await page.getByRole("button", { name: "Sync now" }).click();
  await expect(page.getByTestId("sync-message")).toContainText("already_stored");
  await openPage(page, "My records");
  await expect(page.locator("[data-testid^=result-]")).toHaveCount(6);     // 5 seeded + 1, not 7
});

test("a refused submission stays failed and is not retried", async ({ page }) => {
  await signIn(page, STU4);
  await submitAnswer(page, "ASM-001");                                     // both attempts already used
  await openPage(page, "Offline / sync");
  await expect(page.getByTestId("queue-status")).toHaveText("failed");
  await expect(page.getByTestId("queue-item")).toContainText("attempt limit reached");
  let retried = false;
  page.on("request", (r) => { if (r.url().includes("/submissions")) retried = true; });
  await page.getByRole("button", { name: "Sync now" }).click();
  await expect(page.getByTestId("queue-status")).toHaveText("failed");
  expect(retried).toBe(false);
});

test("INC-011: a contained admin incident is reviewed and closed in the incident view", async ({ page }) => {
  // ADM-001 pulls 4 official records and tries a role change, through the real proxy and API.
  await signIn(page, "schooladmin1@example.invalid");
  for (const s of ["STU-001", "STU-002", "STU-003", "STU-004"]) {
    expect((await page.request.get(`/api/exports/students/${s}/official-record`)).status()).toBe(200);
  }
  const denied = await page.request.post("/api/admin/users/TCH-001/role",
    { headers: { "X-BIKI-CSRF": "1" }, data: { role: "school_admin", reason: "make me more admins" } });
  expect(denied.status()).toBe(403);
  // One detection pass, as the worker runs it every minute.
  execFileSync("docker", ["compose", "--env-file", envFile(), "exec", "-T", "api", "python", "-c",
    "from app.core import clock, config; from app.core.db import SessionLocal, init_engine; " +
    "from app.services import detection_service as d; init_engine(config.app_db_url()); " +
    "s = SessionLocal(); d.run(s, clock.now())"], { cwd: REPO });
  await page.reload();
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();            // sessions revoked

  await signIn(page, "platformadmin@example.invalid");
  await openPage(page, "Incidents");
  await page.getByRole("button", { name: /ADM-001 · high · contained/ }).click();
  const card = page.getByTestId("incident-detail");
  await expect(card).toContainText("sessions_revoked, exports_restricted");
  await expect(card).toContainText("export.official_record student:STU-001");
  await card.getByLabel("Resolution").fill("Confirmed end-of-term export; role attempt was a mistake.");
  await card.getByLabel("Lift export restriction").check();
  await card.getByRole("button", { name: "Close incident" }).click();
  await expect(card.getByRole("heading", { level: 2 })).toContainText("closed");
});
