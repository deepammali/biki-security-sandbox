import { expect, type Page } from "@playwright/test";
import { envValue } from "./env";

/** The local demo password of the env file the stack runs with (e2e/env.ts). */
export const demoPassword = () => envValue("DEMO_PASSWORD");

export async function signIn(page: Page, email: string) {
  await page.goto("/");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(demoPassword());
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Signed in as")).toBeVisible();
}

export async function signOut(page: Page) {
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
}

export async function openPage(page: Page, name: string) {
  await page.getByRole("navigation").getByRole("button", { name, exact: true }).click();
}

/** Answer the first question of an assessment and submit (goes into the offline queue first). */
export async function submitAnswer(page: Page, assessmentId: string, choice = "A") {
  await openPage(page, "Assessments");
  await page.getByRole("button", { name: new RegExp(assessmentId) }).click();
  await page.locator(`input[type=radio][value="${choice}"]`).first().check();
  await page.getByRole("button", { name: "Submit" }).click();
  await expect(page.getByText("Saved.")).toBeVisible();
}
