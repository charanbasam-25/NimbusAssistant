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
const welcomeTitle = document.querySelector("#welcome-title");
const suggestions = document.querySelector(".suggestions");
const dialog = document.querySelector("#login-dialog");
const loginForm = document.querySelector("#login-form");
const loginStatus = document.querySelector("#login-status");
const submitLogin = document.querySelector("#submit-login");

let token = null;
let answerFlow = null;
let productName = null;
let guestAccount = null;
let threadId = null;
let pendingActions = null;
let pendingAnswer = null;
let pendingLogin = null;
let turnNumber = 0;
let resumeTicket = null;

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
    const error = response.headers.get("Content-Type")?.includes("application/x-ndjson")
      ? await response.text().then((text) => JSON.parse(text.split("\n")[0])).catch(() => ({}))
      : await response.json().catch(() => ({}));
    throw Object.assign(new Error("Request failed"), {
      status: response.status, retryAfter: Number(response.headers.get("Retry-After")),
      detail: error.detail, code: error.code,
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

function usesChat() {
  return Boolean(token) && answerFlow === "agentic";
}

function showWorkspace(account) {
  productName = account.product_name || null;
  welcomeTitle.textContent = productName ? `Ask about your ${productName} site` : "How can we help?";
  const prompts = account.suggestions ?? [];
  suggestions.hidden = prompts.length === 0;
  suggestions.replaceChildren(...prompts.map((prompt) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = prompt;
    return button;
  }));
}

function updateAccount(credential, account) {
  ticketFlow.reset();
  pendingAnswer?.abort();
  pendingAnswer = null;
  token = credential;
  answerFlow = account?.answer_flow;
  threadId = null;
  pendingActions = null;
  showWorkspace(account ?? {});
  scope.textContent = token ? `${productName} workspace` : "Public help articles";
  accountAction.textContent = token ? "Sign out" : "Sign in";
  conversation.replaceChildren();
  question.value = "";
  reviewOptIn.checked = false;
  welcome.hidden = false;
  send.disabled = false;
  chatStatus.textContent = "";
}

async function loadGuestAccount() {
  const account = await request("/me");
  if (account.persona !== "guest" || guestAccount) return;
  guestAccount = account;
  if (!token) showWorkspace(account);
}

function returnToGuest() {
  updateAccount(null, guestAccount);
  if (!guestAccount) loadGuestAccount().catch(() => {});
}

function expireSession() {
  returnToGuest();
  chatStatus.textContent = "Your session expired. Sign in again to continue.";
}

function openLogin(ticketText = null) {
  resumeTicket = ticketText;
  loginStatus.textContent = "";
  dialog.showModal();
}

const ticketFlow = setupTickets(request, () => token, openLogin, expireSession);

const embedded = new URLSearchParams(location.search).get("embed") === "1" && window.parent !== window;
if (embedded) {
  document.body.classList.add("embed");
  document.body.prepend(document.querySelector(".account"));
  window.addEventListener("message", (event) => {
    if (event.origin !== location.origin || event.source !== window.parent) return;
    const { type, text } = event.data ?? {};
    if (type === "focus") question.focus();
    if (type === "open-login" && !token && !dialog.open) openLogin();
    if (type === "ask" && typeof text === "string" && text.length <= 1000 && text.trim()) {
      submitQuestion(text.trim());
    }
  });
}

loadGuestAccount().catch(() => {}).finally(() => {
  if (embedded) window.parent.postMessage({ type: "ready" }, location.origin);
});

function openTicket(issue = "") {
  if (usesChat()) submitQuestion(issue || "I need to open a support ticket.");
  else ticketFlow.open(issue);
}

document.querySelector("#open-ticket").addEventListener("click", () => openTicket());
request("/v1/trace-review/settings").then(({ capture_enabled }) => {
  document.querySelector("#trace-consent").hidden = !capture_enabled;
}).catch(() => {});

accountAction.addEventListener("click", () => {
  if (token) {
    returnToGuest();
    question.focus();
    return;
  }
  openLogin();
});

document.querySelector("#cancel-login").addEventListener("click", () => dialog.close());
dialog.addEventListener("close", () => {
  resumeTicket = null;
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
    const account = await request("/me", { credential, signal: controller.signal });
    if (pendingLogin !== controller || !dialog.open) return;
    if (!credential || !["R1", "R2"].includes(account.persona)) throw new Error("Invalid session");
    const resume = resumeTicket;
    updateAccount(credential, account);
    dialog.close();
    if (resume !== null) openTicket(resume);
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

function loadingTurn() {
  const response = turn("Nimbus", "answer");
  const steps = document.createElement("ol");
  steps.className = "steps";
  const skeleton = document.createElement("div");
  skeleton.className = "skeleton";
  skeleton.setAttribute("aria-hidden", "true");
  for (const [name, count] of [["lines", 3], ["rail", 2]]) {
    const group = document.createElement("div");
    group.className = `skeleton-${name}`;
    for (let i = 0; i < count; i++) group.append(document.createElement("span"));
    skeleton.append(group);
  }
  response.entry.append(steps, skeleton);
  return { ...response, steps, skeleton };
}

function fadeSkeleton(skeleton) {
  if (skeleton.classList.contains("leaving")) return;
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
    skeleton.remove();
    return;
  }
  skeleton.addEventListener("animationend", () => skeleton.remove(), { once: true });
  skeleton.classList.add("leaving");
}

function sourceDetails(source, id) {
  const item = document.createElement("li");
  item.value = source.number;
  item.id = id;
  item.tabIndex = -1;
  const label = document.createElement("div");
  label.className = "source-label";
  const number = document.createElement("span");
  number.textContent = `[${source.number}]`;
  const title = document.createElement("span");
  title.textContent = source.title || source.heading || source.source_path || "Source";
  const context = document.createElement("span");
  context.className = "source-context";
  context.textContent = source.heading || source.source_path || "";
  if (source.content?.trimStart().startsWith(context.textContent)) context.hidden = true;
  label.append(number, title, context);
  item.append(label);
  const details = document.createElement("details");
  const summary = document.createElement("summary");
  const chip = document.createElement("span");
  chip.textContent = title.textContent;
  summary.append(number.cloneNode(true), chip);
  details.append(summary);
  if (source.content) {
    const preview = document.createElement("span");
    preview.className = "source-preview";
    preview.textContent = source.content;
    summary.append(preview);
    const excerpt = document.createElement("pre");
    excerpt.className = "source-content";
    excerpt.textContent = source.content;
    details.append(excerpt);
  }
  item.append(details);
  const url = source.source_url || source.url;
  if (/^https?:\/\//i.test(url)) {
    const link = document.createElement("a");
    link.className = "source-link";
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.setAttribute("aria-label", "Open article (opens in a new tab)");
    const article = document.createElement("span");
    article.textContent = "Open article";
    const documentation = document.createElement("span");
    documentation.textContent = "Open documentation";
    link.append(article, documentation);
    item.append(link);
  }
  return item;
}

function connectSource(note, citations) {
  const linked = [note, ...citations];
  const highlight = () => {
    const active = linked.some((element) => element.matches(":hover, :focus-within"));
    for (const element of linked) element.classList.toggle("highlight", active);
  };
  for (const element of linked) {
    for (const event of ["pointerenter", "pointerleave", "focusin", "focusout"]) {
      element.addEventListener(event, highlight);
    }
  }
  for (const citation of citations) {
    citation.addEventListener("click", (event) => {
      if (getComputedStyle(note.closest("aside")).position !== "sticky") {
        note.querySelector("details").open = true;
        return;
      }
      event.preventDefault();
      note.focus({ preventScroll: true });
      note.scrollIntoView({ block: "nearest" });
    });
  }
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

const withheldMessage = "Nimbus couldn’t verify the answer’s sources. Try asking a more specific question.";

function codeBlock(text) {
  const block = document.createElement("div");
  block.className = "code-block";
  const pre = document.createElement("pre");
  const code = document.createElement("code");
  code.textContent = text;
  pre.append(code);
  const copy = document.createElement("button");
  copy.type = "button";
  copy.textContent = "Copy";
  copy.setAttribute("aria-live", "polite");
  let reset;
  copy.addEventListener("click", async () => {
    clearTimeout(reset);
    try {
      await navigator.clipboard.writeText(text);
      copy.textContent = "Copied";
    } catch {
      copy.textContent = "Copy failed";
    }
    reset = setTimeout(() => { copy.textContent = "Copy"; }, 1500);
  });
  block.append(copy, pre);
  return block;
}

function renderAnswer(text, sources, prefix) {
  const body = document.createElement("div");
  body.className = "answer-body";
  const used = new Map();

  function inline(parent, content) {
    const tokens = /`([^`\n]+)`|\*\*((?:`[^`\n]*`|[^`\n])+?)\*\*|!?\[(?:[^\[\]\n]|\[[^\[\]\n]*\])*\]\([^\n)]*\)|<[^>\n]*>|(?<![\w\\])\[(\d+)\](?!\()/g;
    let offset = 0;
    for (const match of content.matchAll(tokens)) {
      parent.append(content.slice(offset, match.index));
      offset = match.index + match[0].length;
      const number = Number(match[3]);
      if (match[1] !== undefined) {
        const code = document.createElement("code");
        code.textContent = match[1];
        parent.append(code);
      } else if (match[2] !== undefined) {
        const strong = document.createElement("strong");
        inline(strong, match[2]);
        parent.append(strong);
      } else if (sources.has(number)) {
        const citation = document.createElement("a");
        citation.className = "citation";
        citation.href = `#${prefix}${number}`;
        citation.textContent = match[0];
        citation.setAttribute("aria-label", `Source ${number}`);
        if (!used.has(number)) used.set(number, []);
        used.get(number).push(citation);
        parent.append(citation);
      } else {
        parent.append(match[0]);
      }
    }
    parent.append(content.slice(offset));
  }

  const lines = text.replace(/\r\n?/g, "\n").split("\n");
  let paragraph = [];
  let list = null;
  function flushParagraph() {
    if (!paragraph.length) return;
    const p = document.createElement("p");
    inline(p, paragraph.join("\n"));
    body.append(p);
    paragraph = [];
  }
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const item = line.match(/^\s*(?:[-*]|(\d+)\.)\s+(.+)$/);
    if (item) {
      flushParagraph();
      const type = item[1] ? "ol" : "ul";
      if (list?.localName !== type) {
        list = document.createElement(type);
        if (item[1]) list.start = Number(item[1]);
        body.append(list);
      }
      const li = document.createElement("li");
      inline(li, item[2]);
      list.append(li);
      continue;
    }
    list = null;
    const heading = line.match(/^#{1,3}\s+(.+)$/);
    if (!line.trim() || heading || /^\s*```[\w.+-]*\s*$/.test(line)) {
      flushParagraph();
      if (heading) {
        const label = document.createElement("h3");
        inline(label, heading[1]);
        body.append(label);
      } else if (line.trim()) {
        const start = ++i;
        while (i < lines.length && !/^\s*```\s*$/.test(lines[i])) i++;
        body.append(codeBlock(lines.slice(start, i).join("\n")));
      }
    } else {
      paragraph.push(line);
    }
  }
  flushParagraph();
  return { body, used };
}

function showAnswer(result, responseTurn) {
  if (result.status !== "answered") {
    const withheld = result.status === "withheld";
    const { entry, body } = responseTurn ?? turn("Nimbus", "answer");
    entry.className = "turn notice";
    entry.querySelector("h2").textContent = withheld ? "Answer withheld" : "No supported answer";
    body.textContent = withheld
      ? withheldMessage
      : result.answer;
    addFeedback(entry, result.answer_id);
    addTicketOffer(entry);
    return 0;
  }

  const { entry, body } = responseTurn ?? turn("Nimbus", "answer");
  const prefix = `source-${++turnNumber}-`;
  const sources = new Map(result.sources.map((source) => [source.number, source]));
  const formatted = renderAnswer(result.answer, sources, prefix);
  body.replaceWith(formatted.body);
  const { used } = formatted;
  if (used.size) {
    const section = document.createElement("aside");
    section.className = "sources source-rail";
    section.setAttribute("aria-label", "Sources for this answer");
    const title = document.createElement("h3");
    title.textContent = "Sources";
    const list = document.createElement("ol");
    for (const number of [...used.keys()].sort((a, b) => a - b)) {
      const note = sourceDetails(sources.get(number), prefix + number);
      connectSource(note, used.get(number));
      list.append(note);
    }
    section.append(title, list);
    entry.append(section);
  }
  addFeedback(entry, result.answer_id);
  return used.size;
}

const stepLabels = {
  gate: "Checking your question",
  checking: "Checking the answer",
  router: "Understanding your question",
  answer: "Finding sources",
  research: "Researching further",
  ticket: "Preparing your ticket",
  approval: "Waiting for your approval",
};

async function readChatStream(response, onStep) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  let answer;
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) throw new Error("Chat stream ended early");
      const lines = (buffer + value).split("\n");
      buffer = lines.pop();
      for (const line of lines) {
        if (!line.trim()) continue;
        const event = JSON.parse(line);
        switch (event.type) {
          case "step":
            onStep(event);
            break;
          case "tool":
            break;
          case "answer":
            answer = event;
            break;
          case "error":
            throw Object.assign(new Error("Chat failed"), {
              status: event.status,
              code: event.code,
              retryAfter: event.retry_after ?? Number(response.headers.get("Retry-After")),
            });
          case "done":
            if (!answer) throw new Error("Missing chat answer");
            return answer;
          default:
            throw new Error("Unknown chat event");
        }
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

function updateStep(steps, { name, state }) {
  if (!Object.hasOwn(stepLabels, name)) return;
  let item = steps.querySelector(`[data-step="${name}"][data-state="active"]`);
  if (state === "start" || !item) {
    item = document.createElement("li");
    item.dataset.step = name;
    item.textContent = stepLabels[name];
    steps.append(item);
  }
  item.dataset.state = state === "start" ? "active" : "done";
}

function showReceipt(steps, sourceCount, started) {
  const receipt = document.createElement("details");
  receipt.className = "receipt";
  const summary = document.createElement("summary");
  const elapsed = ((performance.now() - started) / 1000).toFixed(1);
  const noun = sourceCount === 1 ? "source" : "sources";
  const label = sourceCount ? `Checked against ${sourceCount} ${noun}` : "Finished";
  summary.textContent = `${label} in ${elapsed} s`;
  for (const step of steps.children) step.dataset.state = "done";
  steps.replaceWith(receipt);
  receipt.append(summary, steps);
}

function approvalCard(pending) {
  const card = document.createElement("section");
  card.className = "approval";
  const heading = document.createElement("h3");
  heading.textContent = "Review your ticket";
  const details = document.createElement("dl");
  const { subject, description, ...remaining } = pending.fields ?? {};
  const fields = [
    ["Topic", pending.topic],
    ["Subject", subject ?? pending.ticket?.subject],
    ["Description", description],
    ...Object.entries(remaining),
    ["Comment", pending.comment],
  ];
  for (const [label, value] of fields) {
    if (value == null) continue;
    const term = document.createElement("dt");
    term.textContent = label.replaceAll("_", " ").replace(/^./, (letter) => letter.toUpperCase());
    const description = document.createElement("dd");
    description.textContent = value;
    details.append(term, description);
  }
  card.append(heading, details);
  return card;
}

function showPending({ entry, body }, pending) {
  if (!pending || pendingActions?.isConnected) return;
  const offer = pending.kind === "ticket_offer";
  if (!offer && pending.kind !== "approval") return;
  const submit = !offer && (!pending.action || pending.action === "submit_ticket");
  if (!offer) {
    body.textContent = submit ? "Check the details, then submit your ticket." : "Check the details, then confirm.";
  }
  const card = offer ? document.createElement("div") : approvalCard(pending);
  const actionName = pending.action === "close_my_ticket" ? "Close ticket" : "Add comment";
  const actions = document.createElement("div");
  actions.className = "chat-actions";
  actions.dataset.kind = pending.kind;
  pendingActions = actions;
  const labels = offer ? ["Open a ticket", "No thanks"]
    : submit ? ["Submit ticket", "Don't submit"] : [actionName, "Cancel"];
  const decisions = offer
    ? [{ accept: true }, { accept: false }]
    : [{ approved: true, revision: pending.revision }, { approved: false }];
  const buttons = labels.map((label, index) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    if (index === 0) button.className = "ticket-primary";
    button.addEventListener("click", async () => {
      if (pendingAnswer || button.disabled) return;
      for (const choice of buttons) choice.disabled = true;
      const decision = decisions[index];
      const path = `/v1/chat/${encodeURIComponent(threadId)}/resume/stream`;
      const result = await chatTurn(path, { decision }, actions);
      if (!result) return;
      if (submit && decision.approved && ["approved", "already_approved"].includes(result.status)) {
        actions.classList.remove("chat-actions");
        actions.textContent = result.ticket_id ? `Ticket submitted (${result.ticket_id})` : "Ticket submitted";
      } else {
        actions.remove();
      }
    });
    return button;
  });
  actions.append(...buttons);
  card.append(actions);
  entry.append(card);
}

function clearPending() {
  pendingActions?.parentElement.remove();
  pendingActions = null;
}

function restorePending(pending) {
  if (!pending || pendingActions?.isConnected) return;
  const responseTurn = turn("Nimbus", "answer");
  responseTurn.body.textContent = pending.offer ?? "";
  showPending(responseTurn, pending);
}

async function recoverThread(controller) {
  chatStatus.textContent = "Still working on your last message…";
  if (!threadId) return;
  const path = `/v1/chat/${encodeURIComponent(threadId)}`;
  const timeout = AbortSignal.timeout(30000);
  const signal = AbortSignal.any([controller.signal, timeout]);
  while (!signal.aborted) {
    await new Promise((resolve) => setTimeout(resolve, 2000));
    if (signal.aborted) return;
    const state = await request(path, { credential: token, signal });
    if (signal.aborted || state.in_progress) continue;
    chatStatus.textContent = "";
    clearPending();
    if (state.pending) {
      restorePending(state.pending);
    } else {
      const last = state.history.findLast((item) => item.role === "assistant");
      if (last) turn("Nimbus", "answer").body.textContent = last.content;
    }
    return;
  }
}

function showError(error, chat = false) {
  if (error.status === 401) {
    expireSession();
  } else if (error.status === 429) {
    const seconds = Math.max(1, error.retryAfter || 1);
    chatStatus.textContent = `Question limit reached. Try again in ${seconds} seconds.`;
  } else if (chat && error.status === 404) {
    threadId = null;
    chatStatus.textContent = "That conversation has ended. Ask again.";
  } else {
    chatStatus.textContent = !chat && error.status === 422
      ? "Nimbus couldn’t accept that question. Try rephrasing it."
      : "Nimbus couldn’t load an answer. Try again.";
  }
}

function beginTurn() {
  pendingAnswer = new AbortController();
  send.disabled = true;
  welcome.hidden = true;
  chatStatus.textContent = "Finding an answer…";
  return pendingAnswer;
}

function finishTurn(controller) {
  if (pendingAnswer !== controller) return;
  pendingAnswer = null;
  send.disabled = false;
  conversation.lastElementChild?.scrollIntoView({ block: "nearest" });
}

async function chatTurn(path, payload, actions = pendingActions, silent = false) {
  const controller = beginTurn();
  const started = performance.now();
  const responseTurn = silent ? null : loadingTurn();
  try {
    const response = await request(path, {
      body: payload, credential: token, signal: controller.signal, stream: true,
    });
    const result = await readChatStream(response, (event) => {
      if (responseTurn) updateStep(responseTurn.steps, event);
    });
    if (pendingAnswer !== controller) return;
    threadId = result.thread_id;
    if (silent) {
      clearPending();
      return result;
    }
    if (payload.message) actions?.remove();
    pendingActions = null;
    let citedCount = 0;
    if (result.status === "answered") {
      citedCount = showAnswer(result, responseTurn);
    } else {
      responseTurn.body.textContent = result.answer || (result.status === "withheld" ? withheldMessage : "");
    }
    fadeSkeleton(responseTurn.skeleton);
    showReceipt(responseTurn.steps, citedCount, started);
    showPending(responseTurn, result.pending);
    chatStatus.textContent = "";
    return result;
  } catch (error) {
    responseTurn?.entry.remove();
    if (pendingAnswer !== controller) return;
    if (actions) {
      for (const button of actions.querySelectorAll("button")) button.disabled = false;
    }
    if (error.status === 409) {
      if (payload.message) {
        conversation.lastElementChild?.remove();
        question.value = payload.message;
      }
      try {
        if (error.code === "busy") {
          await recoverThread(controller);
          return;
        }
        if (error.code === "pending") {
          const state = await request(`/v1/chat/${encodeURIComponent(threadId)}`, {
            credential: token, signal: controller.signal,
          });
          if (pendingAnswer !== controller) return;
          restorePending(state.pending);
          chatStatus.textContent = "Finish the step above first.";
          return;
        }
        if (error.code === "no_pending") {
          clearPending();
          chatStatus.textContent = "That step already finished.";
          return;
        }
      } catch (pollError) {
        if (pendingAnswer !== controller || pollError.name === "TimeoutError") return;
        error = pollError;
      }
    }
    if (error.status === 404) {
      clearPending();
    }
    showError(error, true);
    if (payload.message && pendingAnswer === controller) question.value = payload.message;
  } finally {
    finishTurn(controller);
  }
}

chatForm.addEventListener("submit", (event) => {
  event.preventDefault();
  submitQuestion(question.value.trim());
});

question.addEventListener("keydown", (event) => {
  if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
  event.preventDefault();
  if (!pendingAnswer) chatForm.requestSubmit();
});

async function submitQuestion(query) {
  if (pendingAnswer) return;
  if (query.length < (usesChat() ? 1 : 3)) {
    chatStatus.textContent = usesChat() ? "Enter a message." : "Enter at least three characters.";
    return;
  }
  const ticketRequest = /^(?:(?:please|can (?:i|you)|could (?:i|you)|i (?:want|need) to)\s+)*(?:open|create|file|submit|raise)\s+(?:(?:a|an|new|support)\s+)*(?:ticket|support case)\b/i;
  if (!usesChat() && ticketRequest.test(query)) {
    question.value = "";
    ticketFlow.open(query);
    return;
  }
  if (usesChat() && pendingActions?.dataset.kind === "approval") {
    chatStatus.textContent = "Submit or cancel the ticket above first.";
    return;
  }
  if (usesChat() && pendingActions?.dataset.kind === "ticket_offer") {
    const path = `/v1/chat/${encodeURIComponent(threadId)}/resume/stream`;
    const declined = await chatTurn(path, { decision: { accept: false } }, pendingActions, true);
    if (!declined) return;
  }
  turn("You", "question").body.textContent = query;
  const review = reviewOptIn.checked;
  reviewOptIn.checked = false;
  question.value = "";
  if (usesChat()) {
    await chatTurn("/v1/chat/stream", { message: query, thread_id: threadId });
    return;
  }
  const controller = beginTurn();
  const preview = loadingTurn();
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
      preview.steps.replaceChildren();
      updateStep(preview.steps, { name: stage === "checking" ? "checking" : "answer", state: "start" });
    }, (text) => {
      if (pendingAnswer !== controller) return;
      preview.steps.remove();
      fadeSkeleton(preview.skeleton);
      preview.body.textContent = text;
    });
    if (pendingAnswer !== controller) return;
    preview.steps.remove();
    fadeSkeleton(preview.skeleton);
    preview.body.replaceChildren();
    showAnswer(result, preview);
    chatStatus.textContent = "";
  } catch (error) {
    preview.entry.remove();
    if (pendingAnswer !== controller) return;
    showError(error);
    if (pendingAnswer === controller) question.value = query;
  } finally {
    finishTurn(controller);
  }
}

suggestions.addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  question.value = button.textContent.trim();
  question.focus();
});
