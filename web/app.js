const state = {
  notes: [],
  tasks: [],
  projects: [],
  intake: [],
  currentIntake: null,
  currentNote: null,
};

const elements = {
  notesTable: document.querySelector("#notes-table"),
  tasksTable: document.querySelector("#tasks-table"),
  projectsList: document.querySelector("#projects-list"),
  noteDialog: document.querySelector("#note-dialog"),
  toast: document.querySelector("#toast"),
  intakeList: document.querySelector("#intake-list"),
  intakeDialog: document.querySelector("#intake-dialog"),
};

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || `Request failed: ${response.status}`);
  }
  return response.status === 204 ? null : response.json();
}

async function apiForm(path, formData) {
  const headers = formData.get("photo_mode") === "describe" ? { "X-Describe-Images": "true" } : {};
  const response = await fetch(path, { method: "POST", headers, body: formData });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || `Request failed: ${response.status}`);
  }
  return response.json();
}

function escapeHtml(value) {
  const node = document.createElement("div");
  node.textContent = value ?? "";
  return node.innerHTML;
}

function formatDate(value) {
  if (!value) return "";
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}

function showToast(message) {
  elements.toast.textContent = message;
  elements.toast.classList.add("visible");
  window.setTimeout(() => elements.toast.classList.remove("visible"), 2600);
}

function showView(name) {
  document.querySelectorAll(".view").forEach((view) => {
    view.classList.toggle("active", view.id === `${name}-view`);
  });
  document.querySelectorAll(".nav-item").forEach((button) => {
    button.classList.toggle("active", button.dataset.view === name);
  });
}

function renderStats(stats) {
  document.querySelector("#stat-notes").textContent = stats.notes;
  document.querySelector("#stat-review").textContent = stats.review;
  document.querySelector("#stat-tasks").textContent = stats.open_tasks;
  document.querySelector("#stat-projects").textContent = stats.projects;
}

function renderNotes() {
  const query = document.querySelector("#note-search").value.trim().toLowerCase();
  const notes = state.notes.filter((note) => {
    return !query || `${note.source_filename} ${note.summary} ${note.source_id}`
      .toLowerCase()
      .includes(query);
  });

  elements.notesTable.innerHTML = notes.map((note) => `
    <tr>
      <td>
        <button class="note-link" type="button" data-note-id="${note.id}">
          <span class="note-summary">${escapeHtml(note.summary || "Open note")}</span>
        </button>
      </td>
      <td>
        ${escapeHtml(note.source_filename)}
        <div class="muted">${escapeHtml(note.source_id)}</div>
      </td>
      <td>${escapeHtml(note.note_type)}</td>
      <td><span class="pill ${escapeHtml(note.status)}">${escapeHtml(note.status)}</span></td>
      <td>${note.lesson_count}</td>
      <td>${note.task_count}</td>
      <td>
        <span class="pill ${escapeHtml(note.obsidian_export_status)}">
          ${escapeHtml(note.obsidian_export_status.replaceAll("_", " "))}
        </span>
      </td>
      <td class="muted">${formatDate(note.updated_at)}</td>
    </tr>
  `).join("");
  document.querySelector("#notes-empty").hidden = notes.length > 0;
}

function projectOptions(selectedId) {
  const options = [];
  state.projects.forEach((project) => {
    const selected = Number(selectedId) === Number(project.id) ? "selected" : "";
    options.push(`<option value="${project.id}" ${selected}>${escapeHtml(project.name)}</option>`);
  });
  return options.join("");
}

function renderTasks() {
  elements.tasksTable.innerHTML = state.tasks.map((task) => `
    <tr>
      <td>
        <div class="task-title-display">
          <strong>${escapeHtml(task.title)}</strong><span class="pill">${escapeHtml(({action:"Action",waiting_on:"Waiting on",suggested:"Suggested follow-up"})[task.category] || "Action")}</span>
          <div class="muted">${formatDate(task.created_at)}</div>
        </div>
        <form class="task-edit-form" data-task-id="${task.id}" hidden>
          <label class="sr-only" for="task-title-${task.id}">Task title</label>
          <input id="task-title-${task.id}" class="task-title-input" type="text" value="${escapeHtml(task.title)}" required>
          <div class="task-edit-actions">
            <button class="button primary compact" type="submit">Save</button>
            <button class="button secondary compact task-edit-cancel" type="button">Cancel</button>
          </div>
        </form>
      </td>
      <td>
        <span class="task-summary">${escapeHtml(task.note_summary || "No summary available.")}</span>
      </td>
      <td>
        <select class="task-project" data-task-id="${task.id}">
          ${projectOptions(task.project_id)}
        </select>
      </td>
      <td>
        <button class="note-link task-note-link" type="button" data-note-id="${task.note_id}">
          ${escapeHtml(task.source_filename || "Open note")}
        </button>
        <div class="muted">${escapeHtml(task.source_id)}</div>
      </td>
      <td>${Math.round(Number(task.confidence) * 100)}%</td>
      <td>
        <select class="task-status" data-task-id="${task.id}">
          ${["inbox", "next", "done", "dismissed"].map((status) => `
            <option value="${status}" ${task.status === status ? "selected" : ""}>${status}</option>
          `).join("")}
        </select>
      </td>
      <td>
        <button class="button secondary compact task-edit-button" type="button">Edit</button>
      </td>
    </tr>
  `).join("");
  document.querySelector("#tasks-empty").hidden = state.tasks.length > 0;
}

function renderProjects() {
  elements.projectsList.innerHTML = state.projects.map((project) => `
    <div class="project-row">
      <div>
        <strong>${escapeHtml(project.name)}</strong>
        <span class="muted">${project.task_count} tasks</span>
      </div>
      <span class="pill ${project.active ? "approved" : ""}">
        ${project.active ? "Active" : "Inactive"}
      </span>
    </div>
  `).join("");
  document.querySelector("#projects-empty").hidden = state.projects.length > 0;
}

function renderIntake() {
  elements.intakeList.innerHTML = state.intake.map((item) => `
    <button class="intake-card" type="button" data-package-id="${item.id}">
      <span class="intake-card-main">
        <strong>${escapeHtml(item.title)}</strong>
        <span class="muted">${escapeHtml(item.category || "Uncategorized")} · ${item.source_count} source${item.source_count === 1 ? "" : "s"}</span>
        <span class="tag-row">${item.tags.map((tag) => `<span class="tag">${escapeHtml(tag)}</span>`).join("")}</span>
      </span>
      <span class="intake-card-meta">
        <span class="pill ${escapeHtml(item.status)}">${escapeHtml(item.status.replaceAll("_", " "))}</span>
        <span class="muted">${formatDate(item.updated_at)}</span>
      </span>
    </button>
  `).join("");
  document.querySelector("#intake-empty").hidden = state.intake.length > 0;
}

async function loadIntake(query = "") {
  state.intake = await api(`/api/intake${query ? `?query=${encodeURIComponent(query)}` : ""}`);
  renderIntake();
}

function sourceActions(source) {
  const download = source.stored_path
    ? `<a class="button secondary compact" href="/api/intake/sources/${source.id}/download">Download original</a>`
    : source.source_url
      ? `<a class="button secondary compact" href="${escapeHtml(source.source_url)}" target="_blank" rel="noreferrer">Open link</a>`
      : "";
  const note = source.note_id
    ? `<button class="button secondary compact source-note-button" type="button" data-note-id="${source.note_id}">Open note</button>`
    : "";
  return `${download}${note}`;
}

async function openIntake(packageId) {
  const item = await api(`/api/intake/packages/${packageId}`);
  state.currentIntake = item;
  document.querySelector("#intake-dialog-title").textContent = item.title;
  document.querySelector("#intake-dialog-content").innerHTML = `
    <form id="intake-editor-form" data-package-id="${item.id}">
      <div class="intake-fields">
        <label>Package title<input name="title" value="${escapeHtml(item.title)}" required></label>
        <label>Category<input name="category" value="${escapeHtml(item.category)}"></label>
        <label class="wide-field">Tags<input name="tags" value="${escapeHtml(item.tags.join(", "))}"></label>
        <label class="wide-field">Description<textarea name="description" rows="3">${escapeHtml(item.description)}</textarea></label>
      </div>
      <div class="detail-actions detail-actions-top">
        <button class="button primary" type="submit">Save organization</button>
      </div>
    </form>
    <section class="detail-section">
      <h3>Sources</h3>
      <div class="source-list">
        ${item.sources.map((source) => `
          <div class="source-row" data-source-id="${source.id}">
            <div class="source-name-block">
              <input class="source-display-name" value="${escapeHtml(source.display_name)}" aria-label="Display name">
              <span class="muted">Original: ${escapeHtml(source.original_name)} · ${escapeHtml(source.source_kind)}</span>
              ${source.error ? `<span class="source-error">${escapeHtml(source.error)}</span>` : ""}
            </div>
            <span class="pill ${escapeHtml(source.status)}">${escapeHtml(source.status.replaceAll("_", " "))}</span>
            <div class="source-actions">
              <button class="button secondary compact source-rename-button" type="button">Save name</button>
              ${sourceActions(source)}
            </div>
          </div>
        `).join("")}
      </div>
    </section>
  `;
  if (!elements.intakeDialog.open) elements.intakeDialog.showModal();
}

async function openNote(noteId) {
  const note = await api(`/api/notes/${noteId}`);
  state.currentNote = note;
  document.querySelector("#dialog-source-id").textContent = note.source_id;
  document.querySelector("#dialog-title").textContent = note.source_filename;

  const lessons = note.lessons.length
    ? `<ul class="detail-list">${note.lessons.map((lesson) => `<li>${escapeHtml(lesson.text)}</li>`).join("")}</ul>`
    : '<p class="muted">No lessons extracted.</p>';
  const activeTasks = note.tasks.filter((task) => task.status !== "dismissed");
  const tasks = [["action", "Actions"], ["waiting_on", "Waiting on"], ["suggested", "Suggested follow-ups"]].map(([category, heading]) => {
    const items = activeTasks.filter(task => (task.category || "action") === category);
    return `<h4>${heading}</h4>${category === "suggested" ? '<p class="muted">Optional ideas, not agreed commitments.</p>' : ''}` +
      (items.length ? `<ul class="detail-list">${items.map(task => `<li>${escapeHtml(task.title)}${task.owner ? ` — ${escapeHtml(task.owner)}` : ''}${task.evidence ? `<p class="muted">Evidence: ${escapeHtml(task.evidence)}</p>` : ''}</li>`).join("")}</ul>` : '<p class="muted">None extracted.</p>');
  }).join("");

  document.querySelector("#dialog-content").innerHTML = `
    <div class="detail-actions detail-actions-top">
      <button class="button secondary note-edit-button" data-note-id="${note.id}" type="button">Edit note</button>
      <button class="button secondary note-status-button" data-note-id="${note.id}" data-status="archived" type="button">Archive</button>
      <button
        class="button secondary obsidian-export-button"
        data-note-id="${note.id}"
        type="button"
        ${note.obsidian_export_status === "exported" ? "disabled" : ""}
      >Export to Obsidian</button>
      <button class="button primary note-status-button" data-note-id="${note.id}" data-status="approved" type="button">Approve</button>
    </div>
    <section class="detail-section">
      <h3>Summary</h3>
      <p>${escapeHtml(note.summary || "No summary extracted.")}</p>
    </section>
    <section class="detail-section">
      <h3>Lessons learned</h3>
      ${lessons}
    </section>
    <section class="detail-section">
      <h3>Follow-ups</h3>
      ${tasks}
    </section>
    <section class="detail-section">
      <h3>Transcript</h3>
      <p>${escapeHtml(note.cleaned_transcript)}</p>
    </section>
    <section class="detail-section">
      <h3>Obsidian</h3>
      <div class="obsidian-status-row">
        <span class="pill ${escapeHtml(note.obsidian_export_status)}">${escapeHtml(note.obsidian_export_status.replaceAll("_", " "))}</span>
        ${note.obsidian_exported_at ? `<span class="muted">${formatDate(note.obsidian_exported_at)}</span>` : ""}
      </div>
      ${note.obsidian_export_error ? `<p class="muted">${escapeHtml(note.obsidian_export_error)}</p>` : ""}
      ${note.obsidian_path ? `<p class="muted">${escapeHtml(note.obsidian_path)}</p>` : ""}<p class="muted">Exported once. Edits and review changes made afterward stay in their respective app.</p>
    </section>
  `;
  if (!elements.noteDialog.open) {
    elements.noteDialog.showModal();
  }
}

function lessonEditorRow(lesson = {}) {
  return `
    <div class="editor-row lesson-editor-row" data-lesson-id="${lesson.id ?? ""}">
      <textarea class="lesson-editor-input" rows="2" required>${escapeHtml(lesson.text || "")}</textarea>
      <button class="button secondary compact editor-remove-button" type="button">Remove</button>
    </div>
  `;
}

function actionEditorRow(task = {}) {
  const status = task.status || "inbox";
  return `
    <div class="editor-row action-editor-row" data-task-id="${task.id ?? ""}">
      <input class="action-editor-title" type="text" value="${escapeHtml(task.title || "")}" placeholder="Action description" required>
      <select class="action-editor-project" aria-label="Project">
        ${projectOptions(task.project_id)}
      </select>
      <select class="action-editor-status" aria-label="Status">
        ${["inbox", "next", "done"].map((value) => `
          <option value="${value}" ${status === value ? "selected" : ""}>${value}</option>
        `).join("")}
      </select>
      <button class="button secondary compact editor-remove-button" type="button">Remove</button>
    </div>
  `;
}

function renderNoteEditor(note) {
  const activeTasks = note.tasks.filter((task) => task.status !== "dismissed");
  document.querySelector("#dialog-content").innerHTML = `
    <form id="note-editor-form" data-note-id="${note.id}">
      <div class="detail-actions detail-actions-top">
        <button class="button secondary note-edit-cancel" type="button">Cancel</button>
        <button class="button primary" type="submit">Save changes</button>
      </div>

      <section class="detail-section editor-section">
        <label for="note-summary-editor">Summary</label>
        <textarea id="note-summary-editor" rows="5">${escapeHtml(note.summary || "")}</textarea>
      </section>

      <section class="detail-section editor-section">
        <div class="editor-section-heading">
          <label>Lessons learned</label>
          <button class="button secondary compact lesson-add-button" type="button">Add lesson</button>
        </div>
        <div id="lesson-editor-list">
          ${note.lessons.map(lessonEditorRow).join("")}
        </div>
      </section>

      <section class="detail-section editor-section">
        <div class="editor-section-heading">
          <label>Actions</label>
          <button class="button secondary compact action-add-button" type="button">Add action</button>
        </div>
        <div id="action-editor-list">
          ${activeTasks.map(actionEditorRow).join("")}
        </div>
      </section>

      <section class="detail-section editor-section">
        <label for="note-transcript-editor">Transcript</label>
        <textarea id="note-transcript-editor" rows="14">${escapeHtml(note.cleaned_transcript || "")}</textarea>
      </section>
    </form>
  `;
  document.querySelector("#note-summary-editor").focus();
}

async function loadAll() {
  const status = document.querySelector("#task-filter").value;
  const [stats, notes, tasks, projects] = await Promise.all([
    api("/api/stats"),
    api("/api/notes"),
    api(`/api/tasks${status ? `?status=${encodeURIComponent(status)}` : ""}`),
    api("/api/projects"),
  ]);
  state.notes = notes;
  state.tasks = tasks;
  state.projects = projects;
  renderStats(stats);
  renderNotes();
  renderTasks();
  renderProjects();
  await loadIntake(document.querySelector("#intake-search")?.value.trim() || "");
}

document.querySelectorAll(".nav-item").forEach((button) => {
  button.addEventListener("click", () => showView(button.dataset.view));
});

document.querySelector("#refresh-button").addEventListener("click", () => {
  loadAll().then(() => showToast("Workspace refreshed.")).catch((error) => showToast(error.message));
});

document.querySelector("#note-search").addEventListener("input", renderNotes);
let intakeSearchTimer;
document.querySelector("#intake-search").addEventListener("input", (event) => {
  window.clearTimeout(intakeSearchTimer);
  intakeSearchTimer = window.setTimeout(() => {
    loadIntake(event.target.value.trim()).catch((error) => showToast(error.message));
  }, 250);
});
document.querySelector("#task-filter").addEventListener("change", () => {
  loadAll().catch((error) => showToast(error.message));
});

elements.notesTable.addEventListener("click", (event) => {
  const button = event.target.closest("[data-note-id]");
  if (button) openNote(button.dataset.noteId).catch((error) => showToast(error.message));
});

elements.tasksTable.addEventListener("change", async (event) => {
  const taskId = event.target.dataset.taskId;
  if (!taskId) return;
  const payload = event.target.classList.contains("task-status")
    ? { status: event.target.value }
    : { project_id: Number(event.target.value) };
  try {
    await api(`/api/tasks/${taskId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
    await loadAll();
    showToast("Task updated.");
  } catch (error) {
    showToast(error.message);
  }
});

elements.tasksTable.addEventListener("click", (event) => {
  const noteButton = event.target.closest("[data-note-id]");
  if (noteButton) {
    openNote(noteButton.dataset.noteId).catch((error) => showToast(error.message));
    return;
  }

  const row = event.target.closest("tr");
  if (!row) return;
  if (event.target.closest(".task-edit-button")) {
    row.querySelector(".task-title-display").hidden = true;
    row.querySelector(".task-edit-form").hidden = false;
    const input = row.querySelector(".task-title-input");
    input.focus();
    input.select();
  } else if (event.target.closest(".task-edit-cancel")) {
    row.querySelector(".task-title-display").hidden = false;
    row.querySelector(".task-edit-form").hidden = true;
  }
});

elements.tasksTable.addEventListener("submit", async (event) => {
  const form = event.target.closest(".task-edit-form");
  if (!form) return;
  event.preventDefault();
  const title = form.querySelector(".task-title-input").value.trim();
  try {
    await api(`/api/tasks/${form.dataset.taskId}`, {
      method: "PATCH",
      body: JSON.stringify({ title }),
    });
    await loadAll();
    showToast("Task title updated.");
  } catch (error) {
    showToast(error.message);
  }
});

document.querySelector("#project-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = document.querySelector("#project-name");
  try {
    await api("/api/projects", {
      method: "POST",
      body: JSON.stringify({ name: input.value }),
    });
    input.value = "";
    await loadAll();
    showToast("Project added.");
  } catch (error) {
    showToast(error.message);
  }
});

document.querySelector("#intake-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  button.textContent = "Processing...";
  try {
    const result = await apiForm("/api/intake", new FormData(form));
    form.reset();
    await loadAll();
    await openIntake(result.id);
    showToast("Intake processed and indexed.");
  } catch (error) {
    showToast(error.message);
  } finally {
    button.disabled = false;
    button.textContent = "Process intake";
  }
});

elements.intakeList.addEventListener("click", (event) => {
  const button = event.target.closest("[data-package-id]");
  if (button) openIntake(button.dataset.packageId).catch((error) => showToast(error.message));
});

document.querySelector("#intake-dialog-close").addEventListener("click", () => elements.intakeDialog.close());
document.querySelector("#intake-dialog-content").addEventListener("click", async (event) => {
  const noteButton = event.target.closest(".source-note-button");
  if (noteButton) {
    elements.intakeDialog.close();
    await openNote(noteButton.dataset.noteId);
    return;
  }
  const renameButton = event.target.closest(".source-rename-button");
  if (!renameButton) return;
  const row = renameButton.closest(".source-row");
  try {
    await api(`/api/intake/sources/${row.dataset.sourceId}`, {
      method: "PATCH",
      body: JSON.stringify({ display_name: row.querySelector(".source-display-name").value }),
    });
    await loadAll();
    await openIntake(state.currentIntake.id);
    showToast("Source name updated.");
  } catch (error) {
    showToast(error.message);
  }
});

document.querySelector("#intake-dialog-content").addEventListener("submit", async (event) => {
  const form = event.target.closest("#intake-editor-form");
  if (!form) return;
  event.preventDefault();
  const values = new FormData(form);
  try {
    await api(`/api/intake/packages/${form.dataset.packageId}`, {
      method: "PATCH",
      body: JSON.stringify(Object.fromEntries(values.entries())),
    });
    await loadAll();
    await openIntake(form.dataset.packageId);
    showToast("Intake organization updated.");
  } catch (error) {
    showToast(error.message);
  }
});

document.querySelector("#dialog-close").addEventListener("click", () => elements.noteDialog.close());
document.querySelector("#dialog-content").addEventListener("click", async (event) => {
  const editButton = event.target.closest(".note-edit-button");
  if (editButton) {
    renderNoteEditor(state.currentNote);
    return;
  }

  if (event.target.closest(".note-edit-cancel")) {
    openNote(state.currentNote.id).catch((error) => showToast(error.message));
    return;
  }

  if (event.target.closest(".lesson-add-button")) {
    document.querySelector("#lesson-editor-list").insertAdjacentHTML("beforeend", lessonEditorRow());
    document.querySelector("#lesson-editor-list .editor-row:last-child textarea").focus();
    return;
  }

  if (event.target.closest(".action-add-button")) {
    document.querySelector("#action-editor-list").insertAdjacentHTML("beforeend", actionEditorRow());
    document.querySelector("#action-editor-list .editor-row:last-child input").focus();
    return;
  }

  const removeButton = event.target.closest(".editor-remove-button");
  if (removeButton) {
    removeButton.closest(".editor-row").remove();
    return;
  }

  const syncButton = event.target.closest(".obsidian-export-button");
  if (syncButton) {
    syncButton.disabled = true;
    syncButton.textContent = "Exporting...";
    try {
      const result = await api(`/api/notes/${syncButton.dataset.noteId}/export-obsidian`, {
        method: "POST",
      });
      elements.noteDialog.close();
      await loadAll();
      showToast(result.already_exported ? "Already exported; existing note preserved." : "Note exported to Obsidian.");
    } catch (error) {
      syncButton.disabled = false;
      syncButton.textContent = "Export to Obsidian";
      showToast(error.message);
    }
    return;
  }

  const button = event.target.closest(".note-status-button");
  if (!button) return;
  try {
    await api(`/api/notes/${button.dataset.noteId}`, {
      method: "PATCH",
      body: JSON.stringify({ status: button.dataset.status }),
    });
    elements.noteDialog.close();
    await loadAll();
    showToast(`Note ${button.dataset.status}.`);
  } catch (error) {
    showToast(error.message);
  }
});

document.querySelector("#dialog-content").addEventListener("submit", async (event) => {
  const form = event.target.closest("#note-editor-form");
  if (!form) return;
  event.preventDefault();

  const lessons = Array.from(form.querySelectorAll(".lesson-editor-row")).map((row) => ({
    id: row.dataset.lessonId ? Number(row.dataset.lessonId) : null,
    text: row.querySelector(".lesson-editor-input").value,
  }));
  const tasks = Array.from(form.querySelectorAll(".action-editor-row")).map((row) => {
    const projectValue = row.querySelector(".action-editor-project").value;
    return {
      id: row.dataset.taskId ? Number(row.dataset.taskId) : null,
      title: row.querySelector(".action-editor-title").value,
      status: row.querySelector(".action-editor-status").value,
      project_id: projectValue ? Number(projectValue) : null,
    };
  });
  const saveButton = form.querySelector('button[type="submit"]');
  saveButton.disabled = true;
  saveButton.textContent = "Saving...";
  try {
    await api(`/api/notes/${form.dataset.noteId}/content`, {
      method: "PATCH",
      body: JSON.stringify({
        summary: form.querySelector("#note-summary-editor").value,
        cleaned_transcript: form.querySelector("#note-transcript-editor").value,
        lessons,
        tasks,
      }),
    });
    await loadAll();
    await openNote(form.dataset.noteId);
    showToast("Note changes saved.");
  } catch (error) {
    saveButton.disabled = false;
    saveButton.textContent = "Save changes";
    showToast(error.message);
  }
});

loadAll().catch((error) => showToast(error.message));
