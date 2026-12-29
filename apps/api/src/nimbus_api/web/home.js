const panel = document.querySelector("#panel");
const launcher = document.querySelector("#launcher");
const expand = document.querySelector("#expand");
const scrim = document.querySelector("#scrim");
const announcement = document.querySelector("#announcement");
const question = document.querySelector("#question");
const queue = [];
let frame;
let ready = false;

function send(message) {
  if (ready) frame.contentWindow.postMessage(message, location.origin);
  else queue.push(message);
}

window.addEventListener("message", (event) => {
  if (event.origin !== location.origin || !frame || event.source !== frame.contentWindow) return;
  if (event.data?.type !== "ready" || ready) return;
  ready = true;
  for (const message of queue.splice(0)) send(message);
});

function closePanel() {
  panel.classList.remove("expanded");
  expand.setAttribute("aria-pressed", "false");
  expand.textContent = "Expand";
  scrim.hidden = true;
  panel.inert = true;
  panel.classList.remove("open");
  launcher.setAttribute("aria-expanded", "false");
  launcher.setAttribute("aria-label", "Help");
  launcher.replaceChildren(launcherIcon("?"), launcherText("Help"));
  launcher.focus();
}

function syncLauncher() {
  const opened = !panel.inert;
  launcher.setAttribute("aria-expanded", String(opened));
  launcher.setAttribute("aria-label", opened ? "Close help" : "Help");
  launcher.replaceChildren(launcherIcon(opened ? "×" : "?"), launcherText("Help"));
}

function launcherIcon(text) {
  const icon = document.createElement("span");
  icon.setAttribute("aria-hidden", "true");
  icon.textContent = text;
  return icon;
}

function launcherText(text) {
  const label = document.createElement("span");
  label.className = "launcher-label";
  label.textContent = text;
  return label;
}

function onEscape(event) {
  if (event.key === "Escape" && !panel.inert && !event.defaultPrevented) closePanel();
}

function openPanel(message) {
  if (!frame) {
    frame = document.createElement("iframe");
    frame.title = "Nimbus assistant chat";
    frame.src = "/chat?embed=1";
    frame.addEventListener("load", () => frame.contentDocument?.addEventListener("keydown", onEscape));
    panel.append(frame);
  }
  panel.inert = false;
  panel.classList.add("open");
  syncLauncher();
  send({ type: "focus" });
  if (message) send(message);
}

document.addEventListener("keydown", onEscape);
launcher.addEventListener("click", () => panel.inert ? openPanel() : closePanel());
document.querySelector("#close").addEventListener("click", closePanel);
expand.addEventListener("click", () => {
  const expanded = panel.classList.toggle("expanded");
  scrim.hidden = !expanded;
  launcher.hidden = expanded;
  expand.setAttribute("aria-pressed", String(expanded));
  expand.textContent = expanded ? "Restore" : "Expand";
});
scrim.addEventListener("click", () => {
  panel.classList.remove("expanded");
  scrim.hidden = true;
  launcher.hidden = false;
  expand.setAttribute("aria-pressed", "false");
  expand.textContent = "Expand";
});
document.querySelector("#try").addEventListener("click", () => openPanel());
document.querySelector("#sign-in").addEventListener("click", () => openPanel({ type: "open-login" }));
document.querySelector("#ticket").addEventListener("click", () => {
  openPanel({ type: "ask", text: "I need to open a support ticket." });
});
document.querySelector("#ask").addEventListener("submit", (event) => {
  event.preventDefault();
  const text = question.value.trim();
  if (!text) return;
  openPanel({ type: "ask", text });
  question.value = "";
});

const dismissalKey = "nimbus-announce-v1";
try {
  announcement.hidden = localStorage.getItem(dismissalKey) === "dismissed";
} catch {
  announcement.hidden = false;
}
document.querySelector("#dismiss").addEventListener("click", () => {
  announcement.hidden = true;
  try {
    localStorage.setItem(dismissalKey, "dismissed");
  } catch {
    // The announcement stays hidden for this visit when storage is disabled.
  }
});

function promptButton(label, text) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = label;
  button.addEventListener("click", () => openPanel({ type: "ask", text }));
  return button;
}

const suggestions = document.querySelector("#suggestions");
for (const button of suggestions.children) {
  button.addEventListener("click", () => openPanel({ type: "ask", text: button.textContent }));
}

async function loadWorkspace() {
  const response = await fetch("/me", { cache: "no-store" });
  if (!response.ok) return;
  const account = await response.json();
  if (account.product_name) {
    document.querySelector("h1").textContent = `Help for your ${account.product_name} site`;
  }
  if (account.suggestions?.length) {
    suggestions.replaceChildren(...account.suggestions.map((text) => promptButton(text, text)));
  }
  if (account.home_topics?.length) {
    const topics = document.querySelector("#topics");
    for (const { label, starter, description: descriptionText } of account.home_topics) {
      const item = document.createElement("li");
      const button = promptButton(label, starter);
      const title = document.createElement("span");
      title.textContent = label;
      const description = document.createElement("span");
      description.className = "topic-description";
      description.textContent = descriptionText || "";
      button.replaceChildren(title, description);
      item.append(button);
      topics.append(item);
    }
    document.querySelector("#browse").hidden = false;
  }
  document.querySelector("footer").textContent = account.attribution || "";
}

loadWorkspace().catch(() => {});
