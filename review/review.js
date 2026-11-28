"use strict";

const pages = window.DICTIONARY_REVIEW?.pages ?? [];
const githubRepository = window.DICTIONARY_REVIEW?.github_repository;
const get = id => document.getElementById(id);
const picker = get("page-picker");
const entries = get("entries");
const scan = get("scan");
const scanScroll = get("scan-scroll");
const download = get("download");
const column = get("column");
const uncertain = get("uncertain");
const storageKey = "kalappurackal-review-notes-v1";
let notes = {};
let zoom = 100;
let current;

try {
  const saved = JSON.parse(localStorage.getItem(storageKey) ?? "{}");
  if (saved && typeof saved === "object" && !Array.isArray(saved)) notes = saved;
} catch {
  // Review notes can still be downloaded if browser storage is disabled.
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

function syriac(text) {
  const node = element("bdi", "", text);
  node.lang = "syr";
  node.dir = "rtl";
  return node;
}

function isGap(entry) {
  return entry.headwords.length === 0 || entry.text.includes("⟦…⟧");
}

function definition(text) {
  const node = element("p", "definition");
  node.lang = "ml";
  const mark = /([\u0700-\u074F][\u0300-\u036F\u0700-\u074F]*(?:[ \u00A0]+[\u0700-\u074F][\u0300-\u036F\u0700-\u074F]*)*|⟦…⟧)/u;
  for (const part of text.split(mark)) {
    if (!part) continue;
    if (part === "⟦…⟧") {
      const gap = element("span", "marked-gap", part);
      gap.setAttribute("aria-label", "Untranscribed passage");
      node.append(gap);
    } else {
      node.append(mark.test(part) ? syriac(part) : document.createTextNode(part));
    }
  }
  return node;
}

function noteEditor(entry) {
  const review = element("details", "review");
  const summary = element("summary", "", notes[entry.id]?.checked ? "Your review · checked" : "Your review");
  const input = element("textarea");
  input.setAttribute("aria-label", "Correction or comment for " + entry.id);
  input.placeholder = "Enter a correction or comment";
  input.value = notes[entry.id]?.note ?? "";
  const check = element("input");
  check.type = "checkbox";
  check.checked = notes[entry.id]?.checked === true;
  const label = element("label", "review-check");
  label.append(check, " Checked against the scan");
  const storageStatus = element("span", "editorial");
  storageStatus.setAttribute("aria-live", "polite");
  const issue = element("a", "issue-link", "Draft a GitHub issue ↗");
  issue.target = "_blank";
  issue.rel = "noopener noreferrer";
  function updateIssueLink() {
    const title = "Dictionary correction: " + entry.id;
    const body = [
      "Entry: `" + entry.id + "`",
      "Source: PDF page " + entry.source.pdf_page + ", " + entry.source.spread_side + " half, " + entry.source.column + " column",
      "",
      "Correction or comment:",
      input.value.trim(),
    ].join("\n");
    const query = new URLSearchParams({title, body});
    issue.href = "https://github.com/" + githubRepository + "/issues/new?" + query;
  }
  function save() {
    if (check.checked || input.value.trim()) {
      notes[entry.id] = {note: input.value, checked: check.checked};
    } else {
      delete notes[entry.id];
    }
    try {
      localStorage.setItem(storageKey, JSON.stringify(notes));
      storageStatus.textContent = "";
    } catch {
      storageStatus.textContent = " Download your notes before closing this tab.";
    }
    summary.textContent = check.checked ? "Your review · checked" : "Your review";
    download.disabled = !Object.keys(notes).length;
    if (githubRepository) updateIssueLink();
  }
  input.addEventListener("input", save);
  check.addEventListener("change", save);
  review.append(summary, input, label, storageStatus);
  if (githubRepository) {
    updateIssueLink();
    review.append(issue);
  }
  return review;
}

function entryCard(entry) {
  const card = element("article", "entry");
  const meta = element("div", "entry-meta");
  const row = entry.source.column_row;
  meta.append(element("span", "", entry.continued ? "Continued · " + entry.id : "Entry " + row + " · " + entry.id));
  const state = isGap(entry) ? "Gap in transcription" : entry.notes.length ? "Check reading" : entry.status === "reviewed" ? "Reviewed" : "Draft";
  meta.append(element("span", "badge " + (isGap(entry) ? "gap" : entry.status), state));
  card.append(meta);
  if (entry.headwords.length) {
    const forms = element("div", "forms");
    forms.dir = "rtl";
    forms.style.justifyContent = "start";
    forms.append(...entry.headwords.map(syriac));
    card.append(forms);
  } else {
    card.append(element("p", "missing", "Syriac headword pending"));
  }
  card.append(definition(entry.text));
  if (entry.source.ends_at && !entry.continued) {
    const end = entry.source.ends_at;
    const target = pages.find(p => p.pdf_page === end.pdf_page && p.spread_side === end.spread_side);
    const label = target?.id === current.id ? end.column + " column" : target ? "printed page " + target.number : "PDF page " + end.pdf_page;
    card.append(element("p", "continuation", "Continues in " + label));
  }
  if (entry.notes.length) {
    const editorial = element("ul", "editorial");
    editorial.append(...entry.notes.map(note => element("li", "", note)));
    card.append(editorial);
  }
  card.append(noteEditor(entry));
  return card;
}

function showEntries() {
  if (!current) return;
  const shown = current.entries.filter(e =>
    (!column.value || (e.continued ? e.source.ends_at.column : e.source.column) === column.value) &&
    (!uncertain.checked || isGap(e) || e.notes.length)
  );
  get("count").textContent = shown.length === 1 ? "1 entry" : shown.length + " entries";
  entries.replaceChildren();
  entries.scrollTop = 0;
  if (!shown.length) {
    entries.append(element("p", "empty", current.entries.length ? "No entries match this filter." : "Transcription is pending for this page."));
    return;
  }
  let previous = "";
  for (const entry of shown) {
    const label = entry.continued ? entry.source.ends_at.column : entry.source.column;
    if (previous !== label) {
      entries.append(element("h4", "column-heading", label === "left" ? "Left column" : "Right column"));
      previous = label;
    }
    entries.append(entryCard(entry));
  }
}

function setZoom(value) {
  zoom = Math.min(300, Math.max(75, value));
  scan.style.width = zoom + "%";
  get("zoom-reset").textContent = zoom === 100 ? "Fit" : zoom + "%";
  get("zoom-in").disabled = zoom === 300;
  get("zoom-out").disabled = zoom === 75;
}

function openPage(pageId = location.hash.slice(1)) {
  current = pages.find(page => page.id === pageId) ?? pages[0];
  if (!current) {
    entries.append(element("p", "empty", "No transcription data is loaded."));
    return;
  }
  get("location").textContent = "Printed page " + current.number + " · PDF page " + current.pdf_page + " · " + current.spread_side + " half";
  for (const button of picker.children) {
    if (button.dataset.page === current.id) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  scan.src = "scans/" + current.id + ".webp";
  scan.alt = "Original scan of printed dictionary page " + current.number;
  get("full-scan").href = scan.src;
  scanScroll.scrollTo(0, 0);
  setZoom(100);
  showEntries();
}

for (const page of pages) {
  const button = element("button", "", String(page.number));
  button.type = "button";
  button.dataset.page = page.id;
  button.setAttribute("aria-label", "Printed page " + page.number);
  button.addEventListener("click", () => {
    openPage(page.id);
    try {
      history.replaceState(null, "", "#" + page.id);
    } catch {
      // Some embedded previews restrict history updates.
    }
  });
  picker.append(button);
}
get("zoom-out").addEventListener("click", () => setZoom(zoom - 25));
get("zoom-in").addEventListener("click", () => setZoom(zoom + 25));
get("zoom-reset").addEventListener("click", () => setZoom(100));
column.addEventListener("change", showEntries);
uncertain.addEventListener("change", showEntries);
download.disabled = !Object.keys(notes).length;
download.addEventListener("click", () => {
  const file = new Blob([JSON.stringify({version: 1, notes}, null, 2) + "\n"], {type: "application/json"});
  const url = URL.createObjectURL(file);
  const link = element("a");
  link.href = url;
  link.download = "kalappurackal-review-notes.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
get("split-view").addEventListener("click", event => {
  const enabled = document.querySelector(".workspace").classList.toggle("split");
  event.currentTarget.setAttribute("aria-pressed", String(enabled));
  event.currentTarget.textContent = enabled ? "Stacked view" : "Split view";
});
window.addEventListener("hashchange", () => openPage());
openPage();
