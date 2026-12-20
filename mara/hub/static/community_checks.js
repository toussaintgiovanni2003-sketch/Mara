(() => {
  const byId = id => document.getElementById(id);
  const checks = [
    {
      id: "rain", title: "Rain and drainage", topic: "drainage", report: "Report a clogged drain",
      question: "A drain along your usual route is clear. What should you do?",
      answers: ["Complete the check without sending a report.", "Send a blocked-drain report anyway."],
      correct: 0, explanation: "A clear drain is a completed check. Send a report when you observe a problem.",
    },
    {
      id: "heat", title: "Extreme heat", topic: "heat_impact", report: "Report a heat impact",
      question: "What can help you plan for an especially hot day from home?",
      answers: ["Use yesterday’s temperature as today’s forecast.", "Check official weather updates and plan for shade and water."],
      correct: 1, explanation: "The latest official updates help you plan for the day ahead.",
    },
    {
      id: "waste", title: "Waste pollution", topic: "waste_dumping", report: "Report waste dumping",
      question: "You can see dumped waste from a safe public place. What is useful to report?",
      answers: ["The issue you can see and its general area.", "Who you think left the waste there."],
      correct: 0, explanation: "Report the visible issue and area. Leave the waste undisturbed.",
    },
  ];
  const key = "mara.community-checks.v1";
  const activity = byId("check-activity");
  const choices = byId("check-choices");
  const feedback = byId("check-feedback");
  const next = byId("check-next");
  let active = null;
  let completed = new Set();
  try {
    const saved = JSON.parse(localStorage.getItem(key) || "[]");
    if (Array.isArray(saved)) completed = new Set(checks.filter(check => saved.includes(check.id)).map(check => check.id));
  } catch {
    // Progress can still be used for this visit if browser storage is unavailable.
  }

  function showProgress() {
    byId("checks-progress").textContent = `${completed.size} of ${checks.length} complete`;
    for (const button of choices.querySelectorAll("button")) {
      button.setAttribute("aria-pressed", String(button.dataset.check === active?.id));
      button.querySelector("small").textContent = completed.has(button.dataset.check) ? "Done" : "";
    }
  }

  function open(check) {
    active = check;
    byId("check-question").textContent = check.question;
    byId("check-answers").replaceChildren(...check.answers.map((answer, index) => {
      const label = document.createElement("label");
      const field = document.createElement("input");
      field.type = "radio";
      field.name = "answer";
      field.value = String(index);
      field.required = true;
      label.append(field, answer);
      return label;
    }));
    byId("check-report").textContent = check.report;
    feedback.textContent = "";
    next.hidden = true;
    byId("check-answer").hidden = false;
    byId("check-finish").hidden = completed.has(check.id);
    activity.hidden = false;
    showProgress();
    byId("check-question").focus();
  }

  for (const check of checks) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "button outline check-choice";
    button.dataset.check = check.id;
    button.setAttribute("aria-controls", "check-activity");
    const status = document.createElement("small");
    button.append(check.title, status);
    button.addEventListener("click", () => open(check));
    choices.append(button);
  }

  activity.addEventListener("submit", event => {
    event.preventDefault();
    if (new FormData(activity).get("answer") !== String(active.correct)) {
      feedback.textContent = "Try another answer.";
      return;
    }
    feedback.textContent = active.explanation;
    byId("check-answer").hidden = true;
    next.hidden = false;
    (completed.has(active.id) ? byId("check-report") : byId("check-finish")).focus();
  });

  byId("check-finish").addEventListener("click", () => {
    completed.add(active.id);
    try {
      localStorage.setItem(key, JSON.stringify([...completed]));
    } catch {
      // This visit's progress is held in memory.
    }
    showProgress();
    byId("check-finish").hidden = true;
    feedback.textContent = "Check complete. You can report an issue if you observed one.";
    byId("check-report").focus();
  });

  byId("check-report").addEventListener("click", () => {
    const issue = byId("resident-topic");
    if ([...issue.options].some(option => option.value === active.topic)) {
      issue.value = active.topic;
      issue.dispatchEvent(new Event("change"));
    }
    location.hash = "vulnerability";
    byId("vulnerability").focus();
  });

  showProgress();
})();
