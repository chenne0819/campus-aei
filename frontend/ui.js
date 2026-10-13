import { money, total, when, dayOf, publicationWindow } from "./format.js";
import { icon, decorateNavigation } from "./presentation.js";
const $ = (id) => document.getElementById(id);
const el = (tag, text, cls) => {
  const n = document.createElement(tag);
  if (text !== undefined) n.textContent = text;
  if (cls) n.className = cls;
  return n;
};
const labels = {
  claimant: "Student · Alex",
  second_claimant: "Student · Sam",
  cafe_member: "Provider · Campus café",
  event_member: "Provider · Student society",
  unit_member: "Provider · University unit",
  suspended: "Suspended account (test)",
};
let accountVersion = 0;
let boot,
  ctx = null,
  busy = false,
  view = "food",
  work = "batches",
  offers = [],
  reservations = [],
  outcomes = [],
  quota = 0,
  clockOffset = 0,
  hasData = false;
const now = () => Date.now() + clockOffset;
const member = () => !!ctx?.memberships.length;
const allowed = (v) =>
  v === "guide" ||
  v === "unavailable" ||
  (!!ctx &&
    (v === "bookings" ||
      (v === "provider" && member()) ||
      (["food", "places"].includes(v) && ctx.can_claim)));
function notice(text, error = false) {
  $("notice").textContent = text.replace(/^R\d+(?:\/R?\d+)*:\s*/, "");
  $("notice").className = error ? "error" : "";
  $("notice").hidden = false;
}
function lock(value) {
  busy = value;
  for (const id of [
    "profile",
    "quota-day",
    "filter",
    "source-filter",
    "search",
    "booking-filter",
    "batch-filter",
    "collection-search",
  ])
    $(id).disabled = value;
  document.querySelectorAll("button").forEach((b) => {
    b.disabled = value || b.dataset.blocked === "true";
  });
}
function button(text, handler, cls = "") {
  const b = el("button", text, cls);
  b.type = "button";
  b.addEventListener("click", handler);
  return b;
}
function blocked(b, reason) {
  b.dataset.blocked = "true";
  b.disabled = true;
  b.title = reason;
  return b;
}
function fact(dl, key, value) {
  dl.append(el("dt", key), el("dd", value));
}
function badge(status) {
  return el(
    "span",
    { CONFIRMED: "Awaiting collection", NO_SHOW: "Missed collection" }[
      status
    ] || status.replaceAll("_", " "),
    "badge " + status.toLowerCase(),
  );
}
function empty(box, title, text) {
  const n = el("div", undefined, "empty");
  n.append(el("h3", title), el("p", text));
  box.append(n);
  return n;
}
function setOptions(id, rows, placeholder) {
  const sel = $(id),
    previous = sel.value;
  sel.replaceChildren();
  if (placeholder) {
    const o = el("option", placeholder);
    o.value = "all";
    sel.append(o);
  }
  for (const [value, text] of rows) {
    const o = el("option", text);
    o.value = String(value);
    sel.append(o);
  }
  if ([...sel.options].some((o) => o.value === previous)) sel.value = previous;
}
async function api(command, fields = {}) {
  const version = accountVersion;
  const profile = $("profile").value;
  let r;
  try {
    r = await fetch("/api/action", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSF-Token": boot.token,
      },
      body: JSON.stringify({ profile, command, fields }),
    });
  } catch {
    throw new Error(
      "Connection interrupted. Refresh your reservations before retrying.",
    );
  }
  const data = await r.json();
  if (version !== accountVersion)
    throw new Error("Account changed. Refresh to continue.");
  if (!r.ok) {
    const e = new Error(data.error);
    e.outcome = data.outcome;
    throw e;
  }
  return data.rows;
}
function show(v, focus = false) {
  view = allowed(v)
    ? v
    : ctx
      ? member()
        ? "provider"
        : ctx.can_claim
          ? "food"
          : "bookings"
      : "unavailable";
  document.querySelectorAll(".view").forEach((s) => (s.hidden = s.id !== view));
  document.querySelectorAll("#main-nav [data-view]").forEach((b) => {
    b.hidden = !allowed(b.dataset.view);
    if (b.dataset.view === view) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  $("refresh").hidden = view === "guide";
  if (focus) $("main").focus({ preventScroll: true });
}
function showWork(w) {
  if (
    w === "publish" &&
    work !== "publish" &&
    !$("publish-form").elements.title.value
  )
    setDefaults();
  work = w;
  document
    .querySelectorAll(".work-view")
    .forEach((s) => (s.hidden = s.id !== "work-" + w));
  document.querySelectorAll("[data-work]").forEach((b) => {
    if (b.dataset.work === w) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
}
function resetData() {
  accountVersion++;
  $("action-dialog").close();
  $("dialog-content").replaceChildren();
  $("dialog-title").textContent = "";
  $("dialog-kicker").textContent = "";
  ctx = null;
  offers = [];
  reservations = [];
  outcomes = [];
  quota = 0;
  hasData = false;
  for (const id of [
    "offers",
    "reservations",
    "source-directory",
    "batches",
    "collections",
    "outcomes",
    "source",
    "location",
    "source-filter",
  ])
    $(id).replaceChildren();
  $("quota-count").textContent = "Unavailable";
  $("quota-detail").textContent = "Select an active eligible account.";
  $("identity-name").textContent = "Account unavailable";
  $("identity-role").textContent = "No active access";
  $("pending-count").textContent = "";
  $("offer-count").textContent = "";
  $("publish-form").reset();
  $("provider-title").textContent = "Provider workspace";
  $("member-access").textContent = "";
  show("unavailable");
}
async function refresh(resetView = false) {
  try {
    ctx = (await api("context"))[0].context;
  } catch (e) {
    resetData();
    throw e;
  }
  clockOffset = new Date(ctx.server_time).getTime() - Date.now();
  $("identity-name").textContent = ctx.display_name;
  $("identity-role").textContent = member()
    ? "Provider member" + (ctx.can_claim ? " · eligible to claim" : "")
    : ctx.can_claim
      ? "Eligible claimant"
      : "Existing reservations only";
  setOptions(
    "source",
    ctx.sources
      .filter((s) => s.can_manage)
      .map((s) => [
        s.source_id,
        `${s.title} · ${s.source_kind === "EVENT" ? "Event" : "Outlet"}`,
      ]),
  );
  setOptions(
    "location",
    ctx.locations.map((l) => [
      l.location_id,
      l.building_name + " · " + l.room_or_spot,
    ]),
  );
  setOptions(
    "source-filter",
    ctx.sources.map((s) => [s.source_id, s.title]),
    "All sources",
  );
  $("provider-title").textContent = ctx.memberships
    .map((m) => m.name)
    .join(" / ");
  $("member-access").textContent = "Active member · own-provider access";
  const calls = [
    "mine",
    ...(ctx.can_claim ? ["browse", "allowance"] : []),
    ...(member() ? ["outcomes"] : []),
  ];
  offers = [];
  reservations = [];
  outcomes = [];
  quota = 0;
  hasData = false;
  const data = await Promise.allSettled(
    calls.map((c) =>
      api(c, c === "allowance" ? { day: $("quota-day").value } : {}),
    ),
  );
  const errors = [];
  data.forEach((r, i) => {
    if (r.status === "rejected") {
      errors.push(r.reason.message);
      return;
    }
    const c = calls[i];
    if (c === "mine") reservations = r.value;
    if (c === "browse") offers = r.value;
    if (c === "outcomes") outcomes = r.value;
    if (c === "allowance") {
      quota = Number(r.value[0].remaining_portions);
      $("quota-count").textContent =
        `${quota} portion${quota === 1 ? "" : "s"} available`;
      $("quota-detail").textContent =
        `${r.value[0].used_portions} of ${ctx.daily_limit} portions allocated · free and discounted food share this allowance`;
    }
  });
  hasData = !errors.length;
  if (!hasData) {
    resetData();
    throw new Error(
      "Account data could not be refreshed. " + [...new Set(errors)].join(" "),
    );
  }
  render();
  show(
    resetView
      ? member()
        ? "provider"
        : ctx.can_claim
          ? "food"
          : "bookings"
      : view,
  );
}
async function reload(reset = false) {
  if (busy) return;
  lock(true);
  try {
    await refresh(reset);
  } catch (e) {
    notice(e.message, true);
  } finally {
    lock(false);
  }
}
async function act(command, fields, message) {
  if (busy) return false;
  lock(true);
  try {
    const rows = await api(command, fields);
    $("action-dialog").close();
    const id =
      rows[0]?.reservation_id || rows[0]?.batch_id || rows[0]?.disposition_id;
    notice(message + (id ? ` #${id}.` : ""));
    if (command === "publish") {
      $("publish-form").reset();
      pricing();
      setDefaults();
      showWork("batches");
    }
    try {
      await refresh();
    } catch (e) {
      notice("Saved successfully, but refreshing failed. " + e.message, true);
    }
    return true;
  } catch (e) {
    const msg =
      e.message.replace(/^R\d+(?:\/R?\d+)*:\s*/, "") +
      (e.outcome === "ROLLED_BACK" ? " No changes were saved." : "");
    if ($("action-dialog").open) {
      let n = $("dialog-error");
      if (!n) {
        n = el("div", undefined, "inline-error");
        n.id = "dialog-error";
        n.setAttribute("role", "alert");
        $("dialog-content").append(n);
      }
      n.textContent = msg;
    } else notice(msg, true);
    return false;
  } finally {
    lock(false);
  }
}
function dialog(kicker, title) {
  $("dialog-kicker").textContent = kicker;
  $("dialog-title").textContent = title;
  $("dialog-content").replaceChildren();
  $("action-dialog").showModal();
  return $("dialog-content");
}
function actions(form, text, handler) {
  const row = el("div", undefined, "dialog-actions");
  row.append(button("Go back", () => $("action-dialog").close(), "secondary"));
  const submit = el("button", text);
  submit.type = "submit";
  row.append(submit);
  form.append(row);
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    handler(Object.fromEntries(new FormData(form)));
  });
  return submit;
}
function field(form, label, name, type = "text", value = "") {
  const l = el("label", label),
    input = el("input");
  input.name = name;
  input.type = type;
  input.value = value;
  input.required = true;
  l.append(input);
  form.append(l);
  return input;
}
function offerDialog(r) {
  const box = dialog(
      r.source_kind === "EVENT" ? "EVENT COLLECTION" : "CAMPUS OUTLET",
      r.title,
    ),
    facts = el("dl", undefined, "facts");
  fact(facts, "From", r.provider + " · " + r.source_title);
  fact(
    facts,
    "Pickup",
    when(r.pickup_start) + " – " + when(r.pickup_end) + " (Sydney)",
  );
  fact(facts, "Where", r.building_name + " · " + r.room_or_spot);
  fact(facts, "Directions", r.directions);
  fact(facts, "Handling", r.handling_notes);
  fact(facts, "Safe until", when(r.safe_until) + " (provider supplied)");
  box.append(facts);
  const previous = reservations.find((x) => x.batch_id === r.batch_id);
  if (previous) {
    box.append(
      el(
        "p",
        `You already have reservation #${previous.reservation_id} for this batch (${previous.status.toLowerCase().replace("_", " ")}). Each batch can be booked only once, including after cancellation.`,
      ),
    );
    box.append(
      button("View my reservations", () => {
        $("action-dialog").close();
        show("bookings", true);
      }),
    );
    return;
  }
  const max = Math.min(quota, Number(r.available_portions));
  if (!hasData || max < 1 || now() >= new Date(r.pickup_end).getTime()) {
    box.append(
      el(
        "p",
        !hasData
          ? "Refresh account data before reserving."
          : max < 1
            ? "No allowance remains for this pickup date. Choose another date or cancel an eligible pending reservation."
            : "This pickup window has ended. Refresh to see current offers.",
      ),
    );
    return;
  }
  const form = el("form"),
    l = el("label", "Portions"),
    select = el("select");
  select.name = "quantity";
  for (let n = 1; n <= max; n++) {
    const o = el("option", String(n));
    o.value = String(n);
    select.append(o);
  }
  l.append(select);
  form.append(l);
  const sum = el("div", undefined, "dialog-total"),
    amount = el("strong", money(total(r.unit_price, 1)));
  sum.append(el("span", "Pay at collection"), amount);
  form.append(sum);
  select.addEventListener(
    "change",
    () => (amount.textContent = money(total(r.unit_price, select.value))),
  );
  box.append(
    el(
      "p",
      "Cancel before pickup ends if your plans change. A cancelled batch cannot be booked again. Missed collections still use your daily allowance.",
    ),
  );
  actions(form, "Confirm reservation", (fields) =>
    act(
      "reserve",
      { batch: String(r.batch_id), quantity: fields.quantity },
      "Reserved. Your pickup number is",
    ),
  );
  box.append(form);
}
function renderOffers() {
  const box = $("offers");
  box.replaceChildren();
  const filter = $("filter").value,
    source = $("source-filter").value,
    q = $("search").value.toLowerCase().trim();
  const rows = offers.filter(
    (r) =>
      dayOf(r.pickup_start) === $("quota-day").value &&
      (filter === "all" ||
        (filter === "free" && Number(r.unit_price) === 0) ||
        (filter === "paid" && Number(r.unit_price) > 0) ||
        r.source_kind === filter) &&
      (source === "all" || String(r.source_id) === source) &&
      (!q ||
        [r.title, r.provider, r.source_title]
          .join(" ")
          .toLowerCase()
          .includes(q)),
  );
  $("offer-count").textContent = `(${rows.length})`;
  if (!rows.length) {
    empty(
      box,
      "Nothing on this board yet.",
      "No matching offers for this pickup date. Change the date or filters, or check back later.",
    );
    return;
  }
  for (const r of rows) {
    const card = el("article", undefined, "offer");
    card.dataset.batch = String(r.batch_id);
    const top = el("div", undefined, "offer-top");
    top.append(badge(r.source_kind === "EVENT" ? "EVENT" : "OUTLET"));
    const price = el("div", money(r.unit_price), "price");
    price.append(
      el(
        "small",
        Number(r.unit_price) > 0
          ? "per portion · usually " + money(r.reference_price)
          : "no payment needed",
      ),
    );
    top.append(price);
    card.append(
      top,
      el("h3", r.title),
      el("p", r.provider + " · " + r.source_title, "source"),
    );
    const facts = el("dl", undefined, "facts");
    fact(facts, "Pickup", when(r.pickup_start) + " – " + when(r.pickup_end));
    fact(facts, "Where", r.building_name + " · " + r.room_or_spot);
    card.append(facts);
    const previous = reservations.find((x) => x.batch_id === r.batch_id),
      bottom = el("div", undefined, "offer-bottom");
    bottom.append(
      el(
        "span",
        previous
          ? "Already booked · " +
              previous.status.toLowerCase().replace("_", " ")
          : `${r.available_portions} portion${Number(r.available_portions) === 1 ? "" : "s"} available`,
        "stock",
      ),
      button(
        previous
          ? "View booking details"
          : quota > 0
            ? "View & reserve"
            : "View details",
        () => offerDialog(r),
        previous || quota < 1 ? "secondary" : "",
      ),
    );
    card.append(bottom);
    box.append(card);
  }
}
function renderPlaces() {
  const box = $("source-directory");
  box.replaceChildren();
  for (const [kind, title] of [
    ["OUTLET", "Campus outlets"],
    ["EVENT", "One-off events"],
  ]) {
    const rows = (ctx?.sources || []).filter((s) => s.source_kind === kind);
    if (!rows.length) continue;
    const group = el("section", undefined, "directory-group");
    group.append(el("h2", title));
    rows.forEach((s) => {
      const row = el("article", undefined, "source-row"),
        info = el("div"),
        available = offers.filter((o) => o.source_id === s.source_id);
      info.append(badge(kind), el("h3", s.title), el("p", s.provider));
      if (kind === "EVENT")
        info.append(
          el(
            "p",
            `Event schedule: ${when(s.event_start)} – ${when(s.event_end)} (Sydney). Food pickup times are listed on each offer.`,
          ),
        );
      info.append(
        el(
          "p",
          available.length
            ? `${available.length} available offer${available.length === 1 ? "" : "s"}`
            : "No food offers currently available",
        ),
      );
      row.append(
        icon(
          kind === "EVENT" ? "calendar-event" : "building-store",
          "source-icon",
        ),
        info,
      );
      const b = button(
        available.length ? "View available food" : "No offers right now",
        () => {
          $("source-filter").value = String(s.source_id);
          $("filter").value = "all";
          $("search").value = "";
          $("quota-day").value = dayOf(available[0].pickup_start);
          show("food", true);
          reload();
        },
      );
      if (!available.length)
        blocked(b, "This source has no currently available food offers.");
      row.append(b);
      group.append(row);
    });
    box.append(group);
  }
  if (!box.children.length)
    empty(
      box,
      "No registered sources",
      "Sources are provisioned by the project administrator.",
    );
}
function confirmAction(kicker, title, description, command, fields, success) {
  const box = dialog(kicker, title);
  box.append(el("p", description));
  const form = el("form");
  actions(
    form,
    command === "cancel"
      ? "Cancel reservation"
      : command === "close"
        ? "Close batch"
        : "Withdraw batch",
    () => act(command, fields, success),
  );
  box.append(form);
}
function renderReservations() {
  const box = $("reservations");
  box.replaceChildren();
  const filter = $("booking-filter").value,
    rows = [...reservations]
      .reverse()
      .filter((r) => filter === "all" || r.status === filter);
  if (!rows.length) {
    empty(
      box,
      "No reservations to show",
      ctx?.can_claim
        ? "Use Find food to reserve a portion, or choose a different status."
        : "Choose a different status to view your existing reservations.",
    );
    return;
  }
  for (const r of rows) {
    const card = el("article", undefined, "reservation");
    card.dataset.reservation = String(r.reservation_id);
    const number = el("div", undefined, "ticket-number");
    number.append(
      el("small", "Pickup number"),
      el("strong", "#" + r.reservation_id),
    );
    const info = el("div");
    info.append(
      badge(r.status),
      el("h3", r.title),
      el("p", `${r.quantity} portion${r.quantity === 1 ? "" : "s"}`, "small"),
    );
    const facts = el("dl", undefined, "facts");
    fact(
      facts,
      "Pickup",
      when(r.pickup_start) + " – " + when(r.pickup_end) + " (Sydney)",
    );
    fact(facts, "Where", r.building_name + " · " + r.room_or_spot);
    info.append(facts);
    const details = el("details");
    details.append(
      el("summary", "Directions & handling"),
      el("p", r.directions),
      el("p", r.handling_notes),
      el("p", "Safe until " + when(r.safe_until) + " (provider supplied)"),
    );
    info.append(details);
    const side = el("div", undefined, "reservation-action");
    side.append(
      el(
        "small",
        r.status === "CONFIRMED"
          ? "Pay at collection"
          : r.status === "COLLECTED"
            ? "Collection total"
            : "Original booking total",
      ),
      el("strong", money(total(r.unit_price, r.quantity)), "price"),
    );
    if (r.status === "CONFIRMED" && now() < new Date(r.pickup_end).getTime())
      side.append(
        button(
          "Cancel reservation",
          () =>
            confirmAction(
              "YOUR RESERVATION",
              "Cancel pickup #" + r.reservation_id + "?",
              "This releases its allowance. You cannot reserve this same batch again.",
              "cancel",
              { reservation: String(r.reservation_id) },
              "Reservation cancelled. Its allowance was released.",
            ),
          "secondary",
        ),
      );
    if (r.status === "CONFIRMED" && now() >= new Date(r.pickup_end).getTime())
      info.append(
        el(
          "p",
          "Pickup ended. Awaiting provider closure. These portions still count toward the pickup-date allowance.",
          "status-note",
        ),
      );
    if (r.status === "NO_SHOW")
      info.append(
        el(
          "p",
          "Missed collection. These portions still count toward that day’s allowance.",
          "status-note",
        ),
      );
    card.append(number, info, side);
    box.append(card);
  }
}
function ledger(card, values) {
  const row = el("div", undefined, "ledger");
  for (const [key, value] of values) {
    const item = el("div", key);
    item.append(el("strong", String(value)));
    row.append(item);
  }
  card.append(row);
}
function renderBatches() {
  const box = $("batches");
  box.replaceChildren();
  for (const r of (ctx?.batches || []).filter(
    (b) =>
      $("batch-filter").value === "all" || b.status === $("batch-filter").value,
  )) {
    const card = el("article", undefined, "batch-row");
    card.dataset.batch = String(r.batch_id);
    const head = el("div", undefined, "row-head"),
      info = el("div");
    info.append(
      badge(r.status),
      el("h3", r.title),
      el("p", `Batch #${r.batch_id} · ${r.source_title}`),
      el("p", when(r.pickup_start) + " – " + when(r.pickup_end) + " (Sydney)"),
    );
    head.append(info, el("strong", money(r.unit_price), "price"));
    card.append(head);
    ledger(card, [
      ["Total", r.total_portions],
      ["Awaiting pickup", r.pending_portions],
      ["Collected", r.collected_portions],
      ["Destinations", r.disposition_portions],
    ]);
    const actions = el("div", undefined, "row-actions");
    if (r.status === "OPEN") {
      const ended = now() >= new Date(r.pickup_end).getTime(),
        cmd = ended ? "close" : "withdraw";
      actions.append(
        el(
          "p",
          ended
            ? "Pickup ended. Close this batch to record pending bookings as missed."
            : "This offer is open. Withdrawing cancels its pending bookings.",
        ),
        button(
          ended ? "Close batch" : "Withdraw batch",
          () =>
            confirmAction(
              "BATCH #" + r.batch_id,
              (ended ? "Close" : "Withdraw") + " this batch?",
              ended
                ? "Pending bookings become NO_SHOW and keep their daily allocation. A closed batch cannot reopen."
                : "Pending bookings are cancelled and their allocation released. Existing pickups and payments remain. A withdrawn batch cannot reopen.",
              cmd,
              { batch: String(r.batch_id) },
              ended
                ? "Batch closed. Pending bookings are now NO_SHOW."
                : "Batch withdrawn. Pending bookings were cancelled.",
            ),
          "secondary",
        ),
      );
    } else
      actions.append(
        el(
          "p",
          "Final state. This batch cannot be edited, reopened or withdrawn again.",
        ),
      );
    card.append(actions);
    box.append(card);
  }
  if (!box.children.length)
    empty(
      box,
      "No matching batches",
      "Publish an offer or choose a different status.",
    );
}
function collectDialog(r) {
  const box = dialog("PICKUP #" + r.reservation_id, "Confirm this collection");
  box.append(
    el("p", r.claimant + " · " + r.title),
    el("p", `${r.quantity} portion(s) · ${money(r.amount_due)} due`),
  );
  const form = el("form");
  if (Number(r.unit_price) > 0) {
    const input = field(
      form,
      "Amount paid (AUD)",
      "amount",
      "text",
      r.amount_due,
    );
    input.inputMode = "decimal";
    const label = el("label", "Payment method"),
      sel = el("select");
    sel.name = "method";
    for (const value of ["CARD", "CASH"]) {
      const o = el("option", value === "CARD" ? "Card" : "Cash");
      o.value = value;
      sel.append(o);
    }
    label.append(sel);
    form.append(label);
    box.append(
      el("p", "Confirm the exact amount received at the collection point."),
    );
  } else box.append(el("p", "This is free food. No payment is recorded."));
  actions(form, "Confirm collection", (fields) =>
    act(
      "collect",
      { reservation: String(r.reservation_id), ...fields },
      "Collection confirmed. Pickup and any payment were saved together.",
    ),
  );
  box.append(form);
}
function renderCollections() {
  const box = $("collections");
  box.replaceChildren();
  $("pending-count").textContent = `(${ctx?.pending.length || 0})`;
  const q = $("collection-search").value.trim().replace("#", "");
  for (const r of (ctx?.pending || []).filter(
    (r) => !q || String(r.reservation_id).includes(q),
  )) {
    const card = el("article", undefined, "collection-row");
    card.dataset.reservation = String(r.reservation_id);
    const head = el("div", undefined, "row-head"),
      info = el("div");
    info.append(
      el("span", "Pickup #" + r.reservation_id, "badge"),
      el("h3", r.title),
      el("p", r.claimant + " · " + r.quantity + " portion(s)"),
      el("p", when(r.pickup_start) + " – " + when(r.pickup_end) + " (Sydney)"),
    );
    head.append(info, el("strong", money(r.amount_due), "price"));
    card.append(head);
    const ready =
        r.claimant_eligible &&
        r.batch_status === "OPEN" &&
        now() >= new Date(r.pickup_start).getTime() &&
        now() < new Date(r.pickup_end).getTime(),
      reason = !r.claimant_eligible
        ? "Claimant is no longer eligible."
        : now() < new Date(r.pickup_start).getTime()
          ? "Collection has not started."
          : now() >= new Date(r.pickup_end).getTime()
            ? "Pickup ended. Close the batch to record a missed collection."
            : "The batch is not open.";
    const row = el("div", undefined, "row-actions"),
      b = button("Confirm pickup", () => collectDialog(r));
    if (!ready) blocked(b, reason);
    row.append(
      el(
        "p",
        ready
          ? "Match the pickup number with the claimant before confirming."
          : reason,
      ),
      b,
    );
    card.append(row);
    box.append(card);
  }
  if (!box.children.length)
    empty(
      box,
      "No pending collections",
      "New reservations for your provider will appear here.",
    );
}
function disposeDialog(r) {
  const box = dialog("BATCH #" + r.batch_id, "Record a food destination");
  box.append(
    el("p", r.title),
    el("p", `${r.unaccounted_portions} portions remain unaccounted for.`),
  );
  const form = el("form"),
    q = field(form, "Additional portions", "quantity", "number", "1");
  q.min = "1";
  q.max = String(r.unaccounted_portions);
  q.step = "1";
  const label = el("label", "Destination"),
    sel = el("select");
  sel.name = "method";
  for (const [value, text] of [
    ["DONATED_OTHER", "Donated elsewhere"],
    ["COMPOSTED", "Composted"],
    ["DISPOSED", "Disposed"],
    ["UNKNOWN", "Unknown destination"],
  ]) {
    const o = el("option", text);
    o.value = value;
    sel.append(o);
  }
  label.append(sel);
  form.append(label);
  actions(form, "Record destination", (fields) =>
    act(
      "dispose",
      { batch: String(r.batch_id), ...fields },
      "Destination recorded. Ledger entry",
    ),
  );
  box.append(form);
}
function renderOutcomes() {
  const box = $("outcomes");
  box.replaceChildren();
  for (const r of outcomes) {
    const card = el("article", undefined, "outcome-row");
    card.dataset.batch = String(r.batch_id);
    card.append(el("span", "Batch #" + r.batch_id, "badge"), el("h3", r.title));
    ledger(card, [
      ["Total", r.total_portions],
      ["Collected", r.collected_portions],
      ["Destinations recorded", r.disposition_portions],
      ["Of which unknown", r.recorded_unknown_portions],
      ["Unaccounted", r.unaccounted_portions],
    ]);
    const row = el("div", undefined, "row-actions");
    row.append(
      el(
        "p",
        "Record only additional portions. Completed balances leave this queue.",
      ),
      button("Record destination", () => disposeDialog(r)),
    );
    card.append(row);
    box.append(card);
  }
  if (!box.children.length)
    empty(
      box,
      "Everything is accounted for",
      "No closed or withdrawn batches currently need destination records for your provider.",
    );
}
function render() {
  renderOffers();
  renderPlaces();
  renderReservations();
  renderBatches();
  renderCollections();
  renderOutcomes();
}
function pricing() {
  const paid = $("price-type").value === "paid";
  $("price-label").hidden = !paid;
  $("reference-label").hidden = !paid;
  $("price").readOnly = !paid;
  $("reference").disabled = !paid;
  $("reference").required = paid;
  if (!paid) {
    $("price").value = "0";
    $("reference").value = "";
  } else if ($("price").value === "0") $("price").value = "";
}
function setDefaults() {
  const defaults = publicationWindow(now());
  for (const key of ["start", "end", "safe"]) $(key).value = defaults[key];
}
$("dialog-close").addEventListener("click", () => $("action-dialog").close());
$("action-dialog").addEventListener("cancel", (e) => {
  if (busy) e.preventDefault();
});
for (const b of document.querySelectorAll("#main-nav [data-view]"))
  b.addEventListener("click", () => {
    if (busy) return;
    show(b.dataset.view, true);
    $("notice").hidden = true;
    if (b.dataset.view !== "guide") reload();
  });
for (const b of document.querySelectorAll("[data-work]"))
  b.addEventListener("click", () => {
    if (!busy && member()) showWork(b.dataset.work);
  });
$("refresh").addEventListener("click", () => reload());
$("quota-day").addEventListener("change", () => {
  if (!$("quota-day").value) $("quota-day").value = boot.today;
  reload();
});
for (const id of ["filter", "source-filter"])
  $(id).addEventListener("change", renderOffers);
$("search").addEventListener("input", renderOffers);
$("clear-filters").addEventListener("click", () => {
  $("filter").value = "all";
  $("source-filter").value = "all";
  $("search").value = "";
  renderOffers();
});
$("booking-filter").addEventListener("change", renderReservations);
$("batch-filter").addEventListener("change", renderBatches);
$("collection-search").addEventListener("input", renderCollections);
$("price-type").addEventListener("change", pricing);
$("profile").addEventListener("change", () => {
  resetData();
  $("notice").hidden = true;
  $("search").value = "";
  $("filter").value = "all";
  $("source-filter").value = "all";
  $("collection-search").value = "";
  $("booking-filter").value = "all";
  $("batch-filter").value = "all";
  $("quota-day").value = dayOf(now());
  pricing();
  setDefaults();
  showWork("batches");
  document.querySelector(".demo-switch").open = false;
  reload(true);
});
$("publish-form").addEventListener("submit", (e) => {
  e.preventDefault();
  act(
    "publish",
    Object.fromEntries(new FormData(e.target)),
    "Offer published. Batch",
  );
});
document.querySelector(".wordmark").addEventListener("click", (event) => {
  event.preventDefault();
  if (busy) return;
  show(
    ctx
      ? ctx.can_claim
        ? "food"
        : member()
          ? "provider"
          : "bookings"
      : "guide",
    true,
  );
  if (ctx) reload();
});
async function init() {
  decorateNavigation();
  try {
    const r = await fetch("/api/bootstrap");
    if (!r.ok) throw new Error("Unable to open the local application.");
    boot = await r.json();
    $("profile").replaceChildren();
    for (const key of boot.profiles) {
      const o = el("option", labels[key] || key);
      o.value = key;
      $("profile").append(o);
    }
    $("quota-day").value = boot.today;
    setDefaults();
    await reload(true);
  } catch (e) {
    resetData();
    notice(e.message, true);
  }
}
// Refresh time-sensitive controls without submitting an action or interrupting a form.
setInterval(() => {
  if (view === "guide" || view === "unavailable") return;
  if (!busy && !$("action-dialog").open && view !== "provider") reload();
  else if (!busy && !$("action-dialog").open && work !== "publish") reload();
}, 60000);
init();
