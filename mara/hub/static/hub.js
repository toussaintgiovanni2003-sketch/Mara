const byId = id => document.getElementById(id);
let token = "";
let busy = false;

function node(tag, text, className) {
  const result = document.createElement(tag);
  result.textContent = text;
  if (className) result.className = className;
  return result;
}

async function request(path, data) {
  const options = {headers: {"Authorization": "Bearer " + token}, cache: "no-store"};
  if (data) {
    options.method = "POST";
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(data);
  }
  const response = await fetch(path, options);
  const body = await response.json();
  if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Check the submitted fields.");
  return body;
}

async function run(operation, control) {
  if (busy) return;
  busy = true;
  if (control) control.disabled = true;
  byId("notice").textContent = "";
  try {
    await operation();
    await refresh();
  } catch (error) {
    byId("notice").textContent = error.message || "Request failed.";
  } finally {
    busy = false;
    if (control) control.disabled = false;
  }
}

function reviewForm(path, identity, positive, positiveLabel, canReject = true) {
  const form = node("form", "");
  const label = node("label", "Review note");
  label.htmlFor = "note-" + identity;
  const note = node("input", "");
  note.id = label.htmlFor;
  note.maxLength = 1000;
  note.required = true;
  const row = node("div", "", "row");
  const decisions = [[positive, positiveLabel]];
  if (canReject) decisions.push(["rejected", "Reject"]);
  for (const [decision, title] of decisions) {
    const button = node("button", title, decision === "rejected" ? "secondary" : "");
    button.type = "submit";
    button.value = decision;
    row.append(button);
  }
  form.addEventListener("submit", event => {
    event.preventDefault();
    const button = event.submitter;
    if (!button) return;
    void run(() => request(path, {decision: button.value, note: note.value}), button);
  });
  form.append(label, note, row);
  return form;
}

function summarize(data) {
  if (data.kind === "weather") {
    return [data.report_type, data.metric, data.value, "Valid " + data.valid_at].join(" · ");
  }
  if (data.kind === "health") {
    return [data.indicator, data.reporting_period, data.state, data.count ?? "Count unavailable"].join(" · ");
  }
  return (data.reported_status ? data.reported_status + " · " : "") + data.text;
}

function evidenceCard(item) {
  const payload = item.payload;
  const article = node("article", "", "card");
  article.append(
    node("h3", item.kind + " · " + item.area),
    node("p", item.source + " · " + item.hazard + " · " + item.decision, "meta"),
    node("p", summarize(payload)),
    node("p", "Record " + item.id + " · Provider reference " + item.external_id, "meta"),
    node("p", "Observed " + (payload.observed_at ?? "unknown") + " · Expires " + payload.expires_at, "meta"),
  );
  if (item.privacy) {
    article.append(node("p", "Community privacy · " + item.privacy.mode +
      (item.privacy.flags.length ? " · " + item.privacy.flags.join(", ") : ""), "meta"));
  }
  if (item.decision === "pending") {
    article.append(reviewForm("/api/evidence/" + item.id + "/review", item.id, "verified", "Verify source"));
  } else if (item.decision === "verified") {
    article.append(reviewForm("/api/evidence/" + item.id + "/review", item.id, "withdrawn", "Withdraw evidence", false));
  }
  return article;
}

function briefCard(item) {
  const draft = item.payload;
  const article = node("article", "", "card");
  article.append(node("h3", draft.area + " · " + draft.hazard),
    node("p", item.decision + " · " + draft.method, "meta"));
  const list = node("ul", "");
  for (const suggestion of draft.suggestions) {
    list.append(node("li", suggestion.action.replaceAll("_", " ") + " · " +
      (suggestion.origin === "local-model" ? "AI draft · " : suggestion.origin === "rules" ? "Rules · " : "") +
      suggestion.rationale +
      " · Evidence " + suggestion.evidence_ids.join(", ") +
      (suggestion.procedure_id ? " · Procedure " + suggestion.procedure_id : "")));
  }
  article.append(draft.suggestions.length ? list : node("p", "No recommendation from current verified evidence."));
  const details = node("details", "");
  details.append(node("summary", "Evidence and procedures"));
  for (const row of draft.evidence) {
    details.append(node("p", row.id + " · " + row.source + " · " + summarize(row.payload), "meta"));
  }
  for (const procedure of draft.procedures) {
    details.append(node("p", procedure.id + " · " + procedure.issuer + " · " + procedure.title +
      " · " + procedure.version + " · " + procedure.reference + " · " + procedure.excerpt, "meta"));
  }
  article.append(details);
  for (const issue of draft.weather_quality || []) {
    article.append(node("p", "Weather quality · " + issue.issues.join(", ").replaceAll("_", " ") +
      " · Evidence " + issue.evidence_ids.join(", "), "meta"));
  }
  for (const option of draft.options || []) {
    article.append(node("p", option.label + " · " + option.assessment.replaceAll("_", " ")));
    if (option.blockers.length) article.append(node("p", "Blocked: " + option.blockers.join(", "), "meta"));
    if (option.unknowns.length) article.append(node("p", "Verify: " + option.unknowns.join(", "), "meta"));
  }
  if (item.decision === "pending" && (draft.suggestions.length || draft.options?.length)) {
    article.append(reviewForm("/api/briefs/" + item.id + "/review", item.id, "approved_for_planning", "Approve for planning"));
  }
  return article;
}

async function refresh() {
  const data = await request("/api/dashboard");
  const metrics = data.counts.map(row => {
    const metric = node("div", "", "metric");
    metric.append(node("strong", row.count), node("span", row.kind + " · " + row.decision));
    return metric;
  });
  byId("counts").replaceChildren(...(metrics.length ? metrics : [node("p", "No records received.")]));
  byId("evidence").replaceChildren(...(data.evidence.length ? data.evidence.map(evidenceCard) : [node("p", "No evidence yet.")]));
  byId("briefs").replaceChildren(...(data.briefs.length ? data.briefs.map(briefCard) : [node("p", "No briefs yet.")]));
  byId("reviews").replaceChildren(...data.reviews.map(review => node("p",
    review.created_at + " · " + review.reviewer + " · " + review.target_id + " · " + review.decision, "meta")));
  const model = await request("/api/model");
  const status = {
    installed: model.model + " installed locally · draft results identify the actual method used.",
    not_installed: model.model + " missing locally · rules available.",
    unavailable: model.model + " configured; local Ollama unreachable · rules available.",
    disabled: "Rules only · no local model configured.",
  };
  byId("model-status").textContent = status[model.state];
  await refreshWatch();
  byId("workspace").hidden = false;
}

byId("access").addEventListener("submit", event => {
  event.preventDefault();
  if (busy) return;
  token = byId("token").value;
  byId("token").value = "";
  byId("workspace").hidden = true;
  void run(async () => {}, event.submitter);
});
byId("refresh").addEventListener("click", event => void run(async () => {}, event.currentTarget));
byId("draft").addEventListener("submit", event => {
  event.preventDefault();
  const values = new FormData(event.currentTarget);
  const options = [...document.querySelectorAll(".option-fields")].map(fields => {
    const option = Object.fromEntries([...fields.querySelectorAll("input, select")]
      .map(control => [control.name, control.value]));
    option.evidence_ids = option.evidence_ids.split(/[ ,]+/).filter(Boolean);
    return option;
  });
  const data = {area: values.get("area"), hazard: values.get("hazard"), options};
  void run(() => request("/api/briefs", data), event.submitter);
});


byId("add-option").addEventListener("click", () => {
  const container = byId("option-fields");
  if (container.children.length >= 10) return;
  const fieldset = node("fieldset", "", "option-fields");
  fieldset.append(node("legend", "Resource option"));
  for (const name of ["label", "access", "power", "backhaul", "staffing", "compatibility", "evidence_ids"]) {
    const label = node("label", name.replaceAll("_", " "));
    const control = node(name === "label" || name === "evidence_ids" ? "input" : "select", "");
    control.name = name;
    if (control.tagName === "SELECT") {
      for (const value of ["unknown", "confirmed", "blocked"]) {
        control.append(node("option", value));
      }
    } else {
      control.required = name === "label";
      control.maxLength = 1200;
    }
    label.append(control);
    fieldset.append(label);
  }
  const remove = node("button", "Remove option", "secondary");
  remove.type = "button";
  remove.addEventListener("click", () => fieldset.remove());
  fieldset.append(remove);
  container.append(fieldset);
});


async function refreshWatch() {
  const rows = await request("/api/watch");
  byId("watch").replaceChildren(...rows.map(row => node("p",
    row.source + " · " + row.state.replaceAll("_", " ") + (row.last_ingested_at ? " · " + row.last_ingested_at : ""),
    "meta")));
}

setInterval(() => {
  if (token && !byId("workspace").hidden) {
    void refreshWatch().catch(() => byId("watch").replaceChildren(node("p", "Source watch unavailable.", "meta")));
  }
}, 20000);


byId("surveillance").addEventListener("submit", event => {
  event.preventDefault();
  const area = new FormData(event.currentTarget).get("area").trim();
  void run(async () => {
    const data = await request("/api/surveillance/" + encodeURIComponent(area));
    const results = [node("p", data.area + " · " + data.as_of, "meta")];
    if (data.limited_history) results.push(node("p", "Health history limit reached. Threshold evaluation withheld."));
    if (data.weather_window_limited) results.push(node("p", "Weather checks use the 150 most recent records."));
    for (const issue of data.issues) {
      results.push(node("p", issue.source + " · " + issue.issues.join(", ").replaceAll("_", " ") +
        " · Evidence " + issue.evidence_ids.join(", "), "meta"));
    }
    for (const signal of data.signals) {
      results.push(node("p", signal.indicator + " · " + signal.state.replaceAll("_", " ") +
        " · " + signal.rule_version));
      results.push(node("p", signal.reason ? signal.reason.replaceAll("_", " ")
        : "Observed " + signal.rate_per_1000 + " per 1,000 · Exercise threshold " +
          signal.threshold_per_1000 + " · Baseline median " + signal.baseline_per_1000, "meta"));
    }
    if (!data.issues.length && !data.signals.length) {
      results.push(node("p", "No quality flags or configured symptom rules for this area.", "meta"));
    }
    byId("quality-results").replaceChildren(...results);
  }, event.submitter);
});
