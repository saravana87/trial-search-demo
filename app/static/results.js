// The results page. It shows results/questions.json (the 30 questions), results/evals.json and results/tests.txt.

import {api, el} from "./dom.js";

const $ = (id) => document.getElementById(id);
const MODES = [["words", "Words only (baseline)"], ["meaning", "Meaning only"], ["both", "Both merged (the website)"]];

function tile(number, label) {
  return el("div", {}, el("b", {}, String(number)), el("span", {}, label));
}

function table(caption, heads, rows) {
  return el("div", {class: "scroll"}, el("table", {class: "table"},
    el("caption", {}, caption),
    el("thead", {}, el("tr", {}, heads.map((head) => el("th", {}, head)))),
    el("tbody", {}, rows.map((cells) => el("tr", {}, cells.map((cell) =>
      cell instanceof Node ? cell : el("td", {}, String(cell))))))));
}

function showSearch(search) {
  $("search-numbers").replaceChildren(...MODES.map(([mode, label]) =>
    tile(`${search.totals[mode].hits} of ${search.totals[mode].possible}`, `${label}: trials found that the registry lists`)));
  $("search-table").replaceWith(table("Topic by topic", ["Question", "Registry lists", ...MODES.map(([, label]) => label)],
    search.cases.map((row) => [row.question, row.registry_lists,
      ...MODES.map(([mode]) => el("td", {class: "num"}, `${row[mode].hits} of ${row.possible}`))])));
}

function showCloseness(closeness, threshold) {
  $("threshold").textContent = threshold;
  $("closeness-table").replaceWith(table("Closeness of the best passage, by kind of question",
    ["Kind of question", "Questions", "Lowest", "Highest", "Stopped before the model"],
    Object.entries(closeness).map(([kind, c]) => [kind, c.questions,
      el("td", {class: "num"}, c.lowest), el("td", {class: "num"}, c.highest),
      el("td", {class: "num"}, `${c.stopped_by_threshold} of ${c.questions}`)])));
}

function showAnswers(answers) {
  $("answer-models").replaceChildren(...Object.entries(answers).map(([name, result]) => {
    const s = result.summary;
    return el("div", {},
      el("h3", {class: "mono"}, name),
      el("div", {class: "numbers"},
        tile(`${s.as_expected} of ${s.of}`, "questions handled as expected"),
        tile(s.wrong_and_not_flagged, "wrong and shown without a warning"),
        tile(`${s.median_seconds} s`, `median time for a written answer (slowest ${s.slowest_seconds} s)`),
        tile(`${s.closed_book_ids_not_in_the_data} of ${s.closed_book_ids_named}`,
          "trial IDs the model named without passages that are not in the data")),
      table("Question by question", ["Question", "Expected", "What happened", "As expected", "Time", "Asked again"],
        result.cases.map((c) => [
          c.question,
          c.expect.replaceAll("_", " "),
          c.outcome + (c.problems.length ? `: ${c.problems.join("; ")}` : ""),
          el("td", {"data-ok": c.ok ? "yes" : "no"}, c.ok ? "yes" : "no"),
          el("td", {class: "num"}, c.stats.seconds ? `${c.stats.seconds} s` : "-"),
          el("td", {class: "num"}, c.second_run_seconds ? `${c.second_run_seconds} s` : "-"),
        ])));
  }));
}

const MARKS = {right: "Right", short: "Too short", missed: "Missed"};

/** The 30 questions, asked before and after the fix: the counts at the top, one cell in each strip for each
 *  question, and the full list. */
function showQuestions(questions) {
  for (const round of ["before", "after"]) {
    const marked = (mark) => questions.filter((q) => q[round].mark === mark);
    for (const node of document.querySelectorAll(`[data-${round}]`)) node.textContent = marked(node.dataset[round]).length;
    $(`strip-${round}`).replaceChildren(...Object.keys(MARKS).flatMap(marked).map((q) =>
      el("i", {"data-mark": q[round].mark, title: `${MARKS[q[round].mark]}: ${q.question}`})));
  }
  const answer = ({mark, said}) => el("td", {"data-mark": mark}, el("b", {}, `${MARKS[mark]}.`), ` ${said}`);
  $("questions-table").replaceChildren(table("", ["Question", "The right result", "Before the fix", "After the fix"],
    questions.map((q) => [q.question, q.right, answer(q.before), answer(q.after)])));
}

const results = await api("/api/results");
if (results.questions) showQuestions(results.questions.questions);
if (results.evals) {
  const data = results.evals.data;
  $("when").textContent = `Measured on ${results.evals.when.slice(0, 10)} against ${data.studies} trials cut into `
    + `${data.passages} passages, registry data of ${data.registry_data_timestamp.slice(0, 10)}. `
    + `Filters read as expected in ${results.evals.filters.ok} of ${results.evals.filters.of} questions.`;
  showSearch(results.evals.search);
  showCloseness(results.evals.closeness, results.evals.min_similarity);
  showAnswers(results.evals.answers);
} else {
  $("when").textContent = "No measured results have been saved yet.";
}
$("tests-output").textContent = results.tests ?? "No test output has been saved yet.";
