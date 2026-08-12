import fs from "node:fs";
import path from "node:path";

const [loaderUrl, engineUrl, dataRootValue, descriptorPath] = process.argv.slice(2);
if (!loaderUrl || !engineUrl || !dataRootValue || !descriptorPath) {
  throw new Error("partitioned simulation summary arguments are missing");
}

const query = JSON.parse(fs.readFileSync(0, "utf8"));
const descriptor = JSON.parse(fs.readFileSync(descriptorPath, "utf8"));
const dataRoot = fs.realpathSync(dataRootValue);
const dataPrefix = `${dataRoot}${path.sep}`;

function localPath(request) {
  const pathname = new URL(String(request), "https://local.invalid").pathname;
  if (!pathname.startsWith("/data/")) return null;
  const relative = pathname.slice("/data/".length);
  if (!relative || relative.split("/").some((segment) => segment === "..")) {
    throw new Error("partitioned simulation request path is unsafe");
  }
  const resolved = path.resolve(dataRoot, ...relative.split("/"));
  if (!resolved.startsWith(dataPrefix)) {
    throw new Error("partitioned simulation request escaped the data root");
  }
  return resolved;
}

globalThis.fetch = async (request) => {
  const pathname = new URL(String(request), "https://local.invalid").pathname;
  if (pathname === "/data/manifest.json") {
    return new Response(
      JSON.stringify({ simulation_feature_tape_set: descriptor }),
      { status: 200, headers: { "content-type": "application/json" } },
    );
  }
  const target = localPath(request);
  if (!target || !fs.existsSync(target) || !fs.statSync(target).isFile()) {
    return new Response("missing", { status: 404 });
  }
  return new Response(fs.readFileSync(target), { status: 200 });
};

const loader = await import(loaderUrl);
const engine = await import(engineUrl);
const source = await loader.fetchStaticShorttermFeatureTapeSet();
if (!source) throw new Error("partitioned simulation source is missing");
const summary = await engine.summarizeShorttermSimulationStream(source.provider, query);
process.stdout.write(JSON.stringify(summary));
