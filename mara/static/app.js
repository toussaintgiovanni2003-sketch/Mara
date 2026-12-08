const labels = {
  safe: ["Safe", "safe"],
  need_help: ["Need Help", "help"],
  sos: ["SOS", "sos"],
};
const form = document.querySelector("#report-form");
const saveButton = form.querySelector("button");
const saveFeedback = document.querySelector("#save-feedback");
const historyFeedback = document.querySelector("#history-feedback");
const refresh = document.querySelector("#refresh");
const list = document.querySelector("#reports");
const dates = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const syncButton = document.querySelector("#sync");
const syncFeedback = document.querySelector("#sync-feedback");
const pendingList = document.querySelector("#pending-reports");
const outboxPrefix = "mara:outbox:";
const categories = {
  check_in: "Check-in",
  supplies: "Supplies",
  shelter: "Shelter",
  transport: "Transport",
  health: "Health",
};
let historyRequest = 0;
let syncing = false;
let syncRequested = false;

function renderReport(report) {
  const item = document.createElement("li");
  const heading = document.createElement("div");
  heading.className = "report-heading";
  const name = document.createElement("strong");
  name.textContent = report.name;
  const tag = document.createElement("span");
  const [label, color] = labels[report.status];
  tag.className = "tag " + color;
  tag.textContent = label;
  heading.append(name, tag);
  item.append(heading);
  if (report.message) {
    const message = document.createElement("p");
    message.className = "report-message";
    message.textContent = report.message;
    item.append(message);
  }
  const time = document.createElement("time");
  time.dateTime = report.created_at;
  time.textContent = dates.format(new Date(report.created_at));
  item.append(time);
  if (report.classification) {
    const category = document.createElement("p");
    category.className = "classification";
    category.textContent = "AI suggestion · " + categories[report.classification.category];
    item.append(category);
  }
  return item;
}

async function loadReports() {
  const request = ++historyRequest;
  refresh.disabled = true;
  historyFeedback.textContent = "Loading check-ins…";
  try {
    const response = await fetch("/api/reports", { cache: "no-store", signal: AbortSignal.timeout(8000) });
    if (!response.ok) throw new Error("History unavailable");
    const reports = await response.json();
    if (request !== historyRequest) return;
    list.replaceChildren(...reports.map(renderReport));
    historyFeedback.textContent = reports.length ? "" : "No check-ins yet.";
  } catch {
    if (request === historyRequest) {
      historyFeedback.textContent = "Unable to refresh check-ins. Try again.";
    }
  } finally {
    if (request === historyRequest) refresh.disabled = false;
  }
}

function pendingReports() {
  return Object.keys(localStorage)
    .filter((key) => key.startsWith(outboxPrefix))
    .map((key) => JSON.parse(localStorage.getItem(key)))
    .filter(Boolean)
    .sort((first, second) => first.queuedAt - second.queuedAt);
}

function renderOutbox() {
  try {
    const reports = pendingReports();
    syncButton.disabled = syncing || !reports.length;
    pendingList.replaceChildren(...reports.map(({ id, data }) => {
      const item = document.createElement("li");
      const name = document.createElement("span");
      name.textContent = data.name + " · " + labels[data.status][0];
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "secondary";
      remove.textContent = "Discard";
      remove.disabled = syncing;
      remove.setAttribute("aria-label", "Discard pending check-in for " + data.name);
      remove.addEventListener("click", () => {
        try {
          localStorage.removeItem(outboxPrefix + id);
          syncFeedback.textContent = "Pending check-in removed from this browser.";
          renderOutbox();
        } catch {
          syncFeedback.textContent = "Could not remove this pending check-in.";
        }
      });
      item.append(name, remove);
      return item;
    }));
    if (!reports.length && !syncFeedback.textContent) {
      syncFeedback.textContent = "No pending check-ins.";
    }
  } catch {
    syncButton.disabled = true;
    syncFeedback.textContent = "Pending check-ins could not be read from browser storage.";
  }
}

async function syncOutbox() {
  if (syncing) {
    syncRequested = true;
    return;
  }
  syncing = true;
  syncRequested = false;
  let saved = 0;
  try {
    const reports = pendingReports();
    if (!reports.length) return;
    if (!navigator.onLine) {
      syncFeedback.textContent = "Offline. Pending check-ins are saved in this browser.";
      return;
    }
    syncFeedback.textContent = "Syncing pending check-ins…";
    renderOutbox();
    const rejected = [];
    let unavailable = false;
    for (const { id, data } of reports) {
      if (!localStorage.getItem(outboxPrefix + id)) continue;
      try {
        const response = await fetch("/api/reports", {
          method: "POST",
          redirect: "error",
          headers: { "Content-Type": "application/json", "Idempotency-Key": id },
          body: JSON.stringify(data),
          signal: AbortSignal.timeout(8000),
        });
        if ([409, 422].includes(response.status)) {
          rejected.push(data.name);
          continue;
        }
        if (!response.ok || !response.headers.get("content-type")?.includes("application/json")) {
          throw new Error("Server confirmation unavailable");
        }
        const report = await response.json();
        if (!Number.isInteger(report.id) || report.id <= 0) throw new Error("Missing report ID");
        localStorage.removeItem(outboxPrefix + id);
        saved++;
      } catch {
        unavailable = true;
        break;
      }
    }
    const notes = [];
    if (saved) notes.push(saved === 1 ? "1 check-in saved on this server." : saved + " check-ins saved on this server.");
    if (unavailable) notes.push("Sync unavailable. Unconfirmed check-ins remain in this browser.");
    if (rejected.length) notes.push("Server rejected check-ins for " + rejected.join(", ") + ". Discard them and enter a corrected check-in.");
    syncFeedback.textContent = notes.join(" ");
  } catch {
    syncFeedback.textContent = "Pending check-ins could not be read from browser storage.";
  } finally {
    syncing = false;
    renderOutbox();
    if (saved) void loadReports();
    if (syncRequested) queueMicrotask(syncOutbox);
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(form));
  data.name = data.name.trim();
  if (!data.name) {
    saveFeedback.textContent = "Enter a display name.";
    form.elements.name.focus();
    return;
  }

  try {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
    const id = [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
    localStorage.setItem(outboxPrefix + id, JSON.stringify({ id, data, queuedAt: Date.now() }));
  } catch {
    saveFeedback.textContent = "Could not save in this browser. Enable browser storage and try again.";
    return;
  }
  form.reset();
  saveFeedback.textContent = "Check-in saved in this browser for sync.";
  renderOutbox();
  void syncOutbox();
});

refresh.addEventListener("click", loadReports);
syncButton.addEventListener("click", syncOutbox);
window.addEventListener("online", syncOutbox);
window.addEventListener("storage", (event) => {
  if (event.key === null || event.key.startsWith(outboxPrefix)) renderOutbox();
});
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/service-worker.js").catch(() => {
    document.querySelector("#offline-feedback").textContent = "Offline reopening could not be enabled in this browser.";
  });
}
renderOutbox();
void loadReports();
void syncOutbox();
