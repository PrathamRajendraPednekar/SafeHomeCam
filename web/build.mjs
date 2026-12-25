// Builds the browser demo into web/dist. All runtimes are self-hosted, so the page
// needs no other server while it runs.
import { build } from 'esbuild';
import { createHash } from 'node:crypto';
import { cp, mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, '..');
const dist = join(here, 'dist');
const cache = join(here, '.cache');
const LANDMARKER = {
  url: 'https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task',
  sha256: 'fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1',
};
const sha256 = (data) => createHash('sha256').update(data).digest('hex');

async function landmarker() {
  const file = join(cache, 'hand_landmarker.task');
  let data = await readFile(file).catch(() => null);
  if (!data || sha256(data) !== LANDMARKER.sha256) {
    const response = await fetch(LANDMARKER.url);
    if (!response.ok) throw new Error(`Hand model download failed: ${response.status}`);
    data = Buffer.from(await response.arrayBuffer());
    if (sha256(data) !== LANDMARKER.sha256) throw new Error('Hand model checksum mismatch');
    await mkdir(cache, { recursive: true });
    await writeFile(file, data);
  }
  return data;
}

// LiteRT.js only runs fixed shapes, and the model says "any batch size" (-1). Set it to 1
// in each tensor's shape_signature. Weights and the original file are not changed.
function fixedBatch(model) {
  const u32 = (at) => model.readUInt32LE(at);
  const follow = (at) => at + u32(at);
  const field = (table, index) => { // address of a flatbuffer field, or 0
    const vtable = table - model.readInt32LE(table), slot = 4 + 2 * index;
    const offset = slot < model.readUInt16LE(vtable) ? model.readUInt16LE(vtable + slot) : 0;
    return offset && table + offset;
  };
  const items = (at) => { // tables in a vector field
    const vector = follow(at);
    return Array.from({ length: u32(vector) }, (_, i) => follow(vector + 4 + 4 * i));
  };
  for (const graph of items(field(follow(0), 2)))
    for (const tensor of items(field(graph, 0))) {
      const signature = field(tensor, 7);
      if (!signature) continue;
      const vector = follow(signature);
      if (u32(vector) && model.readInt32LE(vector + 4) === -1) model.writeInt32LE(1, vector + 4);
    }
  return model;
}

await rm(dist, { recursive: true, force: true });
await mkdir(join(dist, 'models'), { recursive: true });
await build({
  entryPoints: [join(here, 'src/main.js')], outdir: dist, bundle: true, splitting: true,
  format: 'esm', target: 'es2022', minify: true, loader: { '.txt': 'text' }, logLevel: 'warning',
});
const theme = await readFile(join(root, 'dashboard/theme.css'), 'utf8');
const site = await readFile(join(here, 'src/site.css'), 'utf8');
await writeFile(join(dist, 'style.css'), theme + site);
await cp(join(here, 'src/index.html'), join(dist, 'index.html'));
await cp(join(here, 'public'), dist, { recursive: true });
for (const name of ['Geist.woff2', 'GeistMono.woff2', 'Geist-LICENSE.txt', 'logo.svg', 'mark.svg'])
  await cp(join(root, 'dashboard/static', name), join(dist, 'static', name));
await writeFile(join(dist, 'models/gestures.tflite'), fixedBatch(await readFile(join(root, 'Model/keras_model.tflite'))));
await writeFile(join(dist, 'models/hand_landmarker.task'), await landmarker());
for (const name of ['vision_wasm_internal', 'litert_wasm_internal', 'litert_wasm_compat_internal']) {
  const from = name.startsWith('vision') ? '@mediapipe/tasks-vision' : '@litertjs/core';
  for (const type of ['js', 'wasm'])
    await cp(join(here, 'node_modules', from, 'wasm', `${name}.${type}`), join(dist, 'wasm', `${name}.${type}`));
}
console.log('Built web/dist');
