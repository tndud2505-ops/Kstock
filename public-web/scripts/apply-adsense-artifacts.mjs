import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { join, resolve } from "node:path";

const root = fileURLToPath(new URL("..", import.meta.url));
const indexPath = join(root, "index.html");
const adsTxtPath = join(root, "public", "ads.txt");
const START_MARKER = "    <!-- AdSense site verification -->";
const END_MARKER = "    <!-- /AdSense site verification -->";
const GLOBAL_SCRIPT_PATTERN = /\s*<script\b[^>]*pagead2\.googlesyndication\.com\/pagead\/js\/adsbygoogle\.js[^>]*><\/script>\s*/gi;
const ACCOUNT_META_PATTERN = /\s*<meta\s+name=["']google-adsense-account["'][^>]*\/?>\s*/gi;

function usage() {
  return [
    "Usage:",
    "  node ./scripts/apply-adsense-artifacts.mjs --client ca-pub-1234567890123456",
    "  node ./scripts/apply-adsense-artifacts.mjs --script-file C:\\path\\adsense-script.html",
    "  node ./scripts/apply-adsense-artifacts.mjs --publisher pub-1234567890123456 --ads-txt",
    "",
    "Options:",
    "  --client        AdSense client id such as ca-pub-1234567890123456.",
    "  --script-file   File containing Google's script; only its client id is used for the verification meta tag.",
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

function clientFromScript(rawScript) {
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
  return normalizeClient(script.match(/client=(ca-pub-\d{12,24})/)?.[1]);
}

function readClient(args) {
  if (args.client && args.scriptFile) {
    throw new Error("Use either --client or --script-file, not both");
  }
  if (args.client) {
    return normalizeClient(args.client);
  }
  if (args.scriptFile) {
    const scriptPath = resolve(args.scriptFile);
    if (!existsSync(scriptPath)) {
      throw new Error(`script file not found: ${scriptPath}`);
    }
    return clientFromScript(readFileSync(scriptPath, "utf8"));
  }
  return "";
}

function upsertAdSenseMeta(client) {
  if (!client) return false;
  const indexHtml = readFileSync(indexPath, "utf8");
  const block = `${START_MARKER}\n    <meta name="google-adsense-account" content="${client}" />\n${END_MARKER}`;
  const markerPattern = new RegExp(`${START_MARKER}[\\s\\S]*?${END_MARKER}\\n?`);
  const cleanHtml = indexHtml.replace(markerPattern, "").replace(GLOBAL_SCRIPT_PATTERN, "\n").replace(ACCOUNT_META_PATTERN, "\n");
  const nextHtml = cleanHtml.replace("  </head>", `${block}\n  </head>`);
  if (nextHtml === cleanHtml) {
    throw new Error("Could not insert AdSense verification meta tag before </head>");
  }
  if (nextHtml === indexHtml) return false;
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
const client = readClient(args);
const metaChanged = upsertAdSenseMeta(client);
const publisher = args.adsTxt ? normalizePublisher(args.publisher || client || "") : "";
const adsTxtChanged = writeAdsTxt(publisher);

if (!client && !adsTxtChanged) {
  throw new Error(`Nothing to apply.\n${usage()}`);
}

console.log(
  [
    "AdSense artifacts applied:",
    `- verification meta: ${metaChanged ? "updated" : "unchanged"}`,
    "- global script: absent",
    `- ads.txt: ${adsTxtChanged ? "updated" : "unchanged"}`,
  ].join("\n"),
);
