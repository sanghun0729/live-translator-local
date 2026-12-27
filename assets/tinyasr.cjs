// Offline, single-threaded TinyASR WebAssembly host. One model per caption worker.
"use strict";
const fs = require("node:fs");
const { gunzipSync } = require("node:zlib");
const readline = require("node:readline");
const { join } = require("node:path");
const [folder, weights, vad, hint] = process.argv.slice(2);
const reply = obj => process.stdout.write(JSON.stringify(obj) + "\n");
const fast = fs.readFileSync(join(folder, "tinyasr-relaxed.wasm"));
const wasm = WebAssembly.validate(fast) ? fast : fs.readFileSync(join(folder, "tinyasr.wasm"));
const api = new WebAssembly.Instance(new WebAssembly.Module(wasm),
  {env: {now: () => performance.now() / 1000}}).exports;

function string(ptr) {
  const bytes = new Uint8Array(api.memory.buffer);
  const end = bytes.indexOf(0, ptr);
  if (!ptr || end < ptr) throw new Error("Invalid TinyASR reply");
  return Buffer.from(bytes.buffer, ptr, end - ptr).toString("utf8");
}

function withBytes(data, fn) {
  const ptr = api.tinyasr_alloc(data.length);
  if (!ptr) throw new Error("TinyASR allocation failed");
  try {
    new Uint8Array(api.memory.buffer, ptr, data.length).set(data);
    return fn(ptr, data.length);
  } finally {
    api.tinyasr_dealloc(ptr, data.length);
  }
}

function create(fn) {
  return withBytes(Buffer.alloc(512), (err, size) => {
    const handle = fn(err, size);
    if (!handle) throw new Error(string(err).slice(0, 180));
    return handle;
  });
}

function load() {
  const unpack = path => gunzipSync(fs.readFileSync(path), {maxOutputLength: 64 * 1024 * 1024});
  return withBytes(unpack(weights), (w, n) =>
    withBytes(unpack(vad), (v, m) => create((e, s) => api.tinyasr_load(w, n, v, m, e, s))));
}

function recognize(model, audio) {
  const file = withBytes(Buffer.from("en\0"), lang =>
    create((e, n) => api.tinyasr_file_new(model, lang, 4, e, n)));
  try {
    if (hint) withBytes(Buffer.from(hint + "\0"), p => api.tinyasr_file_set_context(file, 0, p, 0, 1.5));
    const parts = [];
    function drain() {
      for (let p; (p = api.tinyasr_file_next(file));) {
        for (const part of JSON.parse(string(p))) parts.push(part.text);
      }
    }
    withBytes(audio, (p, n) => api.tinyasr_file_push(file, p, n / 4));
    drain();
    api.tinyasr_file_finish(file);
    drain();
    return parts.join(" ").trim();
  } finally {
    api.tinyasr_file_free(file);
  }
}

try {
  const model = load();
  const reader = readline.createInterface({input: process.stdin, crlfDelay: Infinity});
  reader.on("line", line => {
    try {
      reply({text: recognize(model, Buffer.from(line, "base64"))});
    } catch (error) {
      reply({error: error.message});
      process.exitCode = 1;
      reader.close();
      process.stdin.destroy();
    }
  });
  reader.on("close", () => api.tinyasr_free(model));
  reply({ready: true});
} catch (error) {
  reply({error: error.message});
  process.exitCode = 1;
}
