(() => {
  const byId = id => document.getElementById(id);
  const levels = {
    low: ["Low", "#217451"], moderate: ["Moderate", "#a56100"],
    high: ["High", "#b34932"], very_high: ["Very high", "#78294e"],
    unassessed: ["Unassessed", "#596d82"],
  };
  const bounds = [[10.02, -61.95], [11.38, -60.49]];
  const status = byId("public-map-status");

  function basemap() {
    if (!window.L) return null;
    const map = L.map("public-map", {scrollWheelZoom: false}).fitBounds(bounds);
    const tiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19, referrerPolicy: "strict-origin-when-cross-origin",
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>',
    });
    const feedback = byId("public-map-tiles");
    let missing = false;
    tiles.on("loading", () => { missing = false; });
    tiles.on("tileerror", () => { missing = true; });
    tiles.on("load", () => { feedback.textContent = missing ? "Some basemap tiles are unavailable." : ""; });
    map.attributionControl.setPrefix(false);
    tiles.addTo(map);
    return map;
  }

  function areaDetails(area, name) {
    const row = document.createElement("li");
    const label = document.createElement("strong");
    label.textContent = area.label;
    const level = document.createElement("span");
    level.textContent = name;
    row.append(label, level);
    const assessment = area.vulnerability;
    if (assessment.source) {
      const description = document.createElement("span");
      description.className = "meta";
      const source = document.createElement(assessment.source_url ? "a" : "span");
      source.textContent = assessment.source;
      if (assessment.source_url) source.href = assessment.source_url;
      description.append(source);
      if (assessment.as_of) description.append(" · " + assessment.as_of);
      row.append(description);
    }
    const explore = document.createElement("a");
    explore.className = "meta";
    explore.href = "/resident?area=" + encodeURIComponent(area.id) + "#community-checks";
    explore.textContent = "Try a community check";
    explore.setAttribute("aria-label", "Try a community check for " + area.label);
    row.append(explore);
    return row;
  }

  async function initialize() {
    const map = basemap();
    const mapKind = byId("public-map-kind");
    const legend = byId("public-map-legend");
    const results = byId("public-map-areas");
    try {
      const response = await fetch("/api/public/climate-vulnerability", {cache: "no-store"});
      if (!response.ok) throw new Error("Map data unavailable");
      const data = await response.json();
      if (!data.areas.length) {
        status.textContent = "No public vulnerability assessments available.";
        return;
      }
      mapKind.textContent = data.kind === "demo" ? "Exercise data" : "Area assessments";
      mapKind.hidden = false;
      for (const [name, color] of Object.values(levels)) {
        const item = document.createElement("li");
        const dot = document.createElement("i");
        dot.style.setProperty("--risk-color", color);
        dot.setAttribute("aria-hidden", "true");
        item.append(dot, name);
        legend.append(item);
      }
      legend.hidden = false;
      for (const area of data.areas) {
        const [name, color] = levels[area.vulnerability.level] ?? levels.unassessed;
        results.append(areaDetails(area, name));
        if (map) {
          const label = document.createElement("span");
          label.textContent = area.label + " · " + name;
          L.circleMarker([area.latitude, area.longitude], {
            radius: 10, color: "#fff", weight: 2, fillColor: color, fillOpacity: .9,
          }).bindPopup(label).addTo(map);
        }
      }
      if (!map) status.textContent = "Map unavailable. Area assessments are listed below.";
    } catch {
      status.textContent = "Public vulnerability assessments could not load.";
    }
  }

  void initialize();
})();
