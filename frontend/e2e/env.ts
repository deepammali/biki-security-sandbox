/** Which env file the running stack was started with: E2E_ENV_FILE, else the
 *  repository's .env if present, else .env.example. Absolute path. */
import { existsSync, readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const REPO = resolve(dirname(fileURLToPath(import.meta.url)), "../..");

export function envFile(): string {
  if (process.env.E2E_ENV_FILE) return resolve(process.env.E2E_ENV_FILE);
  const real = resolve(REPO, ".env");
  return existsSync(real) ? real : resolve(REPO, ".env.example");
}

export function envValue(name: string): string {
  if (process.env[name]) return process.env[name]!;
  const line = readFileSync(envFile(), "utf8").split("\n").find((l) => l.startsWith(`${name}=`));
  if (!line) throw new Error(`${name} not found in ${envFile()}`);
  return line.slice(name.length + 1).trim();
}

export { REPO };
