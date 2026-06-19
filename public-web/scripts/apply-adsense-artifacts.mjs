import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { join, resolve } from "node:path";

const root = fileURLToPath(new URL("..", import.meta.url));
const indexPath = join(root, "index.html");
const adsTxtPath = join(root, "public", "ads.txt");
const START_MARKER = "    <!-- AdSense site verification -->";
const END_MARKER = "    <!-- /AdSense site verification -->";

function usage() {
  return [
    "Usage:",
    "  node ./scripts/apply-adsense-artifacts.mjs --client ca-pub-1234567890123456",
    "  node ./scripts/apply-adsense-artifacts.mjs --script-file C:\\path\\adsense-script.html",
    "  node ./scripts/apply-adsense-artifacts.mjs --publisher pub-1234567890123456 --ads-txt",
    "",
    "Options:",
    "  --client        AdSense client id such as ca-pub-1234567890123456.",
    "  --script-file   File containing Google's full AdSense script tag.",
    "  --publisher     Publisher id such as pub-1234567890123456.",
    "  --ads-txt       Write public/ads.txt using the publisher id.",
  ].join("\n");
}

function parseArgs(argv) {
  const result = { adsTxt: false };
  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index];
    if (arg === "--client") {
      result.client = argv[++index];
    } else if (arg === "--script-file") {
      result.scriptFile = argv[++index];
    } else if (arg === "--publisher") {
      result.publisher = argv[++index];
    } else if (arg === "--ads-txt") {
      result.adsTxt = true;
    } else if (arg === "--help" || arg === "-h") {
      console.log(usage());
      process.exit(0);
    } else {
      throw new Error(`Unknown argument: ${arg}`);
    }
  }
  return result;
}

function normalizeClient(value) {
  const client = String(value || "").trim();
  if (!/^ca-pub-\d{12,24}$/.test(client)) {
    throw new Error("AdSense client id must look like ca-pub-1234567890123456");
  }
  return client;
}

function normalizePublisher(value) {
  const publisher = String(value || "").trim().replace(/^ca-/, "");
  if (!/^pub-\d{12,24}$/.test(publisher)) {
    throw new Error("Publisher id must look like pub-1234567890123456");
  }
  return publisher;
}

function scriptFromClient(client) {
  return `<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=${client}" crossorigin="anonymous"></script>`;
}

function normalizeScript(rawScript) {
  const script = String(rawScript || "").trim();
  if (!script.includes("pagead2.googlesyndication.com/pagead/js/adsbygoogle.js")) {
    throw new Error("AdSense script must load pagead2.googlesyndication.com/pagead/js/adsbygoogle.js");
  }
  if (!/client=ca-pub-\d{12,24}/.test(script)) {
    throw new Error("AdSense script must include client=ca-pub-...");
  }
  if (!/^<script[\s\S]*<\/script>$/.test(script)) {
    throw new Error("AdSense script file must contain one complete <script> tag");
  }
  return script;
}

function readScript(args) {
  if (args.client && args.scriptFile) {
    throw new Error("Use either --client or --script-file, not both");
  }
  if (args.client) {
    return scriptFromClient(normalizeClient(args.client));
  }
  if (args.scriptFile) {
    const scriptPath = resolve(args.scriptFile);
    if (!existsSync(scriptPath)) {
      throw new Error(`script file not found: ${scriptPath}`);
    }
    return normalizeScript(readFileSync(scriptPath, "utf8"));
  }
  return "";
}

function upsertAdSenseScript(script) {
  if (!script) return false;
  const indexHtml = readFileSync(indexPath, "utf8");
  const block = `${START_MARKER}\n    ${script}\n${END_MARKER}`;
  const markerPattern = new RegExp(`${START_MARKER}[\\s\\S]*?${END_MARKER}\\n?`);
  let nextHtml;
  if (markerPattern.test(indexHtml)) {
    nextHtml = indexHtml.replace(markerPattern, `${block}\n`);
  } else {
    nextHtml = indexHtml.replace("  </head>", `${block}\n  </head>`);
  }
  if (nextHtml === indexHtml) {
    throw new Error("Could not insert AdSense script before </head>");
  }
  writeFileSync(indexPath, nextHtml, "utf8");
  return true;
}

function writeAdsTxt(publisher) {
  if (!publisher) return false;
  const content = `google.com, ${publisher}, DIRECT, f08c47fec0942fa0\n`;
  writeFileSync(adsTxtPath, content, "utf8");
  return true;
}

const args = parseArgs(process.argv.slice(2));
const script = readScript(args);
const scriptChanged = upsertAdSenseScript(script);
const publisher = args.adsTxt ? normalizePublisher(args.publisher || args.client || "") : "";
const adsTxtChanged = writeAdsTxt(publisher);

if (!scriptChanged && !adsTxtChanged) {
  throw new Error(`Nothing to apply.\n${usage()}`);
}

console.log(
  [
    "AdSense artifacts applied:",
    `- index script: ${scriptChanged ? "updated" : "unchanged"}`,
    `- ads.txt: ${adsTxtChanged ? "updated" : "unchanged"}`,
  ].join("\n"),
);
