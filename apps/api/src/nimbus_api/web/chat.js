import { setupTickets } from "./tickets.js";

const chatForm = document.querySelector("#chat-form");
const question = document.querySelector("#question");
const send = document.querySelector("#send");
const chatStatus = document.querySelector("#chat-status");
const reviewOptIn = document.querySelector("#review-opt-in");
const scope = document.querySelector("#scope");
const accountAction = document.querySelector("#account-action");
const conversation = document.querySelector("#conversation");
const welcome = document.querySelector("#welcome");
const dialog = document.querySelector("#login-dialog");
const loginForm = document.querySelector("#login-form");
const loginStatus = document.querySelector("#login-status");
const submitLogin = document.querySelector("#submit-login");

let token = null;
let pendingAnswer = null;
let pendingLogin = null;
let turnNumber = 0;
let resumeTicket = false;

async function request(path, { body, credential, signal, method, stream = false } = {}) {
  const headers = {};
  if (body) headers["Content-Type"] = "application/json";
  if (credential) headers.Authorization = `Bearer ${credential}`;
  const response = await fetch(path, {
    method: method || (body ? "POST" : "GET"),
    headers,
    body: body ? JSON.stringify(body) : undefined,
    cache: "no-store",
    signal,
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw Object.assign(new Error("Request failed"), {
      status: response.status, retryAfter: Number(response.headers.get("Retry-After")),
      detail: error.detail,
    });
  }
  return stream ? response : response.json();
}

async function readAnswerStream(response, onProgress, onDelta) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  let answer = "";
  let result;
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) {
        if (!result || buffer.trim()) throw new Error("Answer stream ended early");
        return result;
      }
      const lines = (buffer + value).split("\n");
      buffer = lines.pop();
      for (const line of lines) {
        if (!line) continue;
        if (result) throw new Error("Unexpected event after the answer");
        const event = JSON.parse(line);
        switch (event.type) {
          case "progress":
            onProgress(event.stage);
            break;
          case "delta":
            answer += event.text;
            onDelta(answer);
            break;
          case "complete":
            result = { ...event, answer: event.status === "answered" ? answer : event.answer };
            break;
          default:
            throw new Error("Answer stream failed");
        }
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

function updateAccount(credential, persona) {
  ticketFlow.reset();
  pendingAnswer?.abort();
  pendingAnswer = null;
  token = credential;
  scope.textContent = token ? `Signed in · ${persona}` : "Guest · Public docs";
  accountAction.textContent = token ? "Sign out" : "Sign in";
  conversation.replaceChildren();
  question.value = "";
  reviewOptIn.checked = false;
  welcome.hidden = false;
  send.disabled = false;
  chatStatus.textContent = "";
}

function expireSession() {
  updateAccount(null, "guest");
  chatStatus.textContent = "Your session expired. Sign in again to continue.";
}

function openLogin(forTicket = false) {
  resumeTicket = forTicket;
  loginStatus.textContent = "";
  dialog.showModal();
}

const ticketFlow = setupTickets(request, () => token, () => openLogin(true), expireSession);
document.querySelector("#open-ticket").addEventListener("click", () => ticketFlow.open());
request("/v1/trace-review/settings").then(({ capture_enabled }) => {
  document.querySelector("#trace-consent").hidden = !capture_enabled;
}).catch(() => {});

accountAction.addEventListener("click", () => {
  if (token) {
    updateAccount(null, "guest");
    question.focus();
    return;
  }
  openLogin();
});

document.querySelector("#cancel-login").addEventListener("click", () => dialog.close());
dialog.addEventListener("close", () => {
  resumeTicket = false;
  pendingLogin?.abort();
  pendingLogin = null;
  loginForm.reset();
  submitLogin.disabled = false;
});

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (pendingLogin) return;
  const controller = new AbortController();
  pendingLogin = controller;
  submitLogin.disabled = true;
  loginStatus.textContent = "";
  const fields = new FormData(loginForm);
  try {
    const { access_token: credential } = await request("/auth/login", {
      body: { email: fields.get("email"), password: fields.get("password") },
      signal: controller.signal,
    });
    const { persona } = await request("/me", { credential, signal: controller.signal });
    if (pendingLogin !== controller || !dialog.open) return;
    if (!credential || !["R1", "R2"].includes(persona)) throw new Error("Invalid session");
    const resume = resumeTicket;
    updateAccount(credential, persona);
    dialog.close();
    if (resume) ticketFlow.open();
    else question.focus();
  } catch (error) {
    if (pendingLogin !== controller || !dialog.open) return;
    loginStatus.textContent = error.status === 401
      ? "Email or password is incorrect."
      : "Sign-in is unavailable. Try again.";
  } finally {
    if (pendingLogin === controller) {
      pendingLogin = null;
      submitLogin.disabled = false;
    }
  }
});

function turn(label, style) {
  const entry = document.createElement("li");
  entry.className = `turn ${style}`;
  const heading = document.createElement("h2");
  heading.textContent = label;
  const body = document.createElement("p");
  entry.append(heading, body);
  conversation.append(entry);
  return { entry, body };
}

function sourceDetails(source, id) {
  const item = document.createElement("li");
  item.value = source.number;
  item.id = id;
  const details = document.createElement("details");
  const summary = document.createElement("summary");
  summary.textContent = source.heading || source.source_path;
  const excerpt = document.createElement("pre");
  excerpt.className = "source-content";
  excerpt.textContent = source.content;
  details.append(summary, excerpt);
  if (/^https?:\/\//i.test(source.source_url)) {
    const link = document.createElement("a");
    link.className = "source-link";
    link.href = source.source_url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = "Open documentation";
    details.append(link);
  }
  item.append(details);
  return item;
}

function addTicketOffer(entry) {
  if (entry.querySelector(".ticket-offer")) return;
  const button = document.createElement("button");
  button.type = "button";
  button.className = "ticket-offer";
  button.textContent = "Still need help?";
  button.addEventListener("click", () => ticketFlow.open());
  entry.append(button);
}

function addFeedback(entry, answerId) {
  if (!answerId) return;
  const credential = token;
  const group = document.createElement("div");
  group.className = "feedback";
  group.setAttribute("role", "group");
  group.setAttribute("aria-label", "Rate this response");
  const status = document.createElement("span");
  status.setAttribute("role", "status");
  const buttons = ["helpful", "unhelpful"].map((vote) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = vote === "helpful" ? "Helpful" : "Not helpful";
    button.setAttribute("aria-pressed", "false");
    button.addEventListener("click", async () => {
      for (const choice of buttons) choice.disabled = true;
      status.textContent = "Saving…";
      try {
        await request(`/v1/answers/${answerId}/feedback`, {
          method: "PUT", body: { vote }, credential,
        });
        for (const choice of buttons) choice.setAttribute("aria-pressed", String(choice === button));
        status.textContent = "Feedback saved.";
        if (vote === "unhelpful" && entry.isConnected) addTicketOffer(entry);
      } catch (error) {
        if (error.status === 401 && entry.isConnected && token === credential) {
          expireSession();
          return;
        }
        status.textContent = "Feedback couldn’t be saved. Try again.";
      } finally {
        for (const choice of buttons) choice.disabled = false;
      }
    });
    return button;
  });
  group.append(...buttons, status);
  entry.append(group);
}

function showAnswer(result) {
  if (result.status !== "answered") {
    const withheld = result.status === "withheld";
    const { entry, body } = turn(withheld ? "Answer withheld" : "No supported answer", "notice");
    body.textContent = withheld
      ? "Nimbus couldn’t verify the answer’s sources. Try asking a more specific question."
      : result.answer;
    addFeedback(entry, result.answer_id);
    addTicketOffer(entry);
    return;
  }

  const { entry, body } = turn("Nimbus", "answer");
  const prefix = `source-${++turnNumber}-`;
  const sources = new Map(result.sources.map((source) => [source.number, source]));
  const used = new Map();
  const references = /```[^]*?(?:```|$)|`[^`\n]*`|(?<![\w\\])\[(\d+)\](?!\()/g;
  let offset = 0;
  for (const match of result.answer.matchAll(references)) {
    body.append(result.answer.slice(offset, match.index));
    offset = match.index + match[0].length;
    const number = Number(match[1]);
    if (!sources.has(number)) {
      body.append(match[0]);
      continue;
    }
    const id = prefix + number;
    if (!used.has(number)) used.set(number, sourceDetails(sources.get(number), id));
    const citation = document.createElement("a");
    citation.className = "citation";
    citation.href = `#${id}`;
    citation.textContent = match[0];
    citation.setAttribute("aria-label", `Source ${number}`);
    citation.addEventListener("click", () => { used.get(number).firstElementChild.open = true; });
    body.append(citation);
  }
  body.append(result.answer.slice(offset));
  if (used.size) {
    const section = document.createElement("section");
    section.className = "sources";
    const title = document.createElement("h3");
    title.textContent = "Sources";
    const list = document.createElement("ol");
    for (const number of [...used.keys()].sort((a, b) => a - b)) list.append(used.get(number));
    section.append(title, list);
    entry.append(section);
  }
  addFeedback(entry, result.answer_id);
}

chatForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (pendingAnswer) return;
  const query = question.value.trim();
  if (query.length < 3) {
    chatStatus.textContent = "Enter at least three characters.";
    return;
  }
  const ticketRequest = /^(?:(?:please|can (?:i|you)|could (?:i|you)|i (?:want|need) to)\s+)*(?:open|create|file|submit|raise)\s+(?:(?:a|an|new|support)\s+)*(?:ticket|support case)\b/i;
  if (ticketRequest.test(query)) {
    question.value = "";
    ticketFlow.open(query);
    return;
  }
  const controller = new AbortController();
  pendingAnswer = controller;
  send.disabled = true;
  welcome.hidden = true;
  turn("You", "question").body.textContent = query;
  const review = reviewOptIn.checked;
  reviewOptIn.checked = false;
  question.value = "";
  chatStatus.textContent = "Finding an answer…";
  let preview;
  try {
    const response = await request("/v1/answers/stream", {
      body: review ? { query, review_opt_in: true } : { query },
      credential: token,
      signal: controller.signal,
      stream: true,
    });
    const result = await readAnswerStream(response, (stage) => {
      if (pendingAnswer !== controller) return;
      chatStatus.textContent = stage === "checking" ? "Checking the answer and sources…" : "Finding sources…";
    }, (text) => {
      if (pendingAnswer !== controller) return;
      preview ??= turn("Nimbus", "answer");
      preview.body.textContent = text;
    });
    if (pendingAnswer !== controller) return;
    preview?.entry.remove();
    showAnswer(result);
    chatStatus.textContent = "";
    conversation.lastElementChild.scrollIntoView({ block: "nearest" });
  } catch (error) {
    if (pendingAnswer !== controller) return;
    if (error.status === 401) {
      expireSession();
      return;
    }
    if (error.status === 429) {
      const seconds = Math.max(1, error.retryAfter || 1);
      chatStatus.textContent = `Question limit reached. Try again in ${seconds} seconds.`;
    } else {
      chatStatus.textContent = error.status === 422
        ? "Nimbus couldn’t accept that question. Try rephrasing it."
        : "Nimbus couldn’t load an answer. Try again.";
    }
    question.value = query;
  } finally {
    preview?.entry.remove();
    if (pendingAnswer === controller) {
      pendingAnswer = null;
      send.disabled = false;
    }
  }
});

for (const button of document.querySelectorAll(".suggestions button")) {
  button.addEventListener("click", () => {
    question.value = button.textContent.trim();
    question.focus();
  });
}
