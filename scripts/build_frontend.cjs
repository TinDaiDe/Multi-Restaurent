// Optional development build. Python serves the already built assets in the ZIP.
const fs = require("node:fs");
const path = require("node:path");
const { spawnSync } = require("node:child_process");
const root = path.resolve(__dirname, "..");
const leaflet = path.join(root, "node_modules/leaflet");
const target = path.join(root, "public/static/vendor/leaflet");
fs.mkdirSync(target, { recursive: true });
for (const file of ["leaflet.js", "leaflet.css"])
  fs.copyFileSync(path.join(leaflet, "dist", file), path.join(target, file));
fs.cpSync(path.join(leaflet, "dist/images"), path.join(target, "images"), {
  recursive: true,
});
fs.copyFileSync(path.join(leaflet, "LICENSE"), path.join(target, "LICENSE"));
const licenses = path.join(root, "public/static/vendor/licenses");
fs.mkdirSync(licenses, { recursive: true });
fs.copyFileSync(
  path.join(root, "node_modules/tailwindcss/LICENSE"),
  path.join(licenses, "tailwindcss-LICENSE"),
);
const result = spawnSync(
  process.execPath,
  [
    path.join(root, "node_modules/tailwindcss/lib/cli.js"),
    "-c",
    "tailwind.config.cjs",
    "-i",
    "public/static/css/tailwind.input.css",
    "-o",
    "public/static/css/tailwind.css",
    "--minify",
  ],
  { cwd: root, stdio: "inherit" },
);
process.exit(result.status ?? 1);
