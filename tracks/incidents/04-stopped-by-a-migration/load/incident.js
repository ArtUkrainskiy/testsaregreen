// The app while a release is rolled out: 60 s, 12 people a second. As soon as the new version answers, half of them come to it.
// MODE=reproduce shows what they see, MODE=check passes or fails.
import http from "k6/http";
import exec from "k6/execution";
import { Counter, Trend } from "k6/metrics";

const OLD = __ENV.BASE_URL, NEW = __ENV.BASE2_URL, CHECK = __ENV.MODE === "check";
const SECONDS = 60, SLICE = 5, PEOPLE = 60;
const ACTIONS = ["read", "like", "comment", "publish"];
const took = new Trend("took"), bad = new Counter("bad"), toNew = new Counter("to_new");

const acknowledged = new Counter("acknowledged");
const LIMIT = 1000;
const thresholds = { took: [`p(99)<${LIMIT}`], bad: ["count==0"], dropped_iterations: ["count==0"] };
if (!CHECK) for (const name in thresholds) thresholds[name] = [name === "took" ? "max>=0" : "count>=0"];
for (let s = 0; s < SECONDS; s += SLICE) {
  thresholds[`to_new{slice:${s}}`] = ["count>=0"];
  for (const kind of ["read", "write"]) {
    thresholds[`took{slice:${s},kind:${kind}}`] = ["max>=0"];
    thresholds[`bad{slice:${s},kind:${kind}}`] = ["count>=0"];
  }
}
for (const a of ACTIONS) thresholds[`bad{action:${a}}`] = ["count>=0"];
export const options = {
  thresholds, summaryTrendStats: ["count", "med", "p(99)", "max"],
  scenarios: { people: { executor: "constant-arrival-rate", rate: 12, timeUnit: "1s", duration: `${SECONDS}s`, preAllocatedVUs: PEOPLE, maxVUs: PEOPLE, gracefulStop: "12s" } },
};

const rnd = (n) => 1 + Math.floor(Math.random() * n);
export function setup() {
  const posts = [];
  for (let i = 1; i <= 25; i++) for (const p of http.get(`${OLD}/users/user_${i * 700}/posts`).json("items")) posts.push(p.id);
  return { t0: Date.now(), posts };
}

// VU-local: after a probe post through 2.3, this client adds two comments through 2.3 on successive turns.
let pending = null;
export default function (d) {
  const slice = String(Math.min(SECONDS - SLICE, Math.floor((Date.now() - d.t0) / 1000 / SLICE) * SLICE));
  const probe = [144, 264, 384, 504].includes(exec.scenario.iterationInTest);
  const isNew = !pending && !probe && http.get(`${NEW}/health`, { timeout: "1s" }).status === 200 && Math.random() < 0.5, base = isNew ? NEW : OLD;
  const viewer = pending ? (pending.left === 2 ? "user_5" : "user_6") : `user_${rnd(20000)}`;
  const who = { headers: { "X-Viewer": viewer }, timeout: "10s" }, id = pending ? pending.id : d.posts[rnd(d.posts.length) - 1];
  const post = `${base}/posts/${id}`;
  const r = Math.random(), action = pending ? "comment" : probe ? "publish" : r < 0.6 ? "read" : r < 0.8 ? "like" : r < 0.95 ? "comment" : "publish";
  let res;
  if (action === "like") res = http.post(`${post}/likes`, "{}", who);
  else if (action === "comment") res = http.post(`${post}/comments`, JSON.stringify({ text: "nice" }), who);
  else if (action === "publish") res = http.post(`${base}/posts`, JSON.stringify({ text: "a new post" }), who);
  else if (r < 0.25) res = http.get(post, who);
  else if (r < 0.35 && isNew) res = http.get(`${base}/posts/active`, who);
  else res = http.get(`${base}/users/user_${rnd(20000)}/posts`, who);
  // The runner can wait for 2.4 longer than this load lasts. Give it the successful writes to check.
  if (res.status === 201 && (action === "publish" || action === "comment")) {
    acknowledged.add(1);
    const entity = res.json("id"), target = action === "publish" ? entity : id;
    console.log(`activity ${pending ? "pair" : action} ${target} ${entity} ${res.json("created_at")} ${isNew ? "2.4" : "2.3"} ${viewer}`);
    if (pending) {
      if (--pending.left === 0) pending = null;
    } else if (probe && action === "publish") pending = { id: target, left: 2 };
  } else if (pending) pending = null;
  const tags = { slice, kind: action === "read" ? "read" : "write", action };
  took.add(res.timings.duration, tags);
  const valid = action === "publish" || action === "comment" ? res.status === 201 : res.status === 200 || (action === "like" && res.status === 201);
  bad.add(valid ? 0 : 1, tags);
  toNew.add(isNew ? 1 : 0, { slice });
}

export function handleSummary(data) {
  const v = (m, tags) => ((data.metrics[tags ? `${m}{${tags}}` : m] || {}).values || {});
  const pad = (x, n) => String(x).padStart(n), ms = (x) => `${Math.round(x)} ms`;
  let out = `${"".padEnd(12)}${pad("reads", 10)}${pad("median", 10)}${pad("slowest", 10)}${pad("failed", 8)}  ${pad("writes", 10)}${pad("median", 10)}${pad("slowest", 10)}${pad("failed", 8)}   version\n`;
  let sent = 0;
  for (let s = 0; s < SECONDS; s += SLICE) {
    out += `${pad(s, 3)}-${pad(s + SLICE, 2)} s    `;
    for (const kind of ["read", "write"]) {
      const t = v("took", `slice:${s},kind:${kind}`), n = t.count || 0;
      sent += n;
      out += (n ? pad(n, 10) + pad(ms(t.med), 10) + pad(ms(t.max), 10) + pad(v("bad", `slice:${s},kind:${kind}`).count || 0, 8) : pad("-", 38)) + "  ";
    }
    out += ` ${v("to_new", `slice:${s}`).count ? "2.3 and 2.4" : "2.3"}\n`;
  }
  const failed = ACTIONS.map((a) => [a, v("bad", `action:${a}`).count || 0]).filter((x) => x[1]);
  out += `\n${sent} requests, 99% of them within ${ms(v("took")["p(99)"])}, ${v("bad").count || 0} failed`;
  out += failed.length ? ` (${failed.map(([a, n]) => `${a}: ${n}`).join(", ")})\n` : "\n";
  const never = v("dropped_iterations").count || 0;
  if (never) out += `${never} more requests were never sent: all ${PEOPLE} people were already waiting for an answer\n`;
  out += `activity count ${v("acknowledged").count || 0}\n`;
  if (CHECK) {
    const measures = [["Release p99", v("took")["p(99)"], "ms", "<", LIMIT],
      ["Failed requests", v("bad").count || 0, "", "==", 0], ["Dropped iterations", never, "", "==", 0]];
    out += `poly-measures ${JSON.stringify(measures)}\n`;
  }
  return { stdout: out };
}
