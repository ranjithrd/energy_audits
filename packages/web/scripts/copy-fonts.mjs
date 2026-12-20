// Nacelle is installed on the developer's machine but not licensed for the repo, so the app copies it
// from the local font folders into public/fonts (gitignored) at startup. Without it the CSS falls back.
import { copyFileSync, existsSync, mkdirSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

const weights = ["Light", "Regular", "SemiBold", "Bold"];
const dirs = [join(homedir(), "Library/Fonts"), "/Library/Fonts", join(homedir(), ".local/share/fonts"), "/usr/share/fonts"];
const out = new URL("../public/fonts/", import.meta.url).pathname;
mkdirSync(out, { recursive: true });
let found = 0;
for (const w of weights) {
  const name = `Nacelle-${w}.otf`;
  const dir = dirs.find((d) => existsSync(join(d, name)));
  if (dir) {
    copyFileSync(join(dir, name), join(out, name));
    found++;
  }
}
console.log(found ? `Nacelle: copied ${found} weights` : "Nacelle not found locally; using the fallback font stack");
