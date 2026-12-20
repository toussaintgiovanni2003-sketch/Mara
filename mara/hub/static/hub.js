const byId = id => document.getElementById(id);
let token = "";
let busy = false;
let records = {evidence: [], community: []};
let accountStream = null;
let selectedIncident = null;
let vulnerabilityTopics = new Map();
let localAgencies = {};
let meshSource = null;
let latestHealth = [];
let mapAreas = [];
const coverageMaps = new Map();
const streamLabels = {weather: "Weather", health: "Health", community: "Vulnerability"};
const channelLabels = {whatsapp: "WhatsApp", meshtastic: "Meshtastic", web: "Web"};
function reportChannel(item) {
  if (item.privacy?.channel) return item.privacy.channel;
  if (item.privacy?.flow) return "whatsapp";
  return item.source === meshSource ? "meshtastic" : "";
}
const stateLabels = {
  pending: "Pending review", verified: "Verified", rejected: "Rejected", withdrawn: "Withdrawn",
  no_record: "No record", stale_or_expired: "Stale or expired", approved_for_planning: "Approved for planning",
  review_signal: "Review signal", below_exercise_threshold: "Below exercise threshold", insufficient_data: "Insufficient data",
};
const labelFor = value => stateLabels[value] ?? String(value).replaceAll("_", " ");
const formatTime = value => value ? new Date(value).toLocaleString("en-TT", {
  timeZone: "America/Port_of_Spain", timeZoneName: "short", year: "numeric", month: "short", day: "numeric",
  hour: "2-digit", minute: "2-digit",
}) : "Unknown";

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
  if (!response.ok) {
    const error = new Error(typeof body.detail === "string" ? body.detail : "Check the submitted fields.");
    error.status = response.status;
    throw error;
  }
  return body;
}

async function run(operation, control, notice = byId("notice")) {
  if (busy) return;
  busy = true;
  if (control) control.disabled = true;
  byId("notice").textContent = "";
  notice.textContent = "";
  try {
    await operation();
    await refresh();
  } catch (error) {
    if (error.status === 401 && token) {
      token = "";
      window.location.reload();
      return;
    }
    notice.textContent = error.message || "Request failed.";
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

function clinicalMeasure(value) {
  return value === "immunizations" ? "encounters with immunization" : labelFor(value || "symptom_encounters");
}

function summarize(data) {
  if (data.kind === "weather") {
    if (data.report_type === "historical_estimate") {
      return data.value + " mm · Daily gridded estimate · " + data.valid_at.slice(0, 10) + " (UTC)";
    }
    const reading = data.metric === "pm25_ug_m3" ? Number(data.value.toFixed(3)) + " µg/m³ over " + data.accumulation_minutes + " min"
      : data.metric === "air_temperature_c" ? data.value + " °C"
      : data.value + " mm" + (data.accumulation_minutes ? " in " + data.accumulation_minutes + " min" : "");
    return reading + " · " + data.report_type + " · Valid " + formatTime(data.valid_at);
  }
  if (data.kind === "health") {
    return labelFor(data.indicator) + " · " + data.reporting_period + " · " +
      (data.count == null ? labelFor(data.state) + " count" : data.count + " reported " + clinicalMeasure(data.measure_type)) +
      (data.encounters ? " / " + data.encounters + " eligible encounters" : "");
  }
  return (data.reported_status ? labelFor(data.reported_status) + " · " : "") + data.text;
}

function badge(value) {
  const tag = node("span", labelFor(value), "badge");
  tag.dataset.state = value;
  return tag;
}

function terrainSummary(context) {
  const panel = node("div", "", "terrain-summary");
  const terrain = context.terrain;
  const record = (label, citation) => {
    const line = node("p", label);
    const source = node(citation.source_url ? "a" : "span", citation.source);
    if (citation.source_url) source.href = citation.source_url;
    line.append(node("br"), source, " · " + citation.as_of);
    return line;
  };
  if (context.kind === "demo" && (terrain || context.flood_susceptibility.length)) {
    panel.append(node("p", "Exercise data", "meta"));
  }
  if (terrain) {
    const readings = [labelFor(terrain.basis)];
    if (terrain.elevation_m !== null) readings.push(terrain.elevation_m + " m elevation");
    if (terrain.slope_degrees !== null) readings.push(terrain.slope_degrees + "° slope");
    if (terrain.resolution_m !== null) readings.push(terrain.resolution_m + " m resolution");
    panel.append(record(readings.join(" · "), terrain));
  } else {
    panel.append(node("p", "Terrain measurements unavailable.", "meta"));
  }
  for (const hazard of context.flood_susceptibility) {
    panel.append(record(labelFor(hazard.hazard) + " susceptibility · " + labelFor(hazard.level), hazard));
  }
  if (!context.flood_susceptibility.length) panel.append(node("p", "Flood susceptibility unassessed.", "meta"));
  return panel;
}

function evidenceCard(item, interactive = true) {
  const payload = item.payload;
  const topic = item.kind === "community" ? vulnerabilityTopics.get(payload.topic) : undefined;
  const channel = item.kind === "community" ? channelLabels[reportChannel(item)] : undefined;
  const article = node("article", "", "card");
  const heading = node("div", "", "card-heading");
  heading.append(node("h3", (topic?.label || streamLabels[item.kind]) + " · " + item.area), badge(item.decision));
  article.append(heading, node("p", [channel, item.source, topic ? null : item.hazard].filter(Boolean).join(" · "), "meta"));
  if (!topic) article.append(node("p", summarize(payload)));
  if (item.kind === "health") {
    const formats = {"fhir-measure-report": "FHIR R4 MeasureReport", "openehr-aql": "openEHR aggregate"};
    article.append(node("p", [payload.care_setting && labelFor(payload.care_setting),
      formats[payload.export_format] || "Normalized aggregate"].filter(Boolean).join(" · "), "meta"));
  }
  if (payload.reporting_sites != null) {
    article.append(node("p", "Reporting coverage: " + payload.reporting_sites + " of " + payload.expected_sites + " sites", "meta"));
  }
  const attribution = {
    "open-meteo-cams-global": ["Open-Meteo · Copernicus Atmosphere Monitoring Service",
      "https://open-meteo.com/en/docs/air-quality-api"],
    "chirps-v2-daily": ["CHIRPS v2.0 · Climate Hazards Center",
      "https://www.chc.ucsb.edu/data/chirps"],
  }[payload.dataset];
  if (attribution) {
    const link = node("a", attribution[0], "meta");
    link.href = attribution[1];
    article.append(link);
  }
  const details = node("details", "");
  details.open = !interactive;
  details.append(
    node("summary", "Source and provenance"),
    node("p", "Record " + item.id + " · Provider reference " + item.external_id, "meta"),
    node("p", "Observed " + formatTime(payload.observed_at) + " · Expires " + formatTime(payload.expires_at), "meta"),
  );
  if (item.kind === "community" && item.privacy) {
    details.append(node("p", "Community privacy · " + labelFor(item.privacy.mode) +
      (item.privacy.flags.length ? " · " + item.privacy.flags.map(labelFor).join(", ") : ""), "meta"));
  }
  if (item.privacy?.uploaded_by) {
    details.append(node("p", "Uploaded by " + item.privacy.uploaded_by, "meta"));
  }
  const referral = topic?.team === "municipal-dmu" ? localAgencies[item.area] ?? topic : topic;
  if (referral) {
    const paragraph = node("p", "", "referral");
    const link = node("a", referral.agency);
    link.href = referral.agency_url;
    link.rel = "noreferrer";
    paragraph.append(node("strong", "Suggested referral"), link);
    article.append(paragraph);
  }
  const flow = item.privacy?.flow;
  if (flow) {
    details.append(node("p", "Location type: " + labelFor(flow.site_type) +
      " · Reported observation: " + labelFor(flow.observed_when), "meta"));
    if (flow.media_id) {
      const button = node("button", "View WhatsApp photo", "secondary");
      button.type = "button";
      const result = node("div", "");
      button.addEventListener("click", async () => {
        button.disabled = true;
        try {
          const response = await fetch("/api/evidence/" + item.id + "/whatsapp-photo", {
            headers: {"Authorization": "Bearer " + token}, cache: "no-store",
          });
          if (!response.ok) throw new Error("Photo unavailable");
          const url = URL.createObjectURL(await response.blob());
          const image = node("img", "");
          image.alt = "Hazard photo submitted via WhatsApp";
          image.className = "report-photo";
          image.addEventListener("load", () => URL.revokeObjectURL(url), {once: true});
          image.addEventListener("error", () => URL.revokeObjectURL(url), {once: true});
          result.replaceChildren(image);
          const area = response.headers.get("X-MaRa-Photo-Area");
          if (area) result.append(node("p", "Photo GPS suggests " + area + ". Confirm against the report.", "meta"));
        } catch {
          result.replaceChildren(node("p", "Photo unavailable from WhatsApp.", "meta"));
        } finally {
          button.disabled = false;
        }
      });
      details.append(button, result);
    }
  }
  article.append(details);
  if (interactive && (item.kind === "weather" || item.kind === "community")) {
    const terrain = node("details", "");
    terrain.append(node("summary", "Terrain and flood susceptibility"));
    terrain.addEventListener("toggle", async () => {
      if (!terrain.open || terrain.dataset.loaded) return;
      terrain.dataset.loaded = "true";
      try {
        terrain.append(terrainSummary(await request("/api/terrain/" + encodeURIComponent(item.area))));
      } catch {
        terrain.append(node("p", "Area context unavailable.", "meta"));
      }
    });
    article.append(terrain);
  }
  if (interactive && item.decision === "pending") {
    article.append(reviewForm("/api/evidence/" + item.id + "/review", item.id, "verified", "Verify source"));
  } else if (interactive && item.decision === "verified") {
    article.append(reviewForm("/api/evidence/" + item.id + "/review", item.id, "withdrawn", "Withdraw evidence", false));
  }
  if (interactive && item.kind === "community") {
    if (item.followup) {
      article.append(node("p", "Follow-up assigned to " + item.followup.owner +
        " · " + formatTime(item.followup.assigned_at), "assignment"));
    } else if (["pending", "verified"].includes(item.decision) && Date.parse(item.expires_at) > Date.now()) {
      const form = node("form", "");
      const label = node("label", "Responsible team");
      const owner = node("input", "");
      label.append(owner);
      owner.required = true;
      owner.maxLength = 96;
      owner.placeholder = referral?.team ?? "e.g. municipal-dmu";
      const button = node("button", "Assign follow-up");
      form.append(label, button);
      form.addEventListener("submit", event => {
        event.preventDefault();
        void run(() => request("/api/evidence/" + item.id + "/follow-up", {owner: owner.value}), button);
      });
      article.append(form);
    }
  }
  return article;
}

function renderEvidence(section) {
  const state = byId(section + "-state").value;
  const query = byId(section + "-search").value.trim().toLowerCase();
  const recent = records[section];
  const topic = section === "community" ? byId("community-topic").value : "";
  const channel = section === "community" ? byId("community-channel").value : "";
  const rows = recent.filter(item => (!state || item.decision === state) && (!topic || item.payload.topic === topic) &&
    (!channel || reportChannel(item) === channel) &&
    (!query || [item.area, item.source, item.id, vulnerabilityTopics.get(item.payload.topic)?.label ?? labelFor(item.payload.topic || "")].some(
      value => value.toLowerCase().includes(query))));
  byId(section + "-count").textContent = "Showing " + rows.length + " of " + recent.length + " recent records";
  if (section === "community") {
    if (!rows.some(row => row.id === selectedIncident)) selectedIncident = rows[0]?.id;
    const active = rows.find(row => row.id === selectedIncident);
    byId("community-detail").replaceChildren(...(active ? [evidenceCard(active)] : []));
    byId(section).replaceChildren(...(rows.length ? rows.map(item => {
      const select = node("button", "", "incident-row");
      select.type = "button";
      select.setAttribute("aria-pressed", item.id === selectedIncident);
      const name = node("span", "");
      const details = [item.area, channelLabels[reportChannel(item)], formatTime(item.inserted_at)].filter(Boolean);
      name.append(node("strong", vulnerabilityTopics.get(item.payload.topic)?.label || labelFor(item.payload.topic)), node("small", details.join(" · ")));
      select.append(name, badge(item.decision));
      select.addEventListener("click", () => {
        selectedIncident = item.id;
        renderEvidence("community");
        byId("community").querySelector('[aria-pressed="true"]').focus();
      });
      return select;
    }) : [node("p", "No matching community reports.", "empty")]));
    return;
  }
  byId(section).replaceChildren(...(rows.length ? rows.map(item => evidenceCard(item))
    : [node("p", "No matching records.", "empty")]));
}

function renderHealth() {
  const area = byId("health-area").value;
  const state = byId("health-state").value;
  const records = latestHealth.filter(item => (!area || item.area === area) && (!state || item.decision === state));
  renderHealthSummary(latestHealth.filter(item => !area || item.area === area));
  byId("health-evidence").replaceChildren(...(records.length ? records.map(item => evidenceCard(item))
    : [node("p", "No recent health reports match these filters.", "empty")]));
}

function initializeCoverageMap(id) {
  const map = L.map(id, {scrollWheelZoom: false, maxZoom: 19});
  const status = byId(id + "-status");
  const bounds = L.latLngBounds([10.02, -61.95], [11.38, -60.49]);
  const tiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    referrerPolicy: "strict-origin-when-cross-origin",
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>',
  });
  let missing = false;
  tiles.on("loading", () => { missing = false; });
  tiles.on("tileerror", () => { missing = true; });
  tiles.on("load", () => {
    status.textContent = missing ? "Some map tiles are unavailable. Reporting areas are listed below." : "";
    status.hidden = !missing;
  });
  map.attributionControl.setPrefix(false);
  map.fitBounds(bounds, {padding: [12, 12]});
  tiles.addTo(map);
  const markers = L.layerGroup().addTo(map);
  const instance = {map, markers};
  coverageMaps.set(id, instance);
  return instance;
}

function renderMap(community = false) {
  const kind = community ? "community" : byId("map-stream").value;
  const id = community ? "community-map" : "area-map";
  if (!byId(id).clientWidth) return;
  const instance = coverageMaps.get(id) || initializeCoverageMap(id);
  instance.map.invalidateSize({pan: false});
  instance.markers.clearLayers();
  const cards = mapAreas.map(area => {
    const coverage = area.streams[kind];
    const label = area.label.replaceAll("-", " ");
    const counts = coverage
      ? coverage.current + " current verified · " + coverage.pending + " current pending · " + coverage.received + " retained"
      : "No reports received for this layer";
    const card = node("article", "");
    card.append(node("h3", label), node("p", counts, "meta"));
    if (area.latitude == null) {
      card.append(node("p", "Area marker unavailable", "meta"));
    } else {
      const marker = L.circleMarker([area.latitude, area.longitude], {
        radius: 8, color: "#fff", weight: 2,
        fillColor: coverage?.current ? "#217253" : "#345e7d", fillOpacity: 1,
      });
      const popup = node("div", "");
      popup.append(node("strong", label), node("p", counts));
      marker.bindPopup(popup).addTo(instance.markers);
    }
    const link = node("a", "Review " + label);
    const section = {weather: "evidence", community: "community", health: "health"}[kind];
    link.href = "#" + section + "-view";
    link.addEventListener("click", () => {
      if (kind === "health") {
        byId("health-area").value = area.id;
        byId("health-state").value = "";
        renderHealth();
      } else {
        byId(section + "-state").value = "";
        byId(section + "-search").value = area.id;
        renderEvidence(section);
      }
    });
    card.append(link);
    return card;
  });
  byId(community ? "community-areas" : "map-areas").replaceChildren(...(cards.length ? cards : [node("p", "No areas configured or reported.", "empty")]));
}

byId("map-stream").addEventListener("change", () => renderMap());
byId("health-area").addEventListener("change", renderHealth);
byId("health-state").addEventListener("change", renderHealth);

function evidenceLinks(ids) {
  const row = node("div", "", "row");
  for (const id of ids) {
    const link = node("button", "View " + id.slice(0, 8), "secondary reference");
    link.type = "button";
    link.setAttribute("aria-label", "View evidence " + id);
    link.addEventListener("click", async () => {
      link.disabled = true;
      try {
        const record = await request("/api/evidence/" + encodeURIComponent(id));
        byId("dialog-evidence").replaceChildren(evidenceCard(record, false));
        if (!byId("evidence-dialog").open) byId("evidence-dialog").showModal();
      } catch (error) {
        byId("notice").textContent = error.message || "Could not load evidence.";
      } finally {
        link.disabled = false;
      }
    });
    row.append(link);
  }
  return row;
}

function briefCard(item) {
  const draft = item.payload;
  const article = node("article", "", "card");
  const heading = node("div", "", "card-heading");
  heading.append(node("h3", draft.area + " · " + draft.hazard), badge(item.decision));
  const scope = accountStream ? "" : (streamLabels[item.stream] || "Cross-stream") + " · ";
  article.append(heading, node("p", scope + labelFor(draft.method) + " · " + formatTime(item.created_at), "meta"));
  const list = node("ul", "");
  for (const suggestion of draft.suggestions) {
    const task = node("li", "");
    task.append(node("strong", labelFor(suggestion.action) + " · " +
      (suggestion.origin === "openai" ? "OpenAI draft" : suggestion.origin === "local-model" ? "Local AI draft" : "Rules")),
      node("p", suggestion.rationale));
    if (suggestion.procedure_id) task.append(node("p", "Procedure " + suggestion.procedure_id, "meta"));
    task.append(evidenceLinks(suggestion.evidence_ids));
    list.append(task);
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
  if (draft.terrain_context && (draft.terrain_context.terrain || draft.terrain_context.flood_susceptibility.length)) {
    const terrain = node("details", "");
    terrain.append(node("summary", "Terrain and flood susceptibility"), terrainSummary(draft.terrain_context));
    article.append(terrain);
  }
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
  if ([null, "weather"].includes(accountStream) && [null, "weather"].includes(item.stream) &&
      item.decision === "approved_for_planning" && ["flood", "heat"].includes(draft.hazard)) {
    const button = node("button", "Prepare warning draft", "secondary");
    button.type = "button";
    const output = node("div", "");
    button.addEventListener("click", async () => {
      button.disabled = true;
      output.replaceChildren();
      try {
        const warning = await request("/api/briefs/" + item.id + "/warning-draft");
        const preview = node("textarea", "", "warning-preview");
        preview.value = warning.message;
        preview.readOnly = true;
        preview.setAttribute("aria-label", "Warning text for agency review");
        output.append(preview, node("p", warning.utf8_bytes +
          " bytes · Agency authorization required before any release.", "meta"), evidenceLinks(warning.evidence_ids));
      } catch (error) {
        output.append(node("p", error.message, "meta"));
      } finally {
        button.disabled = false;
      }
    });
    article.append(button, output);
  }
  return article;
}

function bars(rows, keys, unit) {
  const chart = node("div", "", "bar-chart");
  const scale = Math.max(1, ...rows.flatMap(row => keys.map(([key]) => Math.abs(row[key]))));
  for (const row of rows) {
    const group = node("div", "", "bar-group");
    group.append(node("strong", row.label));
    for (const [key, label] of keys) {
      const line = node("div", "", "bar-line");
      const meter = node("meter", "");
      meter.max = scale;
      meter.value = Math.abs(row[key]);
      const caption = label + " " + row[key] + " " + unit;
      meter.setAttribute("aria-label", caption);
      line.append(meter, node("span", caption));
      group.append(line);
    }
    chart.append(group);
  }
  return chart;
}

function renderHealthSummary(rows) {
  const latest = rows.find(row => !["rejected", "withdrawn"].includes(row.decision));
  const table = byId("health-metrics");
  const chart = byId("health-chart");
  const coverage = byId("health-coverage");
  table.replaceChildren();
  chart.replaceChildren();
  coverage.replaceChildren(node("h3", "Reporting coverage"));
  if (!latest) {
    chart.append(node("p", "No facility reports for this selection.", "empty"));
    coverage.append(node("p", "Coverage unavailable.", "meta"));
    return;
  }
  const data = latest.payload;
  const metric = (label, value) => {
    const card = node("div", "", "metric");
    card.append(node("h3", label), node("strong", value));
    return card;
  };
  table.append(metric("Reporting sites", data.reporting_sites == null ? "Unknown" :
    data.reporting_sites + " of " + data.expected_sites), metric("Reported " + clinicalMeasure(data.measure_type),
    data.count == null ? labelFor(data.state) : data.count), metric("Reporting week", data.reporting_period));
  coverage.append(node("p", latest.area + " · " + latest.source + " · " + labelFor(latest.decision), "meta"));
  if (data.reporting_sites == null) {
    coverage.append(node("p", "This summary did not include site coverage."));
  } else {
    const missing = data.expected_sites - data.reporting_sites;
    coverage.append(node("p", missing ? "Coverage incomplete · " + missing + " site reports outstanding" : "All expected sites reported."));
  }
  const periods = new Map();
  for (const row of rows) {
    const value = row.payload;
    if (row.area !== latest.area || row.source !== latest.source || row.decision !== "verified" ||
        !data.cohort_version || value.case_definition !== data.case_definition ||
        value.indicator !== data.indicator || value.cohort_version !== data.cohort_version ||
        value.measure_type !== data.measure_type || value.care_setting !== data.care_setting) continue;
    const items = periods.get(value.reporting_period) || [];
    items.push(value);
    periods.set(value.reporting_period, items);
  }
  const series = [...periods].sort(([a], [b]) => a.localeCompare(b)).slice(-6)
    .filter(([, values]) => values.length === 1 && values[0].count != null)
    .map(([label, [value]]) => ({label, count: value.count}));
  chart.append(node("p", latest.area + " · " + labelFor(data.indicator) + " · " + latest.source, "meta"));
  chart.append(series.length ? bars(series, [["count", clinicalMeasure(data.measure_type)]], "") :
    node("p", "No comparable verified aggregates yet.", "empty"));
}

async function renderClimate(rows) {
  const latest = rows.find(row => !["rejected", "withdrawn"].includes(row.decision));
  const card = byId("climate-current");
  card.replaceChildren(node("h3", "Latest weather record"));
  byId("climate-chart").replaceChildren();
  byId("climate-comparison").replaceChildren();
  if (!latest) {
    card.append(node("p", "No weather records available.", "empty"));
    return;
  }
  card.append(node("p", summarize(latest.payload)), node("p", latest.area + " · " + latest.source +
    " · " + labelFor(latest.decision), "meta"));
  try {
    const quality = await request("/api/surveillance/" + encodeURIComponent(latest.area));
    const comparisons = quality.calibration.filter(pair => pair.metric === "rainfall_mm");
    const interval = comparisons[0]?.accumulation_minutes;
    const paired = comparisons.filter(pair => pair.accumulation_minutes === interval).slice(0, 5).reverse();
    byId("climate-chart").append(paired.length ? bars(
      paired.map(pair => ({...pair, label: formatTime(pair.valid_at)})),
      [["forecast", "Forecast"], ["observation", "Observed"]], "mm / " + interval + " min") :
      node("p", "No verified rainfall pairs at matching times and intervals.", "empty"));
    const details = byId("climate-comparison");
    details.append(node("h3", "Comparison review"));
    for (const pair of paired) {
      details.append(node("p", formatTime(pair.valid_at) + " · Difference " + pair.forecast_minus_observation + " mm"),
        evidenceLinks(pair.evidence_ids));
    }
    if (!paired.length) details.append(node("p", "Check the data-quality page for findings.", "meta"));
  } catch {
    byId("climate-chart").append(node("p", "Comparison unavailable.", "empty"));
  }
}

async function renderCoordination() {
  const panel = byId("coordination-action");
  panel.replaceChildren();
  try {
    const {suggestion, area} = await request("/api/coordination");
    if (!suggestion) {
      panel.append(node("p", "No cross-stream action awaiting review.", "meta"));
      const link = node("a", "Build a preparedness brief");
      link.href = "#brief-view";
      panel.append(link);
      return;
    }
    panel.append(node("h3", labelFor(suggestion.action)), badge("pending"),
      node("p", area + " · " + (suggestion.origin === "local-model" ? "AI draft" : "Rule suggestion"), "meta"),
      node("p", suggestion.rationale), evidenceLinks(suggestion.evidence_ids));
  } catch {
    panel.append(node("p", "Coordination suggestion unavailable.", "meta"));
  }
}

function renderHealthContext(context) {
  const panel = byId("health-context");
  panel.replaceChildren(node("h3", "Weekly community and facility comparison"));
  for (const group of context.weeks) {
    const card = node("article", "", "card");
    card.append(node("h4", group.week + " · " + group.area + " · " + labelFor(group.context)));
    const community = group.community;
    if (community) {
      const counts = Object.entries(community.symptoms).map(([name, count]) => labelFor(name) + " " + count);
      card.append(node("p", "WhatsApp · " + community.responses + " eligible responses · " +
        (counts.join(", ") || "Symptom counts withheld")));
    } else {
      card.append(node("p", "WhatsApp · No releasable community total", "meta"));
    }
    for (const facility of group.facilities) {
      const counts = facility.state === "reported" ? facility.count + " " + clinicalMeasure(facility.measure_type) +
        (facility.encounters == null ? "" : " / " + facility.encounters + " eligible encounters") : labelFor(facility.state);
      const coverage = facility.reporting_sites == null ? "" :
        " · " + facility.reporting_sites + " of " + facility.expected_sites + " sites";
      card.append(node("p", facility.source + " · " + labelFor(facility.care_setting) + " · " + counts + coverage),
        node("p", facility.indicator + " · " + facility.case_definition + " · " + facility.cohort_version, "meta"),
        evidenceLinks([facility.evidence_id]));
    }
    if (!group.facilities.length) card.append(node("p", "No verified facility release for this group.", "meta"));
    panel.append(card);
  }
  if (!context.weeks.length) panel.append(node("p", "No releasable weekly results in the comparison window.", "meta"));
  panel.hidden = false;
}

async function renderChiaPanels() {
  if (!accountStream || accountStream === "weather") {
    const panel = byId("chia-activations");
    const {ready} = await request("/api/chia/activations");
    panel.replaceChildren(node("h3", "CHIA questionnaires ready for review"));
    for (const item of ready) {
      panel.append(node("p", labelFor(item.questionnaire) + " · " + item.area + " · " + item.value +
        " vs threshold " + item.threshold), evidenceLinks([item.evidence_id]));
    }
    if (!ready.length) panel.append(node("p", "No configured thresholds currently met.", "meta"));
    panel.hidden = false;
  }
  if (!accountStream || accountStream === "health") {
    const panel = byId("chia-symptoms");
    const [{days}, healthContext] = await Promise.all([
      request("/api/chia/symptom-summary"), request("/api/health/context"),
    ]);
    renderHealthContext(healthContext);
    panel.replaceChildren(node("h3", "CHIA test check-ins"));
    for (const item of days) {
      const line = node("div", "", "watch-row");
      const symptoms = Object.entries(item.symptoms).map(([key, count]) => labelFor(key) + " " + count);
      line.append(node("strong", item.day + " · " + item.area), node("span",
        labelFor(item.questionnaire) + " · " + item.responses + " responses · " +
        (symptoms.join(", ") || "Symptom counts suppressed"), "meta"));
      panel.append(line);
    }
    if (!days.length) panel.append(node("p", "No completed reporting days meet the minimum count.", "meta"));
    panel.hidden = days.length === 0;
  }
}

async function refreshFacilityProfiles() {
  const profiles = await request("/api/health/facility-profiles");
  const picker = byId("facility-profile");
  const current = picker.value;
  picker.replaceChildren(...profiles.map(profile => new Option(
    profile.source + " · " + profile.area + " · " + profile.indicator, profile.id
  )));
  if (profiles.some(profile => profile.id === current)) picker.value = current;
  byId("facility-upload").hidden = profiles.length === 0;
  if (!profiles.length) {
    byId("facility-notice").textContent = "No approved upload profile.";
  }
}

byId("facility-upload").addEventListener("submit", event => {
  event.preventDefault();
  const form = event.currentTarget;
  const values = new FormData(form);
  const status = byId("facility-notice");
  void run(async () => {
    const file = values.get("report");
    if (!(file instanceof File) || file.size === 0 || file.size > 60_000) {
      throw new Error("Choose a FHIR JSON file under 60 KB.");
    }
    let report;
    try {
      report = JSON.parse(await file.text());
    } catch {
      throw new Error("This file could not be read as JSON.");
    }
    const receipt = await request("/api/health/facility-upload", {
      profile: values.get("profile"),
      reporting_sites: Number(values.get("reporting_sites")),
      expected_sites: Number(values.get("expected_sites")),
      report,
    });
    status.textContent = receipt.replay ? "Report already filed · " + labelFor(receipt.decision) :
      receipt.state === "suppressed" ? "Submitted with suppressed counts · Pending review" : "Submitted · Pending review";
    form.reset();
  }, event.submitter, status);
});

async function refresh() {
  const [data, areas] = await Promise.all([request("/api/dashboard"), request("/api/map")]);
  mapAreas = areas;
  accountStream = data.account.stream;
  byId("account-name").textContent = data.account.name + " · " + (streamLabels[accountStream] || "Admin");
  byId("overview-nav").hidden = Boolean(accountStream);
  const climate = !accountStream || accountStream === "weather";
  byId("plans-nav").textContent = climate ? "Climate plans & warnings" : streamLabels[accountStream] + " plans";
  byId("plans-heading").textContent = climate ? "Plans and warning drafts" : "Preparedness plans";
  byId("quality-nav").hidden = accountStream === "community";
  for (const link of document.querySelectorAll(".nav [data-stream]")) {
    link.hidden = Boolean(accountStream && link.dataset.stream !== accountStream);
  }
  const layer = byId("map-stream");
  for (const option of layer.options) option.hidden = Boolean(accountStream && option.value !== accountStream);
  if (accountStream) layer.value = accountStream;
  layer.disabled = Boolean(accountStream);
  const metrics = Object.entries(streamLabels).filter(([kind]) => !accountStream || accountStream === kind).map(([kind, name]) => {
    const rows = data.counts.filter(row => row.kind === kind);
    const metric = node("article", "", "metric");
    metric.append(node("h3", name), node("strong", rows.reduce((sum, row) => sum + row.count, 0)),
      node("span", (rows.find(row => row.decision === "pending")?.count ?? 0) + " pending review · " +
        (rows.find(row => row.decision === "verified")?.count ?? 0) + " verified", "meta"));
    return metric;
  });
  byId("counts").replaceChildren(...metrics);
  records = {evidence: data.weather_evidence, community: data.community_evidence};
  byId("rainfall-archive").hidden = !data.historical_rainfall.length;
  byId("rainfall-history").replaceChildren(...data.historical_rainfall.map(item => evidenceCard(item)));
  latestHealth = data.health_evidence;
  vulnerabilityTopics = new Map(data.vulnerability_topics.map(item => [item.id, item]));
  localAgencies = data.local_agencies;
  meshSource = data.meshtastic_source;
  const topicSelect = byId("community-topic");
  const currentTopic = topicSelect.value;
  topicSelect.replaceChildren(new Option("Any issue", ""),
    ...[...vulnerabilityTopics.values()].map(item => new Option(item.label, item.id)));
  topicSelect.value = vulnerabilityTopics.has(currentTopic) ? currentTopic : "";
  const groups = [
    ["Water interruptions", ["water_service_disruption"]],
    ["Drainage and flooding", ["drainage", "flooding"]],
    ["Waste dumping", ["waste_dumping"]],
    ["Wildfire and climate impacts", ["wildfire", "heat_impact", "landslide", "coastal_erosion"]],
  ];
  byId("vulnerability-counts").replaceChildren(...groups.map(([label, topics]) => {
    const card = node("article", "", "metric");
    const count = records.community.filter(item => topics.includes(item.payload.topic)).length;
    const heading = node("h3", label);
    if (topics.includes("water_service_disruption")) {
      const icon = node("span", "", "water-drop");
      icon.setAttribute("aria-hidden", "true");
      heading.prepend(icon);
    }
    card.append(heading, node("strong", String(count)), node("span", "Recent reports", "meta"));
    return card;
  }));
  if (!accountStream || accountStream === "health") await refreshFacilityProfiles();
  renderEvidence("evidence");
  renderEvidence("community");
  const healthArea = byId("health-area");
  const selected = healthArea.value;
  healthArea.replaceChildren(new Option("All areas", ""), ...areas.map(area => new Option(area.label.replaceAll("-", " "), area.id)));
  healthArea.value = areas.some(area => area.id === selected) ? selected : "";
  renderHealth();
  if (!accountStream || accountStream === "weather") await renderClimate(records.evidence);
  if (!accountStream) await renderCoordination();
  byId("known-areas").replaceChildren(...[...new Set(data.evidence.map(item => item.area))].sort().map(area => {
    const option = node("option", "");
    option.value = area;
    return option;
  }));
  byId("briefs").replaceChildren(...(data.briefs.length ? data.briefs.map(briefCard) : [node("p", "No briefs yet.")]));
  byId("reviews").replaceChildren(...data.reviews.map(review => node("p",
    formatTime(review.created_at) + " · " + review.reviewer + " · " + review.target_id + " · " + review.decision, "meta")));
  const model = await request("/api/model");
  const status = {
    configured: model.model + " configured through OpenAI · drafts identify the method used.",
    missing_key: "OpenAI is configured. Rules used until the server has an API key.",
    installed: model.model + " installed locally · draft results identify the actual method used.",
    not_installed: model.model + " missing locally · rules available.",
    unavailable: model.model + " configured; local Ollama unreachable · rules available.",
    disabled: "Rules only · no local model configured.",
  };
  byId("model-status").textContent = status[model.state];
  await refreshWatch();
  await renderChiaPanels();
  byId("workspace").hidden = false;
  byId("account-tools").hidden = false;
  byId("landing").hidden = true;
  byId("workspace-heading").hidden = false;
  renderView();
}

byId("access").addEventListener("submit", async event => {
  event.preventDefault();
  if (busy) return;
  busy = true;
  event.submitter.disabled = true;
  const notice = byId("sign-in-notice");
  const password = byId("password");
  notice.textContent = "";
  try {
    const session = await request("/api/auth/login", {username: byId("username").value.trim(), password: password.value});
    password.value = "";
    token = session.token;
    await refresh();
    byId("workspace-heading").querySelector("h1").focus();
  } catch (error) {
    token = "";
    password.value = "";
    notice.textContent = error.message || "Sign-in failed.";
    password.focus();
  } finally {
    event.submitter.disabled = false;
    busy = false;
  }
});
function renderView() {
  if (byId("workspace").hidden) return;
  const views = [...document.querySelectorAll("[data-view]")];
  const available = [...document.querySelectorAll(".nav a:not([hidden])")];
  const target = available.find(link => link.hash === location.hash) ?? available[0];
  const active = byId(target.hash.slice(1));
  if (location.hash !== target.hash) history.replaceState(null, "", target.hash);
  for (const view of views) view.hidden = view !== active;
  if (active.id === "overview") renderMap();
  if (active.id === "community-view") renderMap(true);
  for (const link of document.querySelectorAll(".nav a")) {
    if (link.hash === "#" + active.id) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
}
window.addEventListener("hashchange", renderView);
for (const section of ["evidence", "community"]) {
  const form = byId(section + "-filter");
  form.addEventListener("input", () => renderEvidence(section));
  form.addEventListener("submit", event => event.preventDefault());
  form.addEventListener("reset", () => requestAnimationFrame(() => renderEvidence(section)));
}
byId("sign-out").addEventListener("click", () => {
  token = "";
  location.replace(location.pathname);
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
  const watchRow = row => {
    const line = node("div", "", "watch-row");
    const item = node("div", "");
    item.append(node("strong", row.source), node("p",
      row.last_ingested_at ? "Last received " + formatTime(row.last_ingested_at) : "No recorded update", "meta"));
    line.append(item, badge(row.state));
    return line;
  };
  byId("watch").replaceChildren(...rows.map(watchRow));
  const health = rows.filter(row => row.kind === "health");
  byId("health-watch").replaceChildren(...(health.length ? health.map(watchRow)
    : [node("p", "No aggregate health source is configured.", "meta")]));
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
    const results = [node("p", data.area + " · Checked " + formatTime(data.as_of), "meta")];
    if (data.limited_history) results.push(node("p", "Health history limit reached. Threshold evaluation withheld.", "empty"));
    if (data.weather_window_limited) results.push(node("p", "Weather checks use the 150 most recent records.", "meta"));
    if (data.signals.length) results.push(node("h3", "Symptom signals"));
    for (const signal of data.signals) {
      const card = node("article", "", "card signal");
      const heading = node("div", "", "card-heading");
      heading.append(node("strong", labelFor(signal.indicator)), badge(signal.state));
      card.append(heading, node("p", signal.source + " · " + (signal.reporting_period || "No period selected") +
        " · " + signal.rule_version, "meta"));
      if (signal.reason) {
        card.append(node("p", labelFor(signal.reason)));
      } else {
        const comparison = node("div", "", "signal-comparison");
        for (const [name, value] of [
          ["Observed rate", signal.rate_per_1000],
          ["Exercise threshold", signal.threshold_per_1000],
          ["Baseline median", signal.baseline_per_1000],
        ]) {
          const metric = node("div", "", "signal-metric");
          metric.append(node("strong", value + " per 1,000"), node("span", name, "meta"));
          comparison.append(metric);
        }
        card.append(comparison);
      }
      if (signal.evidence_ids?.length) card.append(evidenceLinks(signal.evidence_ids));
      results.push(card);
    }
    if (data.issues.length) results.push(node("h3", "Data-quality findings"));
    for (const issue of data.issues) {
      const card = node("article", "", "card finding");
      card.append(node("strong", issue.issues.map(labelFor).join(" · ")), node("p", issue.source, "meta"));
      if (issue.range) {
        const unit = issue.metric === "air_temperature_c" ? " °C" : " mm in 60 min";
        card.append(node("p", "Reported values " + issue.range.join(" to ") + unit +
          " · Exercise tolerance " + issue.exercise_tolerance + unit, "meta"));
      }
      card.append(evidenceLinks(issue.evidence_ids));
      results.push(card);
    }
    if (accountStream !== "health") results.push(node("h3", "Forecast calibration review"));
    if (accountStream !== "health" && !data.calibration.length) results.push(node("p", "No unambiguous verified pairs at matching times and intervals.", "meta"));
    for (const pair of data.calibration) {
      const card = node("article", "", "card finding");
      const unit = pair.metric === "air_temperature_c" ? " °C" :
        (pair.metric === "pm25_ug_m3" ? " µg/m³ / " : " mm / ") + pair.accumulation_minutes + " min";
      card.append(node("strong", formatTime(pair.valid_at)), node("p",
        "Forecast " + pair.forecast + unit + " · Observed " + pair.observation + unit +
        " · Difference " + pair.forecast_minus_observation + unit), evidenceLinks(pair.evidence_ids));
      results.push(card);
    }
    if (!data.issues.length && !data.signals.length) {
      results.push(node("p", "No quality flags or configured symptom rules for this area.", "empty"));
    }
    byId("quality-results").replaceChildren(...results);
  }, event.submitter);
});
