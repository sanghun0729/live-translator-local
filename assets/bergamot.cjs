// Offline English-to-Korean translation with Mozilla's pinned Bergamot WASM build.
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const readline = require("node:readline");
const vm = require("node:vm");
const { zstdDecompressSync } = require("node:zlib");
const { Worker, isMainThread, parentPort, workerData } = require("node:worker_threads");

async function startEngine({ engineDir, modelDir }) {
    const context = vm.createContext({ WebAssembly, performance, TextEncoder, TextDecoder,
        Uint8Array, ArrayBuffer, setTimeout, clearTimeout, console });
    const load = vm.runInContext(fs.readFileSync(path.join(engineDir, "engine.js"), "utf8") + "\nloadBergamot", context);
    const engine = await new Promise((resolve, reject) => {
        const module = load({
            INITIAL_MEMORY: 41943040,
            print: () => {},
            printErr: message => console.error(message),
            wasmBinary: fs.readFileSync(path.join(engineDir, "engine.wasm")),
            onAbort: reason => reject(new Error(String(reason))),
            onRuntimeInitialized: () => queueMicrotask(() => resolve(module))
        });
    });
    function aligned(key, alignment, maxBytes) {
        const compressed = fs.readFileSync(path.join(modelDir, key + ".zst"));
        const data = zstdDecompressSync(compressed, { maxOutputLength: maxBytes });
        if (data.length !== maxBytes) throw new Error("Invalid " + key + " size");
        const memory = new engine.AlignedMemory(data.length, alignment);
        memory.getByteArrayView().set(data);
        return memory;
    }
    const vocab = new engine.AlignedMemoryList();
    vocab.push_back(aligned("srcvocab", 64, 791280));
    vocab.push_back(aligned("trgvocab", 64, 815353));
    const config = ["beam-size: 1", "normalize: 1.0", "word-penalty: 0", "max-length-break: 128",
        "mini-batch-words: 1024", "workspace: 128", "max-length-factor: 2.0", "skip-cost: true",
        "cpu-threads: 0", "quiet: true", "quiet-translation: true", "gemm-precision: int8shiftAlphaAll",
        "alignment: soft"].join("\n") + "\n";
    const model = new engine.TranslationModel("en", "ko", config, aligned("model", 256, 43849787),
        aligned("lex", 64, 6449612), vocab, null);
    const service = new engine.BlockingService({ cacheSize: 0 });
    function translate(text) {
        const messages = new engine.VectorString();
        const options = new engine.VectorResponseOptions();
        try {
            messages.push_back(text);
            options.push_back({ qualityScores: false, alignment: true, html: false });
            const responses = service.translate(model, messages, options);
            try {
                const response = responses.get(0);
                try { return response.getTranslatedText().trim(); }
                finally { response.delete(); }
            } finally { responses.delete(); }
        } finally {
            options.delete();
            messages.delete();
        }
    }
    translate("Good morning.");
    parentPort.on("message", texts => parentPort.postMessage({ translations: texts.map(translate) }));
    parentPort.postMessage({ ready: true });
}

if (isMainThread) {
    const [engineDir, modelDir] = process.argv.slice(2);
    const worker = new Worker(__filename, { workerData: { engineDir, modelDir } });
    worker.on("message", message => process.stdout.write(JSON.stringify(message) + "\n"));
    worker.on("error", error => {
        process.stdout.write(JSON.stringify({ error: error.message }) + "\n", () => process.exit(1));
    });
    const input = readline.createInterface({ input: process.stdin });
    input.on("line", line => worker.postMessage(JSON.parse(line)));
    // The Python worker may be forcibly stopped while WASM is busy. Its pipe closes
    // in that case, and this main thread can terminate without waiting for inference.
    input.on("close", () => process.exit(0));
} else {
    startEngine(workerData).catch(error => { throw error; });
}
