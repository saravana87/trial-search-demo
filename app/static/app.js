// The search page. One small state object (`view`), and functions that redraw from it.
// The server answers a question with a stream of JSON lines: first the sources, then the
// answer piece by piece, then the result of the checks. handle() takes them one at a time.

import {api, el} from "./dom.js";

const $ = (id) => document.getElementById(id);
const REGISTRY = "https://clinicaltrials.gov/study/";
const SECTION = {
  overview: "Overview, made from the record's fields",
  summary: "Summary",
  inclusion: "Inclusion criteria",
  exclusion: "Exclusion criteria",
  eligibility: "Eligibility criteria",
};
const NO_ANSWER = {
  model_off: ["Written answers are switched off right now.", "The search still works: the closest passages are listed here."],
  busy: ["The model is busy with other visitors.", "The closest passages are listed here. Try again in a minute for a written answer."],
  daily_limit: ["Today's limit of written answers is used up.", "The search still works: the closest passages are listed here."],
  model_unavailable: ["The model did not answer.", "The closest passages are listed here. Nothing was made up in its place."],
};

const view = {
  about: null,      // the filter lists and data facts, loaded once
  question: "",
  found: null,      // the "search" line: filters, sources, trials
  text: "",         // the answer so far
  done: null,       // the "done" line, or {error}
  queued: false,    // another visitor's answer is being written first
  loading: false,   // the model is not in memory yet
  askedAt: 0,
  stop: null,       // AbortController of the running request
};

// ---- Asking ----

async function ask(question, chosen) {
  view.stop?.abort();
  const stop = view.stop = new AbortController();
  Object.assign(view, {question, found: null, text: "", done: null, queued: false, loading: false, askedAt: Date.now()});
  $("ask-form").setAttribute("aria-busy", "true");
  $("result").hidden = false;
  render();
  $("result").scrollIntoView({block: "start"});

  try {
    const response = await fetch("/api/ask", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(chosen ? {question, filters: chosen} : {question}),
      signal: stop.signal,
    });
    if (!response.ok) {
      const problem = await response.json().catch(() => ({}));
      throw new Error(typeof problem.detail === "string" ? problem.detail : "That question was not accepted.");
    }
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let rest = "";
    for (;;) {
      const {value, done} = await reader.read();
      if (done) break;
      rest += value;
      for (let end; (end = rest.indexOf("\n")) >= 0; rest = rest.slice(end + 1)) handle(JSON.parse(rest.slice(0, end)));
    }
    if (!view.done) throw new Error("The connection ended before the answer was finished.");
  } catch (problem) {
    if (stop.signal.aborted) return;          // a newer question took over
    view.done = {error: problem.message || "The demo server could not be reached."};
    render();
  } finally {
    if (view.stop === stop) $("ask-form").removeAttribute("aria-busy");
  }
}

function handle(line) {
  if (line.type === "search") {
    view.found = line;
    showFilters();
    renderSources();
  } else if (line.type === "waiting") {
    view.queued = true;
  } else if (line.type === "loading") {
    view.loading = true;
  } else if (line.type === "text") {
    view.text += line.text;
  } else if (line.type === "done") {
    view.done = line;
    renderSources();
  }
  renderAnswer();
}

// ---- Drawing ----

function render() {
  renderAnswer();
  renderSources();
}

function renderAnswer() {
  const {found, done, text} = view;
  const parts = [el("h2", {}, "Answer"), el("p", {class: "asked"}, view.question)];

  if (done?.error) {
    parts.push(verdict("error", "That did not work.", [done.error]));
  } else if (!found) {
    parts.push(waiting("Searching the records"));
  } else if (found.nothing_found) {
    parts.push(found.matching_trials === 0
      ? verdict("plain", "No trial in this copy matches these filters.", ["Set a filter above back to Any to widen the search."])
      : verdict("plain", "Nothing in this copy is close enough to the question.", ["No answer was written, because there is nothing to base it on."]));
  } else if (done && done.answer === null) {
    parts.push(verdict("plain", ...splitNote(NO_ANSWER[done.why])));
  } else if (AGREED[agreedWord(text)] && done) {
    parts.push(verdict("plain", ...splitNote(AGREED[agreedWord(text)])));
  } else if (agreedWord(text) && !done) {                 // do not show the first letters of an agreed word
    parts.push(waiting("The model is reading the passages"));
  } else if (!text) {
    parts.push(waiting(view.loading ? "The model was resting. Loading it takes about half a minute"
      : view.queued ? "Waiting for another visitor's answer to finish" : "The model is reading the passages"));
  } else {
    parts.push(el("p", {class: "words", "data-writing": !done}, words(text, found.sources.length)));
    if (done) parts.push(checksBox(done.checks));
  }
  if (done?.stats?.seconds) parts.push(timing(found, done.stats));
  $("answer").replaceChildren(...parts);
}

/** The model has two agreed words it may write instead of an answer. They are never shown raw. */
const AGREED = {
  NOT_IN_DATA: ["The model found no answer in these passages.",
    "It read the closest passages, listed here, and said they do not answer the question. It did not guess."],
  NO_ADVICE: ["That is a question for a doctor, not for this demo.",
    "It asks for advice about a person, and the model's rules do not allow that. The passages it was given are listed here, so you can read what the public records say."],
};

/** The agreed word the text starts with, "maybe" while the first letters could still become one, or null. */
function agreedWord(text) {
  const start = text.trim();
  if (!start) return null;
  return Object.keys(AGREED).find((word) => start.startsWith(word))
    ?? (Object.keys(AGREED).some((word) => word.startsWith(start)) ? "maybe" : null);
}

/** The answer as text, with each [3] turned into a small button that points at source 3. */
function words(text, sourceCount) {
  return text.replaceAll("**", "").split(/(\[\d+\])/).map((piece) => {
    const number = /^\[(\d+)\]$/.exec(piece)?.[1];
    if (!number) return piece;
    const exists = Number(number) >= 1 && Number(number) <= sourceCount;
    return el("button", {
      class: "ref", type: "button", "data-n": number, "data-unknown": !exists,
      title: exists ? `Show source ${number}` : "This source does not exist",
      on: {mouseenter: () => light(number), focus: () => light(number), mouseleave: () => light(null),
           blur: () => light(null), click: () => showSource(number)},
    }, number);
  });
}

function checksBox(checks) {
  if (checks.passed) {
    const n = checks.sentences;
    return verdict("passed", "Checked by code, not by the model", [
      `${n === 1 ? "The sentence has" : `All ${n} sentences have`} a source number, and each number is a real passage on this page.`,
      "No trial is named that is not in the sources, and every number in the text is in its passage.",
      "This does not prove the wording is a fair reading. Read the passage to be sure.",
    ]);
  }
  return verdict("problems", "Code found problems with this answer", [
    ...checks.problems.map((problem) => `The answer ${problem}.`),
    "It is shown anyway so you can see it. Treat it with care.",
  ]);
}

function verdict(kind, title, lines = []) {
  return el("div", {class: "verdict", "data-kind": kind, role: "status"}, el("b", {}, title), el("ul", {}, lines.map((line) => el("li", {}, line))));
}

function splitNote(note) {
  return [note[0], [note[1]]];
}

function waiting(what) {
  const seconds = Math.round((Date.now() - view.askedAt) / 1000);
  return el("p", {class: "waiting"}, what, el("span", {class: "mono"}, `${seconds} s`));
}

function timing(found, stats) {
  return el("p", {class: "mono timing"},
    `search ${found.seconds} s · first word after ${stats.seconds_to_first_word} s · written in ${stats.seconds} s · ${stats.model}`);
}

function renderSources() {
  const {found, done} = view;
  const sources = found?.sources ?? [];
  const trials = new Map((found?.trials ?? []).map((trial) => [trial.nct_id, trial]));
  const used = done?.checks?.sources_used;

  $("sources-note").textContent = !found ? "" : sources.length
    ? `the ${sources.length} closest passages, ${found.how === "filters only" ? "newest trials first" : "best first"}` : "none";
  $("sources").replaceChildren(...sources.map((source) => {
    const trial = trials.get(source.nct_id);
    const long = source.body.length > 420;
    const card = el("li", {class: "source", id: `source-${source.n}`, "data-used": used ? (used.includes(source.n) ? "yes" : "no") : null},
      el("span", {class: "n"}, String(source.n)),
      el("h3", {}, el("a", {href: REGISTRY + source.nct_id, target: "_blank", rel: "noopener"}, trial.title)),
      el("p", {class: "mono meta"}, el("span", {}, source.nct_id), el("span", {}, SECTION[source.section]),
        used && !used.includes(source.n) ? el("span", {}, "not used in the answer") : null),
      el("p", {class: "body"}, source.body),
      long ? el("button", {class: "text-link toggle", type: "button", on: {click: (event) => {
        const open = card.toggleAttribute("data-open");
        event.target.textContent = open ? "Show less" : "Show all of it";
      }}}, "Show all of it") : null);
    return card;
  }));

  const shown = new Set(sources.map((source) => source.nct_id));
  const others = (found?.trials ?? []).filter((trial) => !shown.has(trial.nct_id));
  $("more").replaceChildren(...(others.length ? [
    el("h3", {}, "Other close matches"),
    el("ul", {}, others.map((trial) => el("li", {},
      el("a", {href: REGISTRY + trial.nct_id, target: "_blank", rel: "noopener"}, trial.title),
      el("span", {class: "mono"}, [trial.nct_id, ...trial.cities.slice(0, 3)].join(" · "))))),
  ] : []));
}

/** Light up source `number` and every button that points at it. null switches the light off. */
function light(number) {
  for (const node of document.querySelectorAll("[data-lit]")) node.removeAttribute("data-lit");
  if (number === null) return;
  $(`source-${number}`)?.setAttribute("data-lit", "");
  for (const node of document.querySelectorAll(`.ref[data-n="${number}"]`)) node.setAttribute("data-lit", "");
}

function showSource(number) {
  const card = $(`source-${number}`);
  if (!card) return;
  card.setAttribute("data-open", "");
  card.scrollIntoView({block: "nearest"});
  light(number);
}

// ---- The four filters ----

function fillFilters(about) {
  const lists = {
    status: about.statuses.map(([code, label, n]) => [code, `${label} (${n})`]),
    phase: about.phases.map(([code, label, n]) => [code, `${label} (${n})`]),
    state: about.states.map(([name, n]) => [name, `${name} (${n})`]),
    city: about.cities.map(([name, n]) => [name, `${name} (${n})`]),
  };
  for (const [name, options] of Object.entries(lists)) {
    const select = $("read").elements[name];
    select.append(...options.map(([value, label]) => el("option", {value}, label)));
    select.dataset.value = "";
    select.addEventListener("change", () => ask(view.question, chosenFilters()));
  }
}

function chosenFilters() {
  const pick = (name) => $("read").elements[name].value || null;
  return {status: pick("status"), phase: pick("phase"), state: pick("state"), city: pick("city")};
}

/** Put the filters the server used into the four boxes, and mark the ones it read from the question. */
function showFilters() {
  const {filters, read_from_question: read, matching_trials: matching} = view.found;
  for (const name of ["status", "phase", "state", "city"]) {
    const value = filters[name];
    const select = $("read").elements[name];
    select.value = value ?? "";
    select.dataset.value = select.value;            // CSS marks a filter that is set
    select.parentElement.dataset.from = value && read[name] === value ? "question" : "";
  }
  const named = filters.trial_ids.length ? `, only ${filters.trial_ids.join(" and ")} as named in the question` : "";
  $("read-count").textContent = `${matching} of ${view.about.facts.studies} trials match these filters${named}`;
}

// ---- Start ----

function showFacts(about) {
  const date = new Date(about.facts.registry_data_timestamp);
  const facts = {
    studies: Number(about.facts.studies).toLocaleString("en"),
    passages: Number(about.facts.passages).toLocaleString("en"),
    registry_date: date.toLocaleDateString("en-GB", {day: "numeric", month: "long", year: "numeric"}),
    model: about.model.name,
    search_model: about.model.search_model,
  };
  for (const node of document.querySelectorAll("[data-fact]")) {
    if (facts[node.dataset.fact]) node.textContent = facts[node.dataset.fact];
  }
}

$("ask-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const question = $("question").value.trim();
  if (question.length >= 3) ask(question, null);
});

// The model server takes a model out of memory after some minutes without use, and loading it again
// takes about half a minute. So ask for it when the page opens, and again at a click or key press
// when the last time is more than five minutes ago. The first question then waits less.
let wokenAt = 0;
function wake() {
  if (Date.now() - wokenAt < 5 * 60 * 1000) return;
  wokenAt = Date.now();
  fetch("/api/wake", {method: "POST"}).catch(() => {});      // only a head start: a failure changes nothing
}
addEventListener("pointerdown", wake);
addEventListener("keydown", wake);
wake();

// While waiting for the first word, keep the seconds counter moving.
setInterval(() => { if (!$("result").hidden && !view.done && !view.text) renderAnswer(); }, 1000);

try {
  view.about = await api("/api/about");
  showFacts(view.about);
  fillFilters(view.about);
  $("examples").replaceChildren(...view.about.examples.map((example) => el("button", {type: "button", on: {click: () => {
    $("question").value = example;
    ask(example, null);
  }}}, example)));
} catch (problem) {
  $("examples").replaceChildren(el("span", {class: "fine"}, `The demo could not load its data: ${problem.message}`));
}
