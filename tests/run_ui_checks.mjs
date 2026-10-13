import assert from "node:assert/strict";
import { readFile, writeFile } from "node:fs/promises";
import { createHash } from "node:crypto";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";
import vm from "node:vm";
const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const require = createRequire(
  process.env.UI_TEST_DEPENDENCIES || resolve(root, "package.json"),
);
const { JSDOM } = require("jsdom");

const dom = new JSDOM(await readFile(resolve(root, "frontend/index.html"), "utf8"), {
  url: "http://127.0.0.1:8766/",
  runScripts: "outside-only",
});

const w = dom.window,
  d = w.document;
const results = [];
const check = (name, condition) => {
  assert.ok(condition, name);
  results.push({ test: name, result: "PASS" });
};
w.setInterval = () => 0;
w.HTMLDialogElement.prototype.showModal = function () {
  this.open = true;
};
w.HTMLDialogElement.prototype.close = function () {
  this.open = false;
};
const stamp = Date.now(),
  date = new Date(stamp).toLocaleDateString("en-CA", {
    timeZone: "Australia/Sydney",
  });
let failContext = false,
  failMine = false,
  deferred = null,
  hold = false;
const calls = [];
const offered = {
  batch_id: 1,
  source_id: 1,
  title: "Cafe meal",
  provider: "Cafe",
  source_title: "Cafe counter",
  source_kind: "OUTLET",
  unit_price: "4.50",
  reference_price: "12.00",
  available_portions: 3,
  pickup_start: new Date(stamp - 60000).toISOString(),
  pickup_end: new Date(stamp + 3600000).toISOString(),
  safe_until: new Date(stamp + 7200000).toISOString(),
  building_name: "Hall",
  room_or_spot: "Desk",
  directions: "Front desk",
  handling_notes: "Collect promptly",
};
const contexts = (profile) => {
  const provider =
    profile === "cafe_member" ? 1 : profile === "event_member" ? 2 : null;
  return {
    display_name: profile,
    can_claim: true,
    daily_limit: 2,
    server_time: new Date().toISOString(),
    memberships: provider
      ? [{ provider_id: provider, name: provider === 1 ? "Cafe" : "Society" }]
      : [],
    sources: [
      {
        source_id: 1,
        title: "Cafe counter",
        provider: "Cafe",
        source_kind: "OUTLET",
        can_manage: provider === 1,
      },
      {
        source_id: 2,
        title: "Society event",
        provider: "Society",
        source_kind: "EVENT",
        can_manage: provider === 2,
        event_start: offered.pickup_start,
        event_end: offered.pickup_end,
      },
    ],
    locations: provider
      ? [{ location_id: 1, building_name: "Hall", room_or_spot: "Desk" }]
      : [],
    batches: provider
      ? [
          {
            ...offered,
            batch_id: provider,
            source_id: provider,
            title:
              provider === 1 ? "Cafe private batch" : "Society private batch",
            status: "OPEN",
            total_portions: 3,
            pending_portions: 0,
            collected_portions: 0,
            disposition_portions: 0,
          },
        ]
      : [],
    pending: [],
  };
};
w.fetch = async (url, options) => {
  if (url === "/api/bootstrap")
    return {
      ok: true,
      json: async () => ({
        profiles: [
          "claimant",
          "second_claimant",
          "cafe_member",
          "event_member",
          "suspended",
        ],
        today: date,
        token: "test-token",
      }),
    };
  const request = JSON.parse(options.body);
  calls.push(request);
  const { profile, command } = request;
  if (hold && command === "context") {
    hold = false;
    await new Promise((r) => {
      deferred = r;
    });
  }
  if (
    profile === "suspended" ||
    (failContext && command === "context") ||
    (failMine && command === "mine")
  )
    return {
      ok: false,
      json: async () => ({
        error: "Access unavailable",
        outcome: "ROLLED_BACK",
      }),
    };
  let rows = [];
  if (command === "context") rows = [{ context: contexts(profile) }];
  if (command === "browse") rows = [offered];
  if (command === "allowance")
    rows = [{ remaining_portions: 2, used_portions: 0 }];
  if (command === "mine" && profile === "second_claimant")
    rows = [
      {
        ...offered,
        reservation_id: 77,
        quantity: 1,
        status: "CANCELLED",
        title: "Sam private booking",
      },
    ];
  return { ok: true, json: async () => ({ rows }) };
};
const context = dom.getInternalVMContext();
const modules = new Map();
async function load(path) {
  if (modules.has(path)) return modules.get(path);
  const mod = new vm.SourceTextModule(await readFile(path, "utf8"), {
    context,
    identifier: path,
  });
  modules.set(path, mod);
  await mod.link((specifier) => load(resolve(dirname(path), specifier)));
  return mod;
}
const ui = await load(resolve(root, "frontend/ui.js"));
await ui.evaluate();
const settle = async () => {
  for (let i = 0; i < 200; i++) {
    await new Promise((r) => setImmediate(r));
    if (!d.getElementById("profile").disabled) return;
  }
  throw Error("UI remained busy");
};
const byId = (id) => d.getElementById(id);
const switchTo = async (profile) => {
  byId("profile").value = profile;
  byId("profile").dispatchEvent(new w.Event("change"));
  await settle();
};
try {
  await settle();
  check(
    "student provider navigation hidden",
    d.querySelector('[data-view="provider"]').hidden,
  );
  check(
    "student management DOM contains no batches",
    byId("batches").querySelectorAll("article").length === 0,
  );
  check(
    "main navigation has labelled decorative icons",
    d.querySelectorAll('#main-nav svg[aria-hidden="true"]').length === 5,
  );
  byId("offers").querySelector("button").click();
  check(
    "student offer dialog opens",
    byId("action-dialog").open &&
      byId("dialog-content").textContent.includes("Cafe meal") === false &&
      byId("dialog-title").textContent === "Cafe meal",
  );
  byId("dialog-close").click();
  await switchTo("cafe_member");
  check(
    "switch clears prior dialog data",
    byId("dialog-content").children.length === 0 &&
      byId("dialog-title").textContent === "",
  );
  check(
    "member provider navigation visible",
    !d.querySelector('[data-view="provider"]').hidden &&
      !byId("provider").hidden,
  );
  check(
    "cafe owns exactly its source option",
    byId("source").options.length === 1 && byId("source").value === "1",
  );
  check(
    "cafe private batch shown",
    byId("batches").textContent.includes("Cafe private batch"),
  );
  d.querySelector('[data-work="publish"]').click();
  byId("publish-form").elements.title.value = "Private draft";
  await switchTo("event_member");
  check(
    "switch clears publication draft",
    byId("publish-form").elements.title.value === "",
  );
  check(
    "event source replaces cafe source",
    byId("source").options.length === 1 && byId("source").value === "2",
  );
  check(
    "event batches replace cafe batches",
    byId("batches").textContent.includes("Society private batch") &&
      !byId("batches").textContent.includes("Cafe private batch"),
  );
  await switchTo("second_claimant");
  check(
    "student switch empties all provider lists and selectors",
    ["batches", "collections", "outcomes", "source", "location"].every(
      (id) => byId(id).querySelectorAll("article, option").length === 0,
    ),
  );
  check(
    "student switch has own booking",
    byId("reservations").textContent.includes("Sam private booking"),
  );
  await switchTo("claimant");
  check(
    "second student history not retained",
    !byId("reservations").textContent.includes("Sam private booking"),
  );
  await switchTo("cafe_member");
  hold = true;
  byId("refresh").click();
  await new Promise((r) => setImmediate(r));
  check("profile switching disabled during request", byId("profile").disabled);
  check(
    "write buttons disabled during request",
    [...byId("batches").querySelectorAll("button")].every((b) => b.disabled),
  );
  deferred();
  await settle();
  failMine = true;
  byId("refresh").click();
  await settle();
  check(
    "partial refresh failure clears provider capability",
    d.querySelector('[data-view="provider"]').hidden &&
      byId("batches").querySelectorAll("article").length === 0,
  );
  check(
    "partial refresh failure shows error",
    byId("notice").classList.contains("error"),
  );
  failMine = false;
  await switchTo("event_member");
  await switchTo("suspended");
  check(
    "suspended clears all previous sensitive DOM",
    [
      "batches",
      "collections",
      "outcomes",
      "reservations",
      "source",
      "location",
      "dialog-content",
    ].every((id) => byId(id).querySelectorAll("article, option").length === 0),
  );
  check(
    "suspended exposes only collection guide",
    [...d.querySelectorAll("#main-nav button")]
      .filter((b) => !b.hidden)
      .map((b) => b.dataset.view)
      .join() === "guide",
  );
  const beforeGuide = calls.length;
  d.querySelector('[data-view="guide"]').click();
  await settle();
  check(
    "suspended account can read public guide without an API call",
    !byId("guide").hidden && calls.length === beforeGuide,
  );
  check("public guide has no account refresh control", byId("refresh").hidden);
  await switchTo("claimant");
  check(
    "valid account recovers after suspension",
    !byId("food").hidden && byId("offers").children.length === 1,
  );
  failContext = true;
  byId("refresh").click();
  await settle();
  check(
    "context failure fails closed",
    byId("offers").children.length === 0 && !byId("unavailable").hidden,
  );
  failContext = false;
  await switchTo("claimant");
  for (let i = 0; i < 2; i++) {
    d.querySelector('[data-view="guide"]').click();
    d.querySelector(".wordmark").click();
    await settle();
  }
  check("brand link repeatedly returns to account home", !byId("food").hidden);
  check(
    "requests use selected profile without actor injection",
    calls.every(
      (c) => !("user_id" in c.fields) && typeof c.profile === "string",
    ),
  );
  check(
    "decorative banner images have empty alt text",
    [...d.querySelectorAll(".photo-banner img")].every(
      (image) => image.getAttribute("alt") === "",
    ),
  );
  check(
    "no public AI caption remains",
    !d.body.textContent.includes("Original AI-generated illustration"),
  );
  const format = modules.get(resolve(root, "frontend/format.js")).namespace;
  check("decimal cents total is exact", format.total("0.10", 3) === "0.30");
  check(
    "large decimal avoids binary float multiplication",
    format.total("999999999999.99", 2) === "1999999999999.98",
  );
  check(
    "Sydney day follows daylight-saving timezone",
    format.dayOf("2026-10-10T13:30:00Z") === "2026-10-11",
  );
  const later = stamp + 6 * 3600000,
    window = format.publicationWindow(later);
  check(
    "publication defaults advance with current clock",
    Date.parse(window.start) === later + 600000,
  );
  check(
    "publication window stays ordered",
    Date.parse(window.start) < Date.parse(window.end) &&
      Date.parse(window.end) < Date.parse(window.safe),
  );
  const files = [
    "frontend/ui.js",
    "frontend/format.js",
    "frontend/presentation.js",
    "frontend/index.html",
    "frontend/style.css",
    "tests/run_ui_checks.mjs",
  ];
  const sha256 = {};
  for (const f of files)
    sha256[f] = createHash("sha256")
      .update(await readFile(resolve(root, f)))
      .digest("hex");
  await writeFile(
    resolve(root, "tests/UI_State_Check_Results.json"),
    JSON.stringify(
      {
        status: "PASS",
        generated_at_utc: new Date().toISOString(),
        passed: results.length,
        method:
          "DOM-level unit tests with jsdom and mocked API responses. Separate real HTTP/PostgreSQL and actual-browser evidence cover integration.",
        results,
        sha256,
      },
      null,
      2,
    ),
  );
  console.log(JSON.stringify({ status: "PASS", passed: results.length }));
} finally {
  w.close();
}
