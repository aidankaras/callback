// Runs the repository's own Python, in a worker so that the page never freezes. It is told a line
// and a wording, and answers what the receipts server would.
import { loadPyodide } from "./pyodide/pyodide.mjs";

// The worker is started from an address that has no folder (see checker.js), so every file is
// asked for by its place beside this one.
const beside = (name) => new URL(name, import.meta.url).href;

async function file(name) {
  const got = await fetch(beside(name));
  if (!got.ok) throw new Error(`${name}: ${got.status}`);
  return got.arrayBuffer();
}

// Pyodide has its main file started while it still arrives, which a browser does only if the host
// calls the file application/wasm. Not every host does, so any other is read whole first. And when
// the file doesn't arrive or doesn't run, Pyodide writes that to the console and waits for ever,
// so it is heard here, where the page can be told.
const broken = new Promise((_, fail) => {
  const streaming = WebAssembly.instantiateStreaming;
  if (!streaming) return;
  WebAssembly.instantiateStreaming = async (asked, imports) => {
    try {
      const got = await asked;
      if (!got.ok) throw new Error(`${got.url}: ${got.status}`);
      if (got.headers.get("Content-Type") === "application/wasm") {
        return await streaming.call(WebAssembly, got, imports);
      }
      return await WebAssembly.instantiate(await got.arrayBuffer(), imports);
    } catch (error) {
      fail(error);
      throw error;
    }
  };
});

async function start() {
  const [python, core, line, person] = await Promise.all([
    loadPyodide({ indexURL: beside("./pyodide/"), packages: ["pydantic", "pyyaml"] }),
    file("./core.zip"),
    file("./line.py"),
    file("./person.json"),
  ]);
  python.FS.mkdirTree("/repo");
  python.unpackArchive(core, "zip", { extractDir: "/repo" });
  python.FS.writeFile("/repo/line.py", new Uint8Array(line));
  python.runPython("import sys; sys.path.insert(0, '/repo'); import line; line.without_pdf()");
  const page = python.globals.get("line").Page(new TextDecoder().decode(person));
  page.check(0, "One check before the first real one"); // it imports the rest
  // For browser-demo/measure.mjs, which asks this Python the test suite's questions.
  self.python = python;
  return page;
}

const ready = Promise.race([start(), broken]);
ready.then(
  () => postMessage({ ready: true }),
  (error) => postMessage({ failed: String(error) }),
);
onmessage = async ({ data }) => {
  try {
    const page = await ready;
    postMessage({ id: data.id, answer: JSON.parse(page.check(data.line, data.text)) });
  } catch (error) {
    postMessage({ id: data.id, failed: String(error) });
  }
};
