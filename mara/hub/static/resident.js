"use strict";

const byId = id => document.getElementById(id);
const areaSelect = byId("resident-area");
const topicSelect = byId("resident-topic");
const webReport = byId("web-report");
const meshReport = byId("mesh-report");
const meshMessage = byId("mesh-message");
const profileForm = byId("profile-fields");
const profileFields = {
    name: 120,
    emergencyContact: 180,
    medications: 600,
    healthConditions: 600,
    supportNeeds: 600,
};
const storageKey = "mara.resident.profile.v1";
const iterations = 600_000;
const encoder = new TextEncoder();
const decoder = new TextDecoder("utf-8", {fatal: true});
let config = null;
let draftReport = null;
let submitting = false;
let profileBusy = false;
let openProfile = null;

function httpsUrl(value) {
    if (typeof value !== "string") return null;
    try {
        const url = new URL(value);
        return url.protocol === "https:" && !url.username && !url.password ? url.href : null;
    } catch {
        return null;
    }
}

function updateLink(link, url) {
    link.hidden = !url;
    if (url) link.href = url;
    else link.removeAttribute("href");
}

function selectedTopic() {
    return config?.topics.find(topic => topic.id === topicSelect.value);
}

function updateReporting() {
    const topic = selectedTopic();
    const area = areaSelect.value;
    const complete = Boolean(topic && area);
    const agency = byId("topic-agency");
    const referral = topic?.team === "municipal-dmu" ? config.local_agencies?.[area] ?? topic : topic;
    agency.replaceChildren();
    agency.hidden = !referral?.agency;
    if (referral?.agency) {
        const url = httpsUrl(referral.agency_url);
        if (url) {
            const link = document.createElement("a");
            link.href = url;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            link.textContent = referral.agency;
            agency.append(link);
        } else {
            agency.textContent = referral.agency;
        }
    }

    const chat = config?.whatsapp_areas.includes(area) ? config.whatsapp_number : null;
    const message = complete ? area + " | " + topic.prompt : "";
    updateLink(byId("hazard-chat"), message && chat ? "https://wa.me/" + chat + "?text=" + encodeURIComponent(message) : null);
    meshReport.hidden = !message || !config?.meshtastic_areas.includes(area);
    meshMessage.value = meshReport.hidden ? "" : message;
    byId("mesh-status").textContent = "";
    if (meshReport.hidden) meshReport.open = false;
    webReport.hidden = !config?.web_reporting;
    webReport.disabled = !complete || submitting || Boolean(draftReport?.saved);
    const channels = config?.web_reporting || (config?.whatsapp_number && config.whatsapp_areas.length) || config?.meshtastic_areas.length;
    byId("hazard-hint").textContent = !channels ? "Reporting is unavailable." :
        complete && !chat && !config.web_reporting && meshReport.hidden ? "Reporting is unavailable in this area." : "";
}

async function loadPublicConfig() {
    try {
        const response = await fetch("/api/resident/config", {cache: "no-store"});
        if (!response.ok) throw new Error("Configuration unavailable");
        const settings = await response.json();
        config = {
            ...settings,
            whatsapp_number: typeof settings.whatsapp_number === "string" && /^\d{8,15}$/.test(settings.whatsapp_number)
                ? settings.whatsapp_number : null,
            whatsapp_areas: Array.isArray(settings.whatsapp_areas) ? settings.whatsapp_areas : [],
            meshtastic_areas: Array.isArray(settings.meshtastic_areas) ? settings.meshtastic_areas : [],
            areas: Array.isArray(settings.areas) ? settings.areas : [],
            topics: Array.isArray(settings.topics) ? settings.topics : [],
        };
        for (const area of config.areas) areaSelect.add(new Option(area.label, area.id));
        const linkedArea = new URLSearchParams(location.search).get("area");
        if (config.areas.some(area => area.id === linkedArea)) areaSelect.value = linkedArea;
        for (const topic of config.topics) topicSelect.add(new Option(topic.label, topic.id));
        areaSelect.disabled = config.areas.length === 0;
        topicSelect.disabled = config.topics.length === 0;
        byId("location-help").hidden = !config.photo_location_enabled;
        updateLink(byId("weather-link"), httpsUrl(config.official_weather_url));
        const chat = config.whatsapp_number && config.whatsapp_health_enabled
            ? "https://wa.me/" + config.whatsapp_number + (config.whatsapp_health_menu ? "?text=MENU" : "") : null;
        updateLink(byId("health-chat"), chat);
        byId("health").hidden = byId("health-nav").hidden = !chat;
        updateReporting();
        const profile = byId("profile");
        if (location.hash === "#profile" && document.activeElement === profile) {
            profile.scrollIntoView({block: "start"});
        }
    } catch {
        byId("hazard-hint").textContent = "Reporting could not load. Try reloading the page.";
    }
}

async function suggestArea(body, contentType) {
    const status = byId("location-status");
    status.textContent = "Checking location…";
    try {
        const response = await fetch("/api/resident/location", {
            method: "POST", headers: {"Content-Type": contentType}, body,
        });
        if (!response.ok) throw new Error("Location lookup failed");
        const result = await response.json();
        const candidate = config.areas.find(area => area.id === result.area);
        const issue = config.topics.find(topic => topic.id === result.suggested_issue);
        if (issue && !topicSelect.value) {
            topicSelect.value = issue.id;
            topicSelect.dispatchEvent(new Event("change"));
        }
        if (!candidate) {
            status.textContent = (issue ? "Suggested issue: " + issue.label + ". " : "") +
                "No area found. Choose an area or mark it on the map.";
            return;
        }
        areaSelect.value = candidate.id;
        areaSelect.dispatchEvent(new Event("change"));
        status.textContent = "Suggested area: " + candidate.label + ". " +
            (issue ? "Suggested issue: " + issue.label + ". " : "") + "Check before reporting.";
    } catch {
        status.textContent = "Location lookup unavailable. Choose an area from the list.";
    }
}

byId("find-photo-location").addEventListener("click", async event => {
    const file = byId("location-photo").files[0];
    if (!file || file.size > 8 * 1024 * 1024) {
        byId("location-status").textContent = "Choose a photo up to 8 MB.";
        return;
    }
    const button = event.currentTarget;
    button.disabled = true;
    try {
        await suggestArea(file, "application/octet-stream");
    } finally {
        button.disabled = false;
        byId("location-photo").value = "";
    }
});

byId("pick-location").addEventListener("click", event => {
    if (!window.L) {
        byId("location-status").textContent = "Map unavailable. Choose an area from the list.";
        return;
    }
    byId("location-map").hidden = false;
    event.currentTarget.hidden = true;
    const map = L.map("location-map", {scrollWheelZoom: false}).fitBounds([[10.02, -61.95], [11.38, -60.49]]);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19, referrerPolicy: "strict-origin-when-cross-origin",
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>',
    }).addTo(map);
    let marker;
    let pending = false;
    byId("location-status").textContent = "Tap the observation location on the map.";
    map.on("click", async ({latlng}) => {
        if (pending) return;
        pending = true;
        marker?.remove();
        marker = L.circleMarker(latlng, {radius: 7}).addTo(map);
        try {
            await suggestArea(JSON.stringify({latitude: latlng.lat, longitude: latlng.lng}), "application/json");
        } finally {
            pending = false;
        }
    });
});

for (const select of [areaSelect, topicSelect]) {
    select.addEventListener("change", () => {
        draftReport = null;
        updateReporting();
    });
}

webReport.addEventListener("click", async () => {
    if (!config?.web_reporting || !areaSelect.value || !selectedTopic() || submitting || draftReport?.saved) return;
    const status = byId("hazard-hint");
    try {
        draftReport ??= {id: crypto.randomUUID(), area: areaSelect.value, topic: topicSelect.value};
        submitting = true;
        webReport.disabled = areaSelect.disabled = topicSelect.disabled = true;
        status.textContent = "Submitting your report…";
        const response = await fetch("/api/resident/report", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify(draftReport),
        });
        if (!response.ok) throw new Error("Report unavailable");
        const receipt = await response.json();
        if (typeof receipt.id !== "string") throw new Error("Invalid receipt");
        draftReport.saved = true;
        status.textContent = "Report saved for review.";
    } catch {
        status.textContent = "Unable to confirm. Retry with the same area and issue.";
    } finally {
        submitting = false;
        areaSelect.disabled = topicSelect.disabled = false;
        webReport.disabled = Boolean(draftReport?.saved);
    }
});

byId("mesh-copy").addEventListener("click", async () => {
    if (!meshMessage.value) return;
    const status = byId("mesh-status");
    try {
        await navigator.clipboard.writeText(meshMessage.value);
        status.textContent = "Message copied.";
    } catch {
        meshMessage.select();
        status.textContent = "Copy the selected message.";
    }
});

function getSavedProfile() {
    return localStorage.getItem(storageKey);
}

function base64(bytes) {
    return btoa(Array.from(bytes, value => String.fromCharCode(value)).join(""));
}

function bytes(value) {
    return Uint8Array.from(atob(value), value => value.charCodeAt(0));
}

function formValues() {
    const values = new FormData(profileForm);
    return Object.fromEntries(Object.entries(profileFields).map(([name, limit]) => [
        name, String(values.get(name) || "").trim().slice(0, limit),
    ]));
}

function fillProfile(values = {}) {
    for (const [name, limit] of Object.entries(profileFields)) {
        const value = values[name];
        profileForm.elements.namedItem(name).value = typeof value === "string" ? value.slice(0, limit) : "";
    }
}

async function profileKey(password, salt) {
    const material = await crypto.subtle.importKey("raw", encoder.encode(password), {name: "PBKDF2"}, false, ["deriveKey"]);
    return crypto.subtle.deriveKey({name: "PBKDF2", salt, iterations, hash: "SHA-256"}, material,
        {name: "AES-GCM", length: 256}, false, ["encrypt", "decrypt"]);
}

async function encryptProfile(values, key, salt) {
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const cipher = await crypto.subtle.encrypt({name: "AES-GCM", iv}, key, encoder.encode(JSON.stringify(values)));
    return JSON.stringify({version: 1, salt: base64(salt), iv: base64(iv), ciphertext: base64(new Uint8Array(cipher))});
}

async function decryptProfile(saved, password) {
    if (saved.length > 24_000) throw new Error("Invalid profile");
    const envelope = JSON.parse(saved);
    if (envelope.version !== 1) throw new Error("Invalid profile");
    const salt = bytes(envelope.salt);
    const iv = bytes(envelope.iv);
    if (salt.length !== 16 || iv.length !== 12) throw new Error("Invalid profile");
    const key = await profileKey(password, salt);
    const plain = await crypto.subtle.decrypt({name: "AES-GCM", iv}, key, bytes(envelope.ciphertext));
    const values = JSON.parse(decoder.decode(plain));
    if (!values || typeof values !== "object" || Array.isArray(values)) throw new Error("Invalid profile");
    return {key, salt, values};
}

function renderProfile() {
    const available = Boolean(window.isSecureContext && window.crypto?.subtle);
    let saved = false;
    try {
        saved = getSavedProfile() !== null;
    } catch {
        byId("profile-message").textContent = "This browser is blocking local profile storage.";
        byId("profile-access").hidden = true;
        byId("profile-state").textContent = "Unavailable";
        return;
    }
    byId("profile-unlocked").hidden = !openProfile;
    byId("profile-delete").hidden = !saved;
    byId("profile-access").hidden = Boolean(openProfile) || !available;
    byId("profile-state").textContent = openProfile ? "Unlocked" : saved ? "Locked" : "";
    byId("profile-password").minLength = saved ? 1 : 12;
    byId("profile-password").autocomplete = saved ? "current-password" : "new-password";
    byId("access-action").textContent = saved ? "Unlock profile" : "Create private profile";
    byId("profile-help").textContent = saved ? "" : "Use at least 12 characters.";
    if (!available) {
        byId("profile-message").textContent = "Private profile access requires a secure HTTPS connection.";
    }
}

function profileNotice(text) {
    byId("profile-message").textContent = text;
}

function setBusy(value) {
    profileBusy = value;
    for (const button of byId("profile").querySelectorAll("button")) button.disabled = value;
}

function lockProfile() {
    openProfile = null;
    fillProfile();
    byId("profile-password").value = "";
    byId("new-profile-password").value = "";
    byId("profile-settings").hidden = true;
    byId("profile-settings-toggle").setAttribute("aria-expanded", "false");
    byId("profile-delete").open = false;
    renderProfile();
}

byId("profile-access").addEventListener("submit", async event => {
    event.preventDefault();
    if (profileBusy || !crypto.subtle) return;
    const input = byId("profile-password");
    setBusy(true);
    let saved = null;
    try {
        saved = getSavedProfile();
        if (saved !== null) {
            const {key, salt, values} = await decryptProfile(saved, input.value);
            if (getSavedProfile() !== saved) throw new Error("Profile changed");
            openProfile = {key, salt, saved};
            fillProfile(values);
        } else {
            if (input.value.length < 12) {
                profileNotice("Choose a password of at least 12 characters.");
                return;
            }
            const salt = crypto.getRandomValues(new Uint8Array(16));
            const key = await profileKey(input.value, salt);
            const created = await encryptProfile({}, key, salt);
            if (getSavedProfile() !== null) throw new Error("Profile changed");
            localStorage.setItem(storageKey, created);
            openProfile = {key, salt, saved: created};
            fillProfile();
        }
        profileNotice(saved === null ? "Private profile created on this device." : "Profile unlocked.");
        renderProfile();
    } catch {
        profileNotice(saved === null ? "This device could not create the profile." : "The profile could not be unlocked. Check your password.");
    } finally {
        input.value = "";
        setBusy(false);
    }
});

async function saveProfile(values, key, salt) {
    const encrypted = await encryptProfile(values, key, salt);
    if (!openProfile || getSavedProfile() !== openProfile.saved) throw new Error("Profile changed");
    localStorage.setItem(storageKey, encrypted);
    openProfile = {key, salt, saved: encrypted};
}

profileForm.addEventListener("submit", async event => {
    event.preventDefault();
    if (profileBusy || !openProfile) return;
    setBusy(true);
    try {
        await saveProfile(formValues(), openProfile.key, openProfile.salt);
        profileNotice("Profile saved on this device.");
    } catch {
        profileNotice("The profile could not be saved. Unlock the latest version and try again.");
    } finally {
        setBusy(false);
    }
});

byId("lock-profile").addEventListener("click", () => {
    if (profileBusy) return;
    lockProfile();
    profileNotice("Profile locked.");
});

byId("profile-settings-toggle").addEventListener("click", event => {
    const settings = byId("profile-settings");
    settings.hidden = !settings.hidden;
    event.currentTarget.setAttribute("aria-expanded", String(!settings.hidden));
});

byId("profile-change-password").addEventListener("submit", async event => {
    event.preventDefault();
    if (profileBusy || !openProfile) return;
    const input = byId("new-profile-password");
    if (input.value.length < 12) return;
    setBusy(true);
    try {
        const salt = crypto.getRandomValues(new Uint8Array(16));
        const key = await profileKey(input.value, salt);
        await saveProfile(formValues(), key, salt);
        profileNotice("Password changed and profile saved.");
    } catch {
        profileNotice("The password could not be changed. Unlock the latest profile and try again.");
    } finally {
        input.value = "";
        setBusy(false);
    }
});

byId("confirm-delete").addEventListener("click", () => {
    if (profileBusy) return;
    try {
        localStorage.removeItem(storageKey);
        lockProfile();
        profileNotice("Profile deleted from this browser.");
    } catch {
        profileNotice("The profile could not be deleted.");
    }
});

window.addEventListener("storage", event => {
    if (event.key === storageKey || event.key === null) {
        lockProfile();
        profileNotice("The profile changed in another tab.");
    }
});

renderProfile();
loadPublicConfig();
