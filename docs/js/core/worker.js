/* Pi Motion Cam web — inference worker. All neural nets run here with ONNX Runtime (WebAssembly), so the page never freezes
 * and no GPU shader is involved (some Android GPUs fail to compile them). Messages in: {id, op, ...}; out: {id, ok, result | error}. */
'use strict';
const V = new URL(location.href).searchParams.get('v') || '0', ROOT = new URL('../../', location.href).href;
importScripts('nets.js?v=' + V, ROOT + 'vendor/ort/ort.wasm.min.js?v=' + V);
ort.env.wasm.numThreads = 1;   // GitHub Pages sends no COOP/COEP headers, so shared-memory threads are not available
ort.env.wasm.wasmPaths = { mjs: ROOT + 'vendor/ort/ort-wasm-simd-threaded.mjs?v=' + V, wasm: ROOT + 'vendor/ort/ort-wasm-simd-threaded.wasm?v=' + V };

const NETS = {
  nano: { file: 'yolox_nano', shape: [1, 3, 416, 416], prep: d => SNets.planar(d, 416, { bgr: true }), post: (o, m) => SNets.yolox(o, 416, m.thr) },
  tiny: { file: 'yolox_tiny', shape: [1, 3, 416, 416], prep: d => SNets.planar(d, 416, { bgr: true }), post: (o, m) => SNets.yolox(o, 416, m.thr) },
  pose: { file: 'movenet_lightning', shape: [1, 192, 192, 3], type: 'int32', prep: d => SNets.packed(d, 192 * 192, Int32Array), post: o => SNets.pose(o) },
  plate: { file: 'plate_det_384', shape: [1, 3, 384, 384], prep: d => SNets.planar(d, 384, { scale: 1 / 255 }), post: (o, m) => SNets.plateBoxes(o, m.thr) },
  ocr: { file: 'plate_ocr_xs', shape: [1, 64, 128, 3], type: 'uint8', prep: d => SNets.packed(d, 128 * 64, Uint8Array), post: o => SNets.plateText(o) },
};
const sessions = {};
const session = n => sessions[n] ||= ort.InferenceSession.create(ROOT + 'models/' + NETS[n].file + '.onnx?v=' + V, { executionProviders: ['wasm'], graphOptimizationLevel: 'all' })
  .catch(e => { delete sessions[n]; throw e; });

async function run(net, data, m) {
  const N = NETS[net], s = await session(net), t0 = performance.now();
  const out = await s.run({ [s.inputNames[0]]: new ort.Tensor(N.type || 'float32', N.prep(data), N.shape) });
  return { value: N.post(out[s.outputNames[0]].data, m), ms: performance.now() - t0 };
}
async function load(net) {   // create + warm up on a blank picture; a sane detector must find (almost) nothing in it
  const [, a, b, c] = NETS[net].shape, n = a === 3 ? b * c : a * b;
  let r; for (let i = 0; i < 3; i++) r = await run(net, new Uint8ClampedArray(4 * n).fill(114), { thr: 0.3 });
  if ((net === 'nano' || net === 'tiny') && r.value.length > 3) throw new Error(net + ' returned garbage on a blank picture');
  return { ms: r.ms };
}
let chain = Promise.resolve();   // one job at a time, in order
onmessage = ({ data: q }) => {
  chain = chain.then(async () => {
    try { postMessage({ id: q.id, ok: true, result: q.op === 'load' ? await load(q.net) : await run(q.net, q.data, q) }); }
    catch (e) { postMessage({ id: q.id, ok: false, error: String(e?.message || e) }); }
  });
};
