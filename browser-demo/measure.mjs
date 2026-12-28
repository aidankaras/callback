// Load the built folder in a real browser: what a visitor waits for, whether anything leaves the
// folder's own address, and whether the check answers as it does in Python here.
//
//   node browser-demo/measure.mjs <built folder> <playwright's index.mjs> <chromium|firefox|webkit> <time|slow|leave|pairs> [pairs.json ...]
//
// time   three cold loads and three warm ones, then 200 checks of one line
// slow   one cold load at 4 Mbit/s
// leave  the page and its worker each try to reach another address; it must hear nothing
// pairs  every question that record_pairs.py wrote down, asked again and compared with the answer
//
// Each load does what a visitor would: it presses "Change 14 to 40" as soon as the button is there,
// and the clock stops when the check's answer stands under the box. The folder is served by this
// script on 127.0.0.1, compressed with gzip and with no policy of its own, as a plain static host
// does. The speed limit is in the server, so that it is the same for every engine, workers included.
import { createServer } from "node:http";
import { mkdtemp, readFile, readdir, rm, stat } from "node:fs/promises";
import { tmpdir } from "node:os";
import { extname, join, relative, sep } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";
import { isDeepStrictEqual, promisify } from "node:util";
import { pathToFileURL } from "node:url";
import { gzip } from "node:zlib";

const [folder, playwright, engine, what, ...pairFiles] = process.argv.slice(2);
const { [engine]: browserType } = await import(pathToFileURL(playwright));
const TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript",
  ".mjs": "text/javascript",
  ".wasm": "application/wasm",
  ".json": "application/json",
  ".py": "text/plain; charset=utf-8",
  ".txt": "text/plain; charset=utf-8",
  ".otf": "font/otf",
};
const BITS = what === "slow" ? 4_000_000 : 0;

const files = new Map();
for (const entry of await readdir(folder, { recursive: true })) {
  const path = join(folder, entry);
  if (!(await stat(path)).isFile()) continue;
  const raw = await readFile(path);
  const type = TYPES[extname(path)];
  // A zip or a wheel is packed already.
  const body = type ? await promisify(gzip)(raw, { level: 6 }) : raw;
  files.set(`/${relative(folder, path).split(sep).join("/")}`, { body, type });
}
files.set("/", files.get("/index.html"));

let sent = [];
let free = 0;
const server = createServer(async (request, response) => {
  const file = files.get(new URL(request.url, "http://here").pathname);
  sent.push({ path: request.url, bytes: file ? file.body.length : 0 });
  if (!file) {
    response.writeHead(404).end();
    return;
  }
  response.writeHead(200, {
    "Content-Type": file.type ?? "application/octet-stream",
    ...(file.type && { "Content-Encoding": "gzip" }),
    "Content-Length": file.body.length,
    "Cache-Control": "public, max-age=3600",
  });
  if (!BITS) {
    response.end(file.body);
    return;
  }
  // One line shared by all requests: a piece waits until those before it are through.
  for (let at = 0; at < file.body.length; at += 8192) {
    const piece = file.body.subarray(at, at + 8192);
    free = Math.max(free, performance.now()) + (piece.length * 8000) / BITS;
    await sleep(Math.max(0, free - performance.now()));
    response.write(piece);
  }
  response.end();
});
await new Promise((up) => server.listen(0, "127.0.0.1", up));
const origin = `http://127.0.0.1:${server.address().port}`;
// Another address, which lets anyone in and counts who came.
const heard = [];
const other = createServer((request, response) => {
  heard.push(request.url);
  response.writeHead(200, { "Access-Control-Allow-Origin": "*" }).end("heard");
});
await new Promise((up) => other.listen(0, "127.0.0.1", up));
const elsewhere = `http://127.0.0.1:${other.address().port}`;

const profiles = [];
const addresses = new Set();
async function visitor() {
  const profile = await mkdtemp(join(tmpdir(), "callback-demo-"));
  const context = await browserType.launchPersistentContext(profile);
  profiles.push([context, profile]);
  context.on("request", (request) => addresses.add(request.url()));
  return context;
}

const ANSWERED = /could not match 40/;
async function load(context) {
  sent = [];
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  page.on("console", (message) => message.type() === "error" && errors.push(message.text()));
  await page.goto(`${origin}/`, { waitUntil: "commit" });
  const button = page.locator(".try button").first();
  await button.click();
  const readableMs = await page.evaluate(
    () => performance.getEntriesByName("first-contentful-paint")[0]?.startTime ?? null,
  );
  const said = () => document.querySelector(".slip .changed").textContent;
  await page.waitForFunction(() => /still loading/.test(document.querySelector(".slip .changed").textContent)
    || /could not match 40/.test(document.querySelector(".slip .changed").textContent));
  const whileLoading = await page.evaluate(said);
  await page.waitForFunction(
    () => /could not match 40|could not load/.test(document.querySelector(".slip .changed").textContent),
    null,
    { timeout: 90_000 },
  );
  const answerMs = await page.evaluate(() => Math.round(performance.now()));
  const answer = await page.evaluate(said);
  if (!ANSWERED.test(answer)) throw new Error(`${answer} ${errors.join(" ")}`);
  return {
    page,
    load: {
      readableMs: readableMs && Math.round(readableMs),
      answerMs,
      whileLoading,
      requests: sent.length,
      bytes: sent.reduce((sum, one) => sum + one.bytes, 0),
      errors,
    },
  };
}
const middle = (numbers) => numbers.toSorted((a, b) => a - b)[Math.floor(numbers.length / 2)];

const out = { engine, what };
try {
  if (what === "leave") {
    const { page } = await load(await visitor());
    const tryIt = async (address) => {
      try {
        return `REACHED: ${await (await fetch(address)).text()}`;
      } catch (error) {
        return `refused: ${error}`;
      }
    };
    out.page = await page.evaluate(tryIt, `${elsewhere}/page`);
    out.worker = await page.workers()[0].evaluate(tryIt, `${elsewhere}/worker`);
    out.image = await page.evaluate(
      (address) =>
        new Promise((done) => {
          const image = new Image();
          image.onload = image.onerror = (event) => done(event.type);
          image.src = address;
        }),
      `${elsewhere}/image`,
    );
    const before = [...heard];
    // Premise: the other address can be heard at all, from a page without this policy.
    const plain = await (await visitor()).newPage();
    await plain.goto(`${elsewhere}/premise`);
    Object.assign(out, { heard: before, premise: heard.slice(before.length) });
  } else if (what === "pairs") {
    const { page } = await load(await visitor());
    const differences = [];
    const took = [];
    let count = 0;
    let asPage = 0;
    for (const name of pairFiles) {
      const { python, pairs } = JSON.parse(await readFile(name, "utf-8"));
      out.python = python;
      for (let at = 0; at < pairs.length; at += 100) {
        const some = pairs.slice(at, at + 100);
        const given = await page.workers()[0].evaluate((cases) => {
          const ask = self.python.globals.get("line").answer_json;
          return cases.map((one) => ask(JSON.stringify(one)));
        }, some.map((pair) => pair.case));
        given.forEach((text, i) => {
          const { ms, answer } = JSON.parse(text);
          took.push(ms);
          count += 1;
          asPage += "built" in some[i].case ? 1 : 0;
          if (!isDeepStrictEqual(answer, some[i].answer)) {
            differences.push({ text: some[i].case.text, here: some[i].answer, browser: answer });
          }
        });
      }
    }
    Object.assign(out, { count, asPage, differences: differences.length, oneCheckMs: middle(took) });
    out.examples = differences.slice(0, 5);
  } else {
    const cold = [];
    const warm = [];
    for (let run = 0; run < (what === "slow" ? 1 : 3); run += 1) {
      const context = await visitor();
      const { page, load: first } = await load(context);
      cold.push(first);
      await page.close();
      if (what === "slow") break;
      const again = await load(context);
      warm.push(again.load);
      if (run === 2) {
        const took = await again.page.evaluate(async () => {
          const times = [];
          const { value } = document.getElementById("wording");
          for (let i = 0; i < 200; i += 1) {
            const started = performance.now();
            await window.receiptsChecker.ask(0, `${value} ${i}`);
            times.push(performance.now() - started);
          }
          return times;
        });
        out.oneCheckMs = middle(took);
        out.slowestCheckMs = Math.max(...took);
      }
      await context.close();
    }
    Object.assign(out, { cold, warm });
    out.coldMs = middle(cold.map((one) => one.answerMs));
    if (warm.length) out.warmMs = middle(warm.map((one) => one.answerMs));
  }
  out.browser = profiles[0][0].browser()?.version();
  out.addresses = [...addresses].map((url) => url.replace(origin, "")).sort();
  console.log(JSON.stringify(out, null, 1));
} finally {
  for (const [context, profile] of profiles) {
    await context.close().catch(() => {});
    await rm(profile, { recursive: true, force: true, maxRetries: 5 }).catch(() => {});
  }
  server.close();
  other.close();
}
