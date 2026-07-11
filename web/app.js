const state = {
  notes: [],
  tasks: [],
  projects: [],
};

const elements = {
  notesTable: document.querySelector("#notes-table"),
  tasksTable: document.querySelector("#tasks-table"),
  projectsList: document.querySelector("#projects-list"),
  noteDialog: document.querySelector("#note-dialog"),
  toast: document.querySelector("#toast"),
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
        <span class="pill ${escapeHtml(note.notion_sync_status)}">
          ${escapeHtml(note.notion_sync_status.replaceAll("_", " "))}
        </span>
      </td>
      <td class="muted">${formatDate(note.updated_at)}</td>
    </tr>
  `).join("");
  document.querySelector("#notes-empty").hidden = notes.length > 0;
}

function projectOptions(selectedId) {
  const options = ['<option value="">No project</option>'];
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
        <strong>${escapeHtml(task.title)}</strong>
        <div class="muted">${formatDate(task.created_at)}</div>
      </td>
      <td>
        <select class="task-project" data-task-id="${task.id}">
          ${projectOptions(task.project_id)}
        </select>
      </td>
      <td>
        ${escapeHtml(task.source_filename)}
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

async function openNote(noteId) {
  const note = await api(`/api/notes/${noteId}`);
  document.querySelector("#dialog-source-id").textContent = note.source_id;
  document.querySelector("#dialog-title").textContent = note.source_filename;

  const lessons = note.lessons.length
    ? `<ul class="detail-list">${note.lessons.map((lesson) => `<li>${escapeHtml(lesson.text)}</li>`).join("")}</ul>`
    : '<p class="muted">No lessons extracted.</p>';
  const tasks = note.tasks.length
    ? `<ul class="detail-list">${note.tasks.map((task) => `
        <li>${escapeHtml(task.title)}${task.project_name ? ` (${escapeHtml(task.project_name)})` : ""}</li>
      `).join("")}</ul>`
    : '<p class="muted">No tasks extracted.</p>';

  document.querySelector("#dialog-content").innerHTML = `
    <section class="detail-section">
      <h3>Summary</h3>
      <p>${escapeHtml(note.summary || "No summary extracted.")}</p>
    </section>
    <section class="detail-section">
      <h3>Lessons learned</h3>
      ${lessons}
    </section>
    <section class="detail-section">
      <h3>Actions</h3>
      ${tasks}
    </section>
    <section class="detail-section">
      <h3>Transcript</h3>
      <p>${escapeHtml(note.cleaned_transcript)}</p>
    </section>
    <section class="detail-section">
      <h3>Notion</h3>
      <div class="notion-status-row">
        <span class="pill ${escapeHtml(note.notion_sync_status)}">${escapeHtml(note.notion_sync_status.replaceAll("_", " "))}</span>
        ${note.notion_synced_at ? `<span class="muted">${formatDate(note.notion_synced_at)}</span>` : ""}
      </div>
      ${note.notion_sync_error ? `<p class="muted">${escapeHtml(note.notion_sync_error)}</p>` : ""}
      ${note.notion_page_url ? `<p><a href="${escapeHtml(note.notion_page_url)}" target="_blank" rel="noreferrer">Open in Notion</a></p>` : ""}
    </section>
    <div class="detail-actions">
      <button class="button secondary note-status-button" data-note-id="${note.id}" data-status="archived" type="button">Archive</button>
      <button
        class="button secondary notion-sync-button"
        data-note-id="${note.id}"
        type="button"
        ${note.status === "approved" ? "" : "disabled"}
      >Sync to Notion</button>
      <button class="button primary note-status-button" data-note-id="${note.id}" data-status="approved" type="button">Approve</button>
    </div>
  `;
  elements.noteDialog.showModal();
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
}

document.querySelectorAll(".nav-item").forEach((button) => {
  button.addEventListener("click", () => showView(button.dataset.view));
});

document.querySelector("#refresh-button").addEventListener("click", () => {
  loadAll().then(() => showToast("Workspace refreshed.")).catch((error) => showToast(error.message));
});

document.querySelector("#note-search").addEventListener("input", renderNotes);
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
    : event.target.value
      ? { project_id: Number(event.target.value) }
      : { clear_project: true };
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

document.querySelector("#dialog-close").addEventListener("click", () => elements.noteDialog.close());
document.querySelector("#dialog-content").addEventListener("click", async (event) => {
  const syncButton = event.target.closest(".notion-sync-button");
  if (syncButton) {
    syncButton.disabled = true;
    syncButton.textContent = "Syncing...";
    try {
      const result = await api(`/api/notes/${syncButton.dataset.noteId}/sync-notion`, {
        method: "POST",
      });
      elements.noteDialog.close();
      await loadAll();
      const taskMessage = result.tasks.configured
        ? `${result.tasks.synced} tasks synced.`
        : `${result.tasks.skipped} tasks remain local.`;
      showToast(`Notion note ${result.note.operation}. ${taskMessage}`);
    } catch (error) {
      syncButton.disabled = false;
      syncButton.textContent = "Sync to Notion";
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

loadAll().catch((error) => showToast(error.message));
