"use strict";

const editActions = {
  draft: "Draft saved",
  submitted: "Submitted",
  approved: "Approved",
  rejected: "Returned for changes",
  published: "Recorded as published",
};

async function editRequest(entry = "", payload) {
  return editorFetch(entry ? "?entry=" + encodeURIComponent(entry) : "", payload);
}

async function editorFetch(query, payload) {
  const url = "editor.php" + query;
  const response = await fetch(url, payload ? {
    method: "POST",
    headers: {"Content-Type": "application/json", "X-Malpan-Edit": "1"},
    body: JSON.stringify(payload),
  } : undefined);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "The editor could not complete the request.");
  return result;
}

function revisionHistory(history, fields) {
  const historyPanel = element("details", "edit-history");
  historyPanel.append(element("summary", "", "Edit history (" + history.length + ")"));
  if (history.length === 0) {
    historyPanel.append(element("p", "", "No saved edits."));
    return historyPanel;
  }
  const list = element("ol");
  for (const [index, revision] of history.entries()) {
    const previous = history[index + 1];
    const beforeValues = previous?.version === revision.version ? previous.after : revision.before;
    const item = element("li");
    const time = element("time", "", new Date(revision.created).toLocaleString());
    time.dateTime = revision.created;
    const header = element("p");
    header.append(editActions[revision.action] + " · " + revision.actor + " · ", time);
    item.append(header);
    if (revision.note) item.append(element("p", "edit-note", revision.note));
    const diff = element("dl", "edit-diff");
    for (const [key, value] of Object.entries(revision.after)) {
      if (value === beforeValues[key]) continue;
      const field = fields.get(key);
      const before = element("del", "", beforeValues[key] || "∅");
      const after = element("ins", "", value || "∅");
      before.lang = after.lang = field?.lang ?? "ml";
      before.dir = after.dir = field?.lang === "syr" ? "rtl" : "auto";
      const change = element("dd");
      change.append(before, after);
      diff.append(element("dt", "", field?.label ?? key), change);
    }
    if (diff.children.length) item.append(diff);
    if (revision.commit) {
      const link = element("a", "", "GitHub revision " + revision.commit.slice(0, 7));
      link.href = "https://github.com/Hendo-Academy/dict/commit/" + revision.commit;
      item.append(link);
    }
    list.append(item);
  }
  historyPanel.append(list);
  return historyPanel;
}

function browserEditor(entry) {
  const panel = element("details", "review entry-editor");
  panel.append(element("summary", "", "Edit entry"));
  const status = element("p", "editorial");
  status.setAttribute("role", "status");
  const content = element("div", "editor-content");
  panel.append(status, content);

  function render(model) {
    const last = model.history[0];
    const current = last?.version === model.entry.version;
    const waiting = current && last.action === "submitted";
    const approved = current && last.action === "approved" &&
      Object.entries(last.after).some(([key, value]) => value !== last.before[key]);
    const locked = waiting || approved || model.publicationReady;
    const draft = current && last.action === "draft";
    const fieldMap = new Map(model.entry.fields.map(field => [field.key, field]));
    const form = element("form", "entry-fields");
    form.addEventListener("submit", event => event.preventDefault());
    const inputs = new Map();
    if (last && !current && last.action !== "published" && !model.publicationReady) {
      form.append(element("p", "editorial", "The transcription has changed since the prior edit. New corrections start from the deployed text."));
    }
    for (const field of model.entry.fields) {
      const label = element("label", "", field.label);
      const input = element("textarea");
      input.rows = 1;
      input.maxLength = 2500;
      input.lang = field.lang;
      input.dir = field.lang === "syr" ? "rtl" : "auto";
      input.value = current && (draft || locked) ? (last.after[field.key] ?? field.value) : field.value;
      input.readOnly = locked;
      inputs.set(field.key, input);
      label.append(input);
      form.append(label);
    }
    const noteLabel = element("label", "", waiting ? "Approval note (optional)" : "Edit note (optional)");
    const note = element("textarea");
    note.rows = 2;
    note.maxLength = 1000;
    if (draft) note.value = last.note;
    noteLabel.append(note);
    const controls = element("div", "edit-controls");

    function action(label, name) {
      const button = element("button", "", label);
      button.type = "button";
      button.addEventListener("click", async () => {
        const values = {};
        for (const [key, input] of inputs) {
          const value = input.value.normalize("NFC");
          if (value !== fieldMap.get(key).value) values[key] = value;
        }
        const buttons = [...controls.querySelectorAll("button")];
        buttons.forEach(item => { item.disabled = true; });
        status.textContent = "Saving…";
        try {
          const result = await editRequest(entry.id, {
            action: name,
            version: model.entry.version,
            latest: last?.id ?? "0",
            values,
            note: note.value.normalize("NFC"),
          });
          render(result);
          status.textContent = editActions[name] + ".";
        } catch (error) {
          status.textContent = error.message;
        } finally {
          buttons.forEach(item => { item.disabled = false; });
        }
      });
      controls.append(button);
    }

    if (!locked) {
      action("Save draft", "draft");
      action("Submit for approval", "submitted");
    } else if (waiting && model.approver) {
      action("Approve", "approved");
      action("Return for changes", "rejected");
    } else if (model.publicationReady && model.approver) {
      action("Record GitHub publication", "published");
    }
    if (controls.children.length) form.append(noteLabel, controls);
    const state = model.publicationReady ? "Correction found in the deployed transcription." :
      waiting ? "Awaiting approval." : approved ? "Approved and ready to export." : "";
    if (state) form.prepend(element("p", "editorial", state));
    content.replaceChildren(form, revisionHistory(model.history, fieldMap));
  }

  panel.addEventListener("toggle", async () => {
    if (!panel.open || content.children.length) return;
    status.textContent = "Loading edits…";
    try {
      render(await editRequest(entry.id));
      status.textContent = "";
    } catch (error) {
      status.textContent = error.message;
    }
  });
  return panel;
}

async function openApprovalQueue() {
  const dialog = get("approval-queue");
  const content = get("approval-list");
  content.textContent = "Loading submissions…";
  dialog.showModal();
  try {
    const {queue} = await editorFetch("?queue=1");
    const list = element("ul");
    for (const item of queue) {
      const button = element("button", "", item.entry + " · " + item.actor);
      button.type = "button";
      button.addEventListener("click", () => {
        dialog.close();
        letter.value = "";
        column.value = "";
        uncertain.checked = false;
        selectPage(item.page);
        const card = [...entries.querySelectorAll("[data-entry]")].find(node => node.dataset.entry === item.entry);
        const editor = card?.querySelector(".entry-editor");
        if (editor) {
          editor.open = true;
          editor.querySelector("summary").focus();
          card.scrollIntoView({block: "nearest"});
        }
      });
      const row = element("li");
      row.append(button);
      if (item.stale) row.append(" · Source changed");
      list.append(row);
    }
    content.replaceChildren(queue.length ? list : element("p", "", "No submissions pending."));
  } catch (error) {
    content.textContent = error.message;
  }
}
