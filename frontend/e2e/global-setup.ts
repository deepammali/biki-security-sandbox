/** Reset the database to the seeded baseline so every run starts the same
 *  (DESIGN_DECISIONS 2.5). Set SKIP_DB_RESET=1 to skip. */
import { execFileSync } from "node:child_process";
import { envFile, REPO } from "./env";

export default function globalSetup() {
  if (process.env.SKIP_DB_RESET === "1") return;
  execFileSync("docker", ["compose", "--env-file", envFile(), "run", "--rm", "tools",
    "python", "-m", "app.tools.setup_db"], { cwd: REPO, stdio: "inherit" });
}
