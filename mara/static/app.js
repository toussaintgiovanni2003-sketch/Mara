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
let historyRequest = 0;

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
  return item;
}

async function loadReports() {
  const request = ++historyRequest;
  refresh.disabled = true;
  historyFeedback.textContent = "Loading check-ins…";
  try {
    const response = await fetch("/api/reports", { cache: "no-store" });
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

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (saveButton.disabled) return;
  const data = Object.fromEntries(new FormData(form));
  data.name = data.name.trim();
  if (!data.name) {
    saveFeedback.textContent = "Enter a display name.";
    form.elements.name.focus();
    return;
  }

  const fields = [...form.elements];
  fields.forEach((field) => { field.disabled = true; });
  saveFeedback.textContent = "Saving check-in…";
  try {
    const response = await fetch("/api/reports", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    if (response.status === 422) {
      saveFeedback.textContent = "Check the name, status and message, then try again.";
      return;
    }
    if (!response.ok) throw new Error("Save unconfirmed");
    form.reset();
    saveFeedback.textContent = "Check-in saved on this server.";
    void loadReports();
  } catch {
    saveFeedback.textContent = "Save could not be confirmed. Refresh recent check-ins before retrying.";
  } finally {
    fields.forEach((field) => { field.disabled = false; });
  }
});

refresh.addEventListener("click", loadReports);
void loadReports();
