// Everything the site shows about the test comes from the saved results in ../runs. Nothing here is typed by hand.
import fs from "node:fs";
import path from "node:path";

const root = path.resolve(process.cwd(), "..");
const read = (p) => JSON.parse(fs.readFileSync(path.join(root, p), "utf8"));

export const changes = read("site/src/data/changes.json");
export const COLOURS = { Microsoft: "#1F7FD0", Alphabet: "#19A98A", Amazon: "#C97A00", Meta: "#5B2DA8", Oracle: "#9C1C3C", CoreWeave: "#4A5B70" };

const companies = read("config/companies.json").companies;
const nameOf = Object.fromEntries(companies.map((c) => [c.ticker, c.name]));
const groupOf = Object.fromEntries(companies.map((c) => [c.ticker, c.group]));

// The newest saved answer for each filing: the one the locked method gave.
const latest = {};
for (const file of fs.readdirSync(path.join(root, "runs/answers"))) {
  const a = read("runs/answers/" + file);
  if (!latest[a.filing] || a.time > latest[a.filing].time) latest[a.filing] = a;
}
const answers = Object.values(latest);

export const YEARS = Array.from({ length: 11 }, (_, i) => 2016 + i);

/** Server life in each annual report: a figure, a range, or null when the report gives none for servers. */
export function lives(company) {
  return YEARS.map((year) => {
    const a = answers.find((x) => {
      const [ticker, end, form] = x.filing.split("_");
      return nameOf[ticker] === company && form === "10-K" && Number(end.slice(0, 4)) === year;
    });
    if (!a) return { year, report: false };
    const life = a.answer.stated_lives.find((l) => l.asset === "servers");
    if (!life) return { year, report: true };
    const passage = a.passages.find((p) => p.id === life.passage);
    return { year, report: true, min: life.min_years, max: life.max_years,
      source: { quote: life.quote, section: passage.section, url: passage.url, period: a.filing.split("_")[1] } };
  });
}

function tally(method, group) {
  const items = read(`runs/score_${method}_${group}.json`).items;
  const count = (rows) => ({ right: rows.filter((i) => i.right).length, of: rows.length });
  const noChange = (i) => i.what.startsWith("no new change");
  const all = (rows) => ({
    found: count(rows.filter((i) => i.kind === "finding" && !noChange(i))),
    quiet: count(rows.filter((i) => i.kind === "finding" && noChange(i))),
    details: count(rows.filter((i) => i.kind === "detail")),
    life: count(rows.filter((i) => i.kind === "stated life")),
    again: count(rows.filter((i) => i.kind === "repeated mention")),
    invented: rows.filter((i) => i.kind === "false alarm").length,
  });
  // One change can appear in two reports: once when announced, once when it happened.
  const seen = {};
  for (const i of items.filter((x) => x.kind === "finding" && !noChange(x))) {
    const id = i.what.split(" ")[0];
    seen[id] = seen[id] || i.right;
  }
  const changesFound = { right: Object.values(seen).filter(Boolean).length, of: Object.keys(seen).length };
  return { ...all(items), changesFound, tags: all(items.filter((i) => i.tags)), wrong: items.filter((i) => !i.right) };
}
export const score = { ai: { test: tally("ai", "test"), build: tally("ai", "build") },
  keyword: { test: tally("baseline", "test"), build: tally("baseline", "build") } };
// A detail can only be marked once its change is found. The AI found every change, so its total is the full number of details.
for (const g of ["test", "build"]) {
  if (score.ai[g].found.right !== score.ai[g].found.of) throw new Error("the AI missed a change, so the total number of details is unknown");
  score.keyword[g].details.of = score.ai[g].details.of;
}
if (score.ai.test.wrong.length !== 5 || score.ai.build.wrong.length !== 0) throw new Error("the list of mistakes on the trust page no longer matches the results");

export const pct = (c) => `${Math.round((100 * c.right) / c.of)}%`;

const calls = {};
for (const line of fs.readFileSync(path.join(root, "runs/ledger.jsonl"), "utf8").trim().split("\n")) {
  const e = JSON.parse(line);
  calls[e.call] = e;
}
const inGroup = (e, g) => groupOf[e.filing.split("_")[0]] === g;
const testCalls = Object.values(calls).filter((e) => inGroup(e, "test"));
export const cost = { all: Object.values(calls).reduce((s, e) => s + e.usd, 0), test: testCalls.reduce((s, e) => s + e.usd, 0), testReports: testCalls.length };
export const model = [...new Set(answers.map((a) => a.model))].join(", ");
export const dataDate = new Date(answers.map((a) => a.time).sort().at(-1)).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });

const reference = read("reference/reference.json");
export const reports = Object.fromEntries(["build", "test"].map((g) => {
  const rows = reference.filings.filter((f) => f.group === g);
  return [g, { all: rows.length, unmarked: rows.filter((f) => f.reference === "not_scored").length }];
}));
export const byCompany = companies.map((c) => {
  const rows = reference.filings.filter((f) => f.ticker === c.ticker);
  const items = read(`runs/score_ai_${c.group}.json`).items.filter((i) => i.filing.startsWith(c.ticker + "_"));
  const of = (kind) => { const r = items.filter((i) => i.kind === kind); return { right: r.filter((i) => i.right).length, of: r.length }; };
  return { name: c.name, group: c.group, reports: rows.length, checked: rows.filter((f) => f.reference !== "not_scored").length, found: of("finding"), details: of("detail"), life: of("stated life") };
});

// The wording is fixed, so the build stops if a number in it no longer matches the saved results.
const t = score.ai.test, k = score.keyword.test, b = score.ai.build, kb = score.keyword.build;
const same = (what, actual, written) => { if (String(actual) !== String(written)) throw new Error(`${what}: the site says ${written}, the results say ${actual}`); };
same("changes found", `${t.changesFound.right} of ${t.changesFound.of}`, "8 of 8");
same("word search, test", `${k.changesFound.right} of ${k.changesFound.of}`, "2 of 8");
same("word search, practice", `${kb.changesFound.right} of ${kb.changesFound.of}`, "6 of 6");
same("AI, practice", `${b.changesFound.right} of ${b.changesFound.of}`, "6 of 6");
same("facts", `${t.details.right} of ${t.details.of} ${pct(t.details)}`, "70 of 74 95%");
same("facts backed by labels", `${t.tags.details.right} of ${t.tags.details.of}`, "60 of 64");
same("changes backed by labels", `${t.tags.found.right} of ${t.tags.found.of}`, "9 of 9");
same("first row", t.found.of, 11);
same("reports with no change", `${t.quiet.right} of ${t.quiet.of}`, "5 of 5");
same("word search extras", k.invented, 2);
same("reports", `${reports.test.all} ${reports.test.unmarked} ${reports.test.all + reports.build.all}`, "36 21 59");
same("cost", `${cost.test.toFixed(2)} ${cost.all.toFixed(2)} ${Math.round((100 * cost.test) / cost.testReports)}`, "1.64 3.80 5");
same("model", model, "claude-opus-5-6");
same("date", dataDate, "22 December 2026");
