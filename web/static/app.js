"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const session = crypto.randomUUID();
const dollars = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const state = { mode: "budget", people: [], data: null, demo: false, noKey: false, todos: 0, searched: "" };

/* Page content is built with textContent, so nothing from a search result can become markup. */
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter(c => c !== null && c !== undefined && c !== false));
  return node;
}

async function api(path, body) {
  const res = await fetch(path, body === undefined ? undefined : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session, ...body }),
  });
  const out = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(typeof out.detail === "string" ? out.detail : `Request failed (${res.status})`);
  }
  return out;
}

function showBanner() {
  const notes = [];
  if (state.demo && state.mode === "planner") notes.push("SAMPLE DATA: flights, hotels and cars are made up until a RAPIDAPI_KEY is in .env.");
  if (state.noKey) notes.push("No ANTHROPIC_API_KEY, so chat will not work.");
  $("#banner").textContent = notes.join(" ");
  $("#banner").hidden = !notes.length;
}

/* --------------------------------------------------------------------------- chat */
function makeChat(root, mode, extra = () => ({}), done = () => {}) {
  const log = $(".log", root), form = $(".composer", root), box = $("textarea", root);
  const welcome = $(".welcome", root), button = $("button[type=submit]", form);
  let busy = false, conversation = 0;  // "New chat" starts the next one

  function waitFor(on) {
    busy = on;
    button.disabled = on;
  }

  function add(kind, content) {
    welcome.hidden = true;
    const body = el("div", { className: "body" });
    if (kind === "claude") {
      body.innerHTML = content;  // rendered by the server with raw HTML and images off
      $$("a", body).forEach(a => { a.target = "_blank"; a.rel = "noopener noreferrer"; });
    } else {
      body.textContent = content;
    }
    const mark = { you: ">", claude: "●", error: "!" }[kind];
    const msg = el("div", { className: `msg ${kind}` }, el("span", { className: "mark", textContent: mark }), body);
    log.append(msg);
    log.scrollTop = log.scrollHeight;
    return msg;
  }

  async function send(text) {
    if (busy || !text.trim()) return;
    waitFor(true);
    const mine = conversation;
    add("you", text.trim());
    box.value = "";
    const waiting = el("div", { className: "thinking", textContent: "✻ Thinking…" });
    log.append(waiting);
    log.scrollTop = log.scrollHeight;
    try {
      const out = await api("/api/chat", { mode, text, ...extra() });
      if (mine !== conversation) return;  // cleared while Claude was answering
      waiting.remove();
      done(out);
      add("claude", out.html);
    } catch (e) {
      if (mine !== conversation) return;
      waiting.remove();
      add("error", e.message);
      box.value = text;
    }
    waitFor(false);
    box.focus();
  }

  form.addEventListener("submit", e => { e.preventDefault(); send(box.value); });
  box.addEventListener("keydown", e => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(box.value); }
  });
  $$(".starters button", root).forEach(b => b.addEventListener("click", () => send(b.textContent)));

  return {
    async reset() {
      conversation += 1;
      waitFor(true);
      $$(".thinking", log).forEach(m => m.remove());
      try {
        await api("/api/reset", { mode });
        $$(".msg", log).forEach(m => m.remove());
        welcome.hidden = false;
      } finally {
        waitFor(false);
      }
    },
  };
}

/* ------------------------------------------------------------------- the trip form */
const field = key => $(`#trip [data-field="${key}"]`);
const chosenPeople = () => $$("#people input:checked").map(c => c.value);

function readForm() {
  const form = {};
  $$("#trip [data-field]").forEach(input => {
    const key = input.dataset.field;
    if (key === "going") form.going = chosenPeople();
    else if (key === "breakfast") form.breakfast = input.value === "true";
    else if (input.value !== "") form[key] = input.type === "number" ? Number(input.value) : input.value;
  });
  return form;
}

function applyPatch(filled, guessed) {
  for (const [key, value] of Object.entries(filled)) {
    if (key === "going") {
      $$("#people input").forEach(c => { c.checked = value.includes(c.value); });
    } else {
      field(key).value = String(value);
    }
    field(key).classList.toggle("guessed", guessed.includes(key));
    field(key).classList.add("flash");
    setTimeout(() => field(key).classList.remove("flash"), 1200);
  }
  if (Object.keys(filled).length) formChanged();
}

function formChanged() {
  const n = chosenPeople().length;
  $("#who-label").textContent = n ? `${n} ${n === 1 ? "person" : "people"}` : "Choose people";
  const shows = { hotel: field("lodging").value === "hotel", fly: field("travel_mode").value === "fly" };
  $$("#trip [data-show]").forEach(node => { node.hidden = !shows[node.dataset.show]; });
  checkStale();
  draftChanged();
}

/* Do the results on screen belong to an older version of the trip form? */
const outdated = () => Boolean(state.data) && JSON.stringify(readForm()) !== state.searched;

function checkStale() {
  const stale = outdated();
  $("#stale").hidden = $("#create-wait").hidden = !stale;
  $("#create").disabled = stale;
}

function buildPeople(people) {
  $("#people").replaceChildren(...people.map(p => el("label", { className: "person" },
    el("input", { type: "checkbox", value: p.name }),
    ` ${p.name}`,
    p.role === "coach" ? el("span", { className: "tag", textContent: "coach" }) : null,
    p.driver ? el("span", { className: "tag", textContent: "driver" }) : null)));
}

/* Venue and street suggestions from Google, used only when the server has a key for it.
   One token covers the typing and the pick, so Google counts them as one lookup. */
function addressLookup(input) {
  const box = input.closest(".lookup");
  const menu = el("div", { className: "popover suggestions", hidden: true });
  const note = el("p", { className: "hint", hidden: true });
  box.append(menu, note);
  menu.setAttribute("role", "listbox");
  let token = crypto.randomUUID(), timer, asked = 0, found = [], active = -1;

  function close() {
    clearTimeout(timer);
    asked += 1;  // an answer still on its way is no longer wanted
    menu.hidden = true;
    found = [];
    active = -1;
  }

  function show(...rows) {
    menu.replaceChildren(...rows);
    menu.hidden = false;
  }

  function highlight(next) {
    active = (next + found.length) % found.length;
    $$('[role="option"]', menu).forEach((row, i) => row.setAttribute("aria-selected", String(i === active)));
  }

  async function choose(s) {
    close();
    try {
      const a = await api("/api/place", { id: s.id, token });
      const parts = { street: a.street, city_state: a.city_state, zip: a.zip };
      const missing = Object.keys(parts).filter(key => !parts[key]);
      const filled = Object.fromEntries(Object.entries(parts).filter(([, value]) => value));
      if (input.dataset.field === "facility") filled.facility = s.name;
      applyPatch(filled, a.has_number ? [] : ["street"]);
      missing.forEach(key => field(key).classList.add("guessed"));  // left as it was, to be checked
      const names = { street: "street", city_state: "city", zip: "zip code" };
      note.textContent = missing.length
        ? `Google has no ${missing.map(key => names[key]).join(" or ")} for this place. Check what is highlighted.`
        : a.has_number ? "" : "Google has no street number for this place. Check the street address.";
      note.hidden = !note.textContent;
      input.dispatchEvent(new CustomEvent("picked"));
    } catch (e) {
      show(el("div", { className: "problem", textContent: e.message }));
    }
    token = crypto.randomUUID();
  }

  async function ask() {
    const mine = ++asked;
    try {
      const out = await api("/api/places", { query: input.value, token });
      if (mine !== asked) return;
      found = out.suggestions;
      active = -1;
      if (!found.length) { menu.hidden = true; return; }
      show(...found.map(s => {
        const row = el("div", {}, el("div", { textContent: s.name }),
          el("div", { className: "area", textContent: s.area }));
        row.setAttribute("role", "option");
        row.addEventListener("mousedown", e => e.preventDefault());  // keep the box focused
        row.addEventListener("click", () => choose(s));
        return row;
      }), el("div", { className: "attribution", textContent: "Google Maps" }));
    } catch (e) {
      if (mine === asked) show(el("div", { className: "problem", textContent: e.message }));
    }
  }

  input.addEventListener("input", () => {
    close();
    note.hidden = true;
    if (input.value.trim().length >= 3) timer = setTimeout(ask, 300);
  });
  input.addEventListener("keydown", e => {
    if (menu.hidden) return;
    if (e.key === "Escape") { e.preventDefault(); close(); }
    if (!found.length) return;
    if (e.key === "ArrowDown") { e.preventDefault(); highlight(active + 1); }
    if (e.key === "ArrowUp") { e.preventDefault(); highlight(active < 0 ? -1 : active - 1); }
    if (e.key === "Enter" && active >= 0) { e.preventDefault(); choose(found[active]); }
  });
  input.addEventListener("blur", close);
  input.form.addEventListener("reset", () => { close(); note.hidden = true; });

  return { ask, say(text) { note.textContent = text; note.hidden = !text; } };
}

const STREET_WORDS = {
  avenue: "ave", street: "st", road: "rd", drive: "dr", boulevard: "blvd", lane: "ln", court: "ct",
  place: "pl", highway: "hwy", parkway: "pkwy", circle: "cir", terrace: "ter", trail: "trl",
  north: "n", south: "s", east: "e", west: "w",
  northeast: "ne", northwest: "nw", southeast: "se", southwest: "sw",
};
const plain = text => (text.toLowerCase().match(/[a-z0-9]+/g) || []).map(w => STREET_WORDS[w] || w).join(" ");

/* Is this suggestion the street that was typed, in the town typed with it (if any)? */
function sameStreet(typed, city, s) {
  const street = plain(typed.replace(/\b\d{5}(-\d{4})?\s*$/, ""));
  const name = plain(s.name), area = plain(s.area) + " ";
  if (city && !area.startsWith(plain(city) + " ")) return false;
  return street === name
    || (street.startsWith(name + " ") && area.startsWith(street.slice(name.length + 1) + " "));
}

/* A street typed in full, without picking from the list, still gets its city, state and zip.
   Only a single match is used: the same street address often exists in several states. */
function townLookup(street) {
  const box = field("street"), town = field("city_state"), zipBox = field("zip");
  let tried = "", unsure = false;
  const typed = () => [box.value.trim(), town.value.trim(), zipBox.value.trim()];
  const needed = () => /^\d+\s+\S/.test(box.value.trim()) && !(town.value.trim() && zipBox.value.trim());

  async function fill() {
    const [line, city, zip] = typed();
    const key = `${line}|${city}|${zip}`;
    if (!needed()) {
      if (unsure && city && zip) { unsure = false; street.say(""); }  // filled in by hand since we asked
      return;
    }
    if (key === tried) return;
    tried = key;
    const token = crypto.randomUUID();
    try {
      const out = await api("/api/places", { query: [line, city, zip].filter(Boolean).join(", "), token });
      const matches = out.suggestions.filter(s => sameStreet(line, city, s));
      const a = matches.length === 1 && await api("/api/place", { id: matches[0].id, token });
      if (typed().join("|") !== key) return;  // changed while we were looking
      unsure = !a;
      if (!a) {
        street.say(matches.length ? "Several towns have this street. Click the box to pick yours, or type the city."
          : "No exact match for this street. Fill in the city and zip yourself.");
        return;
      }
      const filled = {};
      if (!city && a.city_state) filled.city_state = a.city_state;
      if (!zip && a.zip) filled.zip = a.zip;
      if (a.street && plain(a.street) !== plain(line)) filled.street = a.street;  // town was typed in the box
      applyPatch(filled, Object.keys(filled));  // highlighted, to be checked
      street.say("");
    } catch (e) {
      tried = "";  // a failed lookup is worth another go
      street.say(e.message);
    }
  }

  [box, town, zipBox].forEach(input => input.addEventListener("blur", fill));
  box.addEventListener("focus", () => { if (unsure && needed()) street.ask(); });
  ["input", "picked"].forEach(kind => box.addEventListener(kind, () => { unsure = false; }));
  box.addEventListener("keydown", e => {
    // Enter with nothing highlighted in the list means "that's the whole street".
    if (e.key === "Enter" && !e.defaultPrevented && needed()) { e.preventDefault(); box.blur(); }
  });
  box.form.addEventListener("reset", () => { tried = ""; unsure = false; });
}

/* ------------------------------------------------------------------------- results */
function flightTime(text) {  // "20-03-2027 02:11 PM"
  const [day, month, year] = text.slice(0, 10).split("-").map(Number);
  const date = new Date(year, month - 1, day);
  return `${date.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" })}, ${text.slice(11).replace(/^0/, "")}`;
}

const day = iso => new Date(iso + "T00:00").toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });

const miles = (o, where) => o.miles === null ? "distance unknown"
  : `${o.approx ? "about " : ""}${o.miles} mi ${where}`;

function bags(b) {
  if (!b) return null;
  if (b.checked) return "Checked bag included";
  return b.carry_on ? "Carry-on included" : "No bags included";
}

function stops(f) {
  if (!f.stops) return "nonstop";
  const where = f.layovers && f.layovers.length ? `: ${f.layovers.join(", ")}` : "";
  return `${f.stops} stop${f.stops === 1 ? "" : "s"}${where}`;
}

const bagLine = f => [bags(f.bags),
  f.bag_cost ? `+ about ${dollars.format(f.bag_cost)} in bag fees` : "nothing extra for your bags"].filter(Boolean).join(" · ");

const FARE = { checked: "", estimated: "about ", from: "from ", no_return: "from " };

const earlierHome = f => f.rate_per_ticket > f.from_rate
  ? `Listed at ${dollars.format(f.from_rate)}, which needs an earlier flight home` : null;

const selfTransfer = f => f.self_transfer ? "Self-transfer: you check in again between flights" : null;

function card({ category, id, title, price, per, distance, lines, warning }) {
  const picks = state.data.view.picks, suggested = state.data.view.suggested;
  const picked = category === "return" ? picks.return === Number(id) : picks[category] === id;
  const node = el("button", { type: "button", className: "card" + (picked ? " picked" : "") },
    el("div", { className: "row between" },
      el("strong", { textContent: title }),
      suggested[category] === id ? el("span", { className: "tag good", textContent: "Suggested" }) : null),
    el("div", { className: "figures" },
      el("span", { className: "price", textContent: price }),
      per ? el("span", { className: "hint", textContent: per }) : null,
      distance ? el("span", { className: "distance", textContent: distance }) : null),
    ...lines.filter(Boolean).map(text => el("div", { className: "line", textContent: text })),
    warning ? el("div", { className: "warn", textContent: warning }) : null);
  node.setAttribute("aria-pressed", String(picked));
  node.addEventListener("click", () => pick(category, String(id), node));
  return node;
}

function section(name, show, items, note) {
  const node = $(`#sec-${name}`);
  node.hidden = !show;
  $(".note", node).textContent = note || "";
  $(".cards", node).replaceChildren(...items);
}

function render(data) {
  state.data = data;
  const v = data.view, d = v.dates;
  const deadline = v.deadline.too_late
    ? `Too late: this was due ${day(v.deadline.submission_deadline)}`
    : `Submit by ${day(v.deadline.submission_deadline)}`;
  $("#trip-line").replaceChildren(
    el("strong", { textContent: `${day(d.depart)} to ${day(d.back)} · ${d.nights} night${d.nights === 1 ? "" : "s"}` }),
    el("span", { textContent: `${v.mileage.miles} mi from campus` }),
    el("span", { className: "badge " + (v.deadline.too_late ? "bad" : "good"), textContent: deadline }));
  $('[data-shift="days_before:-1"]').disabled = !Number(field("days_before").value);

  section("flights", v.sections.flights, v.flights.map(f => card({
    category: "flight", id: f.id, title: `${f.airline} ${f.flight_numbers}`,
    price: dollars.format(f.price), per: `${FARE[f.basis]}${dollars.format(f.rate_per_ticket)} each`,
    distance: miles(f, `from ${f.airport} to venue`),
    lines: [`${flightTime(f.departs)} → ${flightTime(f.arrives)}`,
      `Into ${f.airport} · ${stops(f)} · ${f.duration || ""}`, bagLine(f), earlierHome(f)],
    warning: f.basis === "no_return" ? "No flight home late enough on this airline" : selfTransfer(f),
  })), v.messages.flights);

  section("returns", v.sections.flights && v.picks.flight !== null, v.returns.map(r => card({
    category: "return", id: r.id, title: `${r.airline} ${r.flight_numbers}`,
    price: dollars.format(r.rate_per_ticket), per: "per person, round trip",
    lines: [`${flightTime(r.departs)} → ${flightTime(r.arrives)}`,
      `${stops(r)} · ${r.duration || ""}`, bagLine(r)],
    warning: selfTransfer(r),
  })), v.messages.returns);

  const from = v.sections.flights ? "from the airport" : "from campus";
  section("cars", v.sections.cars, v.cars.map(c => card({
    category: "car", id: c.id, title: `${c.vehicles_needed} × ${c.vehicle_type}`,
    price: dollars.format(c.price), per: `${dollars.format(c.price_per_vehicle)} per vehicle`,
    distance: c.at_airport ? "at the airport" : miles(c, from),
    lines: [`${c.supplier || "Supplier not given"} · ${c.pickup_location || ""}`, `${c.example} · ${c.seats} seats`,
      c.free_cancellation ? "Free cancellation" : null],
    warning: c.enough_drivers ? null : "Not enough approved drivers",
  })), v.messages.cars);

  section("hotels", v.sections.hotels, v.hotels.map(h => card({
    category: "hotel", id: h.id, title: h.name,
    price: dollars.format(h.price),
    per: h.rate_per_night ? `${dollars.format(h.rate_per_night)} per room per night` : "",
    distance: miles(h, "to venue"),
    lines: [h.address, [h.room_type, `${h.rooms} room(s)`].filter(Boolean).join(" · "),
      `Rated ${h.review_score ?? "?"} / 10 · ` + (h.breakfast_included === true ? "breakfast included"
        : h.breakfast_included === false ? "no breakfast" : "breakfast unknown")],
  })), v.messages.hotels);

  $("#bag-fees").hidden = !v.sections.flights;
  renderTotal(data);
  showPaperworkFields();
  $("#results").hidden = false;
}

function renderTotal({ quote: q, unpicked }) {
  const parts = [["Flights", q.flights], ["Bags (est.)", q.bags], ["Hotel", q.lodging], ["Cars", q.transport], ["Fees", q.registration]];
  let verdict;
  if (!q.total) verdict = null;
  else if (q.affordable === null) verdict = el("span", { className: "badge", textContent: "Budget check unavailable: " + q.problem });
  else if (!q.affordable) verdict = el("span", { className: "badge bad", textContent: `Over the ${q.semester} budget` });
  else if (q.covered_by_cash_on_hand === false) verdict = el("span", { className: "badge warnbg", textContent: "In budget, but needs money not yet received" });
  else verdict = el("span", { className: "badge good", textContent: `Fits the ${q.semester} budget` });
  $("#total").replaceChildren(
    el("div", { className: "row between" },
      el("div", {}, el("span", { className: "price", textContent: dollars.format(q.total) }),
        el("span", { className: "hint", textContent: unpicked.length ? ` so far · still to pick: ${unpicked.join(", ")}` : " estimated trip total" })),
      verdict),
    el("div", { className: "hint" , textContent: parts.map(([k, n]) => `${k} ${dollars.format(n)}`).join(" · ")
      + (q.cash_on_hand == null ? "" : ` · Cash on hand ${dollars.format(q.cash_on_hand)}`) }));
}

/* ------------------------------------------------------------------------- actions */
const paper = () => Object.fromEntries($$("#paperwork [data-paper]").filter(i => i.value !== "" && !i.closest("label").hidden).map(i => [i.dataset.paper, i.value]));
const confirmed = () => Object.fromEntries($$("#paperwork [data-confirm]").filter(i => i.value !== "" && !i.closest("label").hidden).map(i => [i.dataset.confirm, Number(i.value)]));
const fees = () => Object.fromEntries($$("[data-fee]").filter(i => i.value !== "").map(i => [i.dataset.fee, Number(i.value)]));
const planBody = () => ({ rate: Number($("#rate").value), fees: fees(), paperwork: paper(), confirmed: confirmed() });

async function search() {
  const button = $("#find");
  button.disabled = true;
  button.textContent = "Searching…";
  $("#search-error").textContent = "";
  try {
    const form = readForm();
    const data = await api("/api/search", { form, rate: Number($("#rate").value), fees: fees() });
    state.searched = JSON.stringify(form);
    $("#draft").hidden = $("#booking").hidden = true;
    $$("#paperwork [data-confirm]").forEach(i => { i.value = ""; });
    render(data);
    $("#results").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (e) {
    $("#search-error").textContent = e.message;
  }
  checkStale();  // the form may have been edited while searching
  button.disabled = false;
  button.textContent = "Find options";
}

async function refresh() {
  if (!state.data) return;
  try { render(await api("/api/view", planBody())); } catch (e) { $("#paper-error").textContent = e.message; }
}

const rentalPrice = data => data.view.cars.find(c => c.id === data.view.picks.car)?.price_per_vehicle;

async function pick(category, id, node) {
  node.classList.add("busy");
  $("#results").classList.add("loading");
  $("#paper-error").textContent = "";
  try {
    const key = { flight: "ticket_rate", return: "ticket_rate", hotel: "hotel_rate", car: "car_price" }[category];
    const changed = String(state.data.view.picks[category]) !== id;
    const body = planBody();
    if (changed) delete body.confirmed[key];  // that price was for the old pick
    let data = await api("/api/pick", { category, id, ...body });
    if (changed) $(`#paperwork [data-confirm="${key}"]`).value = "";
    const typed = $('#paperwork [data-confirm="car_price"]');
    if (category === "flight" && typed.value && rentalPrice(state.data) !== rentalPrice(data)) {
      typed.value = "";  // cars were searched again for this arrival
      data = await api("/api/view", planBody());
    }
    render(data);
    draftChanged();
  } catch (e) {
    alert(e.message);
  }
  $("#results").classList.remove("loading");
  node.classList.remove("busy");
}

function showPaperworkFields() {
  const v = state.data.view, fee = $('[data-paper="registration_fee_type"]').value;
  const lodging = field("lodging").value, mode = field("travel_mode").value;
  const when = {
    "fee-paid": fee === "online" || fee === "cash", "fee-online": fee === "online",
    driving: v.sections.cars || mode === "drive_own", own: mode === "drive_own",
    rental: v.sections.cars, hotel: v.sections.hotels && v.dates.nights > 0,
    free_stay: lodging === "free_stay", fly: v.sections.flights,
  };
  $$("#paperwork [data-when]").forEach(n => { n.hidden = !when[n.dataset.when]; });
}

function draftChanged() {
  if ($("#draft").hidden) return;
  $("#draft-stale").textContent = outdated()
    ? "The form changed. Press Find options, then create the itinerary again."
    : "Something changed. Press Create itinerary again.";
  $("#draft-stale").hidden = false;
  $("#approve").disabled = true;
}

function setStatus(text, kind) {
  $("#status").textContent = text;
  $("#status").className = "badge " + kind;
}

async function createItinerary() {
  $("#paper-error").textContent = "";
  try {
    const out = await api("/api/itinerary", planBody());
    $("#preview").innerHTML = out.html;  // rendered by the server with raw HTML and images off
    state.todos = out.todos.length;
    const warnings = [...out.warnings];
    if (out.todos.length) warnings.push(`${out.todos.length} item(s) marked "TODO: verify".`);
    $("#warnings").replaceChildren(...warnings.map(w => el("li", { textContent: w })));
    setStatus("Waiting for your review", "warnbg");
    $("#approve").disabled = out.unpicked.length > 0;
    $("#draft-stale").hidden = true;
    $("#changes").hidden = true;
    $("#review-note").textContent = out.unpicked.length
      ? `To turn on "Looks good", pick the ${out.unpicked.join(", ")} above, then press Create itinerary again.`
      : "";
    $("#dl-itinerary").href = `/api/download/${session}/itinerary.md`;
    $("#dl-roster").href = `/api/download/${session}/travel_roster.txt`;
    $("#draft").hidden = false;
    renderBooking(out.booking);
    $("#draft").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (e) {
    $("#paper-error").textContent = e.message;
  }
}

function renderBooking(steps) {
  const deadline = state.data.view.deadline;
  $("#submit-by").textContent = deadline.too_late
    ? `The itinerary was due ${day(deadline.submission_deadline)}. Talk to the school before spending anything.`
    : `First submit the itinerary, by ${day(deadline.submission_deadline)}. Spend nothing until it is approved.`;
  $("#steps").replaceChildren(...steps.map(s => el("li", {},
    el("a", { href: s.url, target: "_blank", rel: "noopener noreferrer", textContent: s.title }),
    el("ul", {}, ...s.steps.map(line => el("li", { textContent: line }))))));
  $("#booking").hidden = !steps.length;
}

/* -------------------------------------------------------------------------- wiring */
const budgetChat = makeChat($("#budget-chat"), "budget");
const plannerChat = makeChat($("#planner-chat"), "planner",
  () => ({ form: readForm(), rate: Number($("#rate").value) }), out => applyPatch(out.filled, out.guessed));

$$(".switch button").forEach(tab => tab.addEventListener("click", () => {
  state.mode = tab.dataset.mode;
  $$(".switch button").forEach(t => t.setAttribute("aria-selected", String(t === tab)));
  $("#budget").hidden = state.mode !== "budget";
  $("#planner").hidden = state.mode !== "planner";
  showBanner();
}));
$("#new-chat").addEventListener("click", () => {
  if (state.mode === "budget") return budgetChat.reset();
  if (state.data && !confirm("Start over? This clears the form, the results and the chat.")) return;
  plannerChat.reset().then(() => {
    $("#trip").reset();
    $("#paperwork").reset();
    $$("#people input").forEach(c => { c.checked = false; });
    $$(".guessed").forEach(n => n.classList.remove("guessed"));
    state.data = null;
    $("#results").hidden = $("#draft").hidden = $("#booking").hidden = true;
    formChanged();
  });
});

$("#trip").addEventListener("submit", e => { e.preventDefault(); $("#who").open = false; search(); });
$("#trip").addEventListener("input", e => {
  const changed = e.target.type === "checkbox" ? $("#who") : e.target;
  changed.classList.remove("guessed");
  formChanged();
});
$$("[data-who]").forEach(b => b.addEventListener("click", () => {
  $$("#people input").forEach(c => {
    const person = state.people.find(p => p.name === c.value);
    c.checked = b.dataset.who === "all" || (b.dataset.who === "players" && person.role === "player");
  });
  $("#who").classList.remove("guessed");
  formChanged();
}));
document.addEventListener("click", e => { if (!$("#who").contains(e.target)) $("#who").open = false; });

$$("[data-shift]").forEach(b => b.addEventListener("click", () => {
  const [key, by] = b.dataset.shift.split(":");
  field(key).value = Math.max(0, Number(field(key).value) + Number(by));
  search();
}));
$("#rate").addEventListener("input", e => { $("#rate-out").textContent = dollars.format(e.target.value); });
$("#rate").addEventListener("change", refresh);
$$("[data-fee]").forEach(i => i.addEventListener("change", () => { draftChanged(); refresh(); }));

$("#paperwork").addEventListener("change", e => {
  showPaperworkFields();
  draftChanged();
  if (e.target.dataset.confirm || e.target.dataset.paper.startsWith("registration_fee")
      || e.target.dataset.paper === "own_vehicles") refresh();
});
$("#paperwork").addEventListener("submit", e => { e.preventDefault(); createItinerary(); });

$("#approve").addEventListener("click", async () => {
  try {
    const out = await api("/api/approve", {});
    if (!out.final) throw new Error(out.error || "Not approved");
    setStatus("Approved", "good");
    const title = $("#preview h1");
    if (title) title.textContent = title.textContent.replace(" (DRAFT)", "");
    $("#approve").disabled = true;
    $("#changes").hidden = true;
    $("#review-note").textContent = "Approved. Nothing has been submitted or booked: download the itinerary and submit it yourself."
      + (state.todos ? ` ${state.todos} item(s) still say "TODO: verify".` : "")
      + (out.budget_row ? ` Added to the budget as a Proposed trip for ${out.budget_row.semester}: change its Type to Estimated to count it.` : "")
      + (out.budget_error ? ` ${out.budget_error}` : "");
  } catch (e) { $("#review-note").textContent = e.message; }
});
$("#needs-changes").addEventListener("click", () => { $("#changes").hidden = false; });
$("#changes").addEventListener("submit", async e => {
  e.preventDefault();
  try {
    await api("/api/changes", { section: Number($("select", e.target).value), note: $("input", e.target).value });
    setStatus("Changes requested", "bad");
    $("#approve").disabled = true;
    e.target.hidden = true;
    $("#review-note").textContent = "Change your picks above, then press Create itinerary again. If you change the trip form, press Find options first.";
  } catch (err) { $("#review-note").textContent = err.message; }
});

api("/api/config").then(config => {
  state.people = config.people;
  buildPeople(config.people);
  field("start_date").min = field("end_date").min = config.today;
  if (config.address_lookup) {
    addressLookup(field("facility"));
    townLookup(addressLookup(field("street")));
  }
  state.demo = config.demo;
  state.noKey = !config.has_claude_key;
  showBanner();
  formChanged();
}).catch(e => {
  $("#banner").textContent = e.message;
  $("#banner").hidden = false;
});
