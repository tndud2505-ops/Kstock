// Keep the pinned Cloudflare Pages uploader and its asset/manifest protocol.
// Its 3 concurrent 40 MiB buckets retain buffers, base64 and JSON copies;
// bound only those transport batches inside the existing publisher cap.
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

export function boundedPagesSource(source) {
  for (const [original, replacement] of [
    ['MAX_BUCKET_SIZE = 40 * 1024 * 1024;', 'MAX_BUCKET_SIZE = 8 * 1024 * 1024;'],
    ['BULK_UPLOAD_CONCURRENCY2 = 3;', 'BULK_UPLOAD_CONCURRENCY2 = 1;'],
  ]) {
    if (source.split(original).length !== 2) {
      throw new Error('Pinned Pages uploader transport changed; inspect before publication');
    }
    source = source.replace(original, replacement);
  }
  return source;
}

export function childExitCode(result) {
  return Number.isInteger(result.status) ? result.status : 1;
}

function main() {
  if (Number(process.versions.node.split('.')[0]) < 22) throw new Error('Wrangler requires Node.js 22 or later');
  let packageRoot;
  for (const directory of (process.env.PATH || '').split(path.delimiter)) {
    const binary = path.join(directory, 'wrangler');
    if (!fs.existsSync(binary)) continue;
    const root = path.dirname(path.dirname(fs.realpathSync(binary)));
    const metadata = path.join(root, 'package.json');
    if (fs.existsSync(metadata) && JSON.parse(fs.readFileSync(metadata, 'utf8')).name === 'wrangler') {
      packageRoot = root;
      break;
    }
  }
  if (!packageRoot || JSON.parse(fs.readFileSync(path.join(packageRoot, 'package.json'), 'utf8')).version !== '4.111.0') {
    throw new Error('Pinned Wrangler 4.111.0 is required');
  }
  const cli = path.join(packageRoot, 'wrangler-dist', 'cli.js');
  const bounded = path.join(packageRoot, 'wrangler-dist', `kstock-pages-${process.pid}.js`);
  fs.writeFileSync(bounded, boundedPagesSource(fs.readFileSync(cli, 'utf8')), { flag: 'wx', mode: 0o600 });
  try {
    const result = spawnSync(process.execPath, ['--max-old-space-size=512', bounded, ...process.argv.slice(2)], {
      stdio: 'inherit', env: process.env,
    });
    if (result.error) throw result.error;
    if (result.signal) console.error(`Pages uploader terminated by ${result.signal}`);
    process.exitCode = childExitCode(result);
  } finally {
    fs.unlinkSync(bounded);
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try { main(); } catch (error) { console.error(error.message); process.exitCode = 1; }
}
