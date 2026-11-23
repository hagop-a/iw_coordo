// The app reads src/data/project.json, which git ignores because it can hold a client's data.
// Create it from the committed sample when it is missing, or always with --sample.
import { copyFileSync, existsSync } from "node:fs";

const target = new URL("../src/data/project.json", import.meta.url);
const sample = new URL("../src/data/sample.json", import.meta.url);
if (process.argv.includes("--sample") || !existsSync(target)) {
  copyFileSync(sample, target);
  console.log("Showing the sample project (src/data/project.json copied from sample.json).");
}
