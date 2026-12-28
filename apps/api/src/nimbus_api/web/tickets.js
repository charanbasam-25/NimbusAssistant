"use strict";

function labelFor(name) {
  return name.replaceAll("_", " ").replace(/^./, (letter) => letter.toUpperCase());
}

function button(label, action, primary = false) {
  const element = document.createElement("button");
  element.type = "button";
  element.className = primary ? "ticket-primary" : "ticket-secondary";
  element.textContent = label;
  if (action) element.addEventListener("click", action);
  return element;
}

function details(values) {
  const list = document.createElement("dl");
  list.className = "ticket-details";
  for (const [key, value] of Object.entries(values)) {
    const label = document.createElement("dt");
    label.textContent = labelFor(key);
    const entry = document.createElement("dd");
    entry.textContent = value;
    list.append(label, entry);
  }
  return list;
}

export function setupTickets(request, getCredential, signIn, expireSession) {
  const dialog = document.querySelector("#ticket-dialog");
  const title = document.querySelector("#ticket-title");
  const content = document.querySelector("#ticket-content");
  const status = document.querySelector("#ticket-status");
  const close = document.querySelector("#close-ticket");
  let active = null;

  function reset() {
    active?.controller.abort();
    active = null;
    if (dialog.open) dialog.close();
    content.replaceChildren();
    status.textContent = "";
    close.disabled = false;
  }

  close.addEventListener("click", reset);
  dialog.addEventListener("cancel", (event) => {
    event.preventDefault();
    if (!active?.busy) reset();
  });

  function show(heading, ...children) {
    title.textContent = heading;
    content.replaceChildren(...children);
    status.textContent = "";
    title.focus();
  }

  async function run(operation) {
    const flow = active;
    if (!flow || flow.busy) return;
    flow.busy = true;
    close.disabled = true;
    content.inert = true;
    status.textContent = "Working…";
    try {
      await operation(async (path, options = {}) => {
        const result = await request(path, {
          ...options, credential: flow.credential, signal: flow.controller.signal,
        });
        if (active !== flow) throw new DOMException("Ticket flow closed", "AbortError");
        return result;
      }, flow);
    } catch (error) {
      if (active !== flow) return;
      if (error.status === 401) {
        expireSession();
      } else if (error.status === 409 || error.status === 404) {
        status.textContent = "This draft changed or expired. Start a new draft to continue.";
        if (flow.schema) {
          const restart = button("Start a new draft", () => {
            flow.draft = null;
            showForm(flow);
          });
          content.append(restart);
        }
      } else {
        status.textContent = error.status === 422 && typeof error.detail === "string"
          ? error.detail
          : "Nimbus couldn’t complete that step. Try again.";
      }
    } finally {
      if (active === flow) {
        flow.busy = false;
        close.disabled = false;
        content.inert = false;
        if (!dialog.contains(document.activeElement)) title.focus();
      }
    }
  }

  function showTopics(flow, expanded = false) {
    const topics = document.createElement("div");
    topics.className = "ticket-topics";
    const visible = expanded ? flow.topics : flow.topics.slice(0, 3);
    for (const topic of visible.filter((item) => item.id !== "other")) {
      topics.append(topicButton(topic));
    }
    if (!expanded) {
      topics.append(button("None of these", () => showTopics(flow, true)));
    }
    const other = flow.topics.find((topic) => topic.id === "other");
    if (other) topics.append(topicButton(other));
    show("What do you need help with?", button("Describe my issue", () => showAssist(flow), true), topics);
  }

  function showAssist(flow, issue = "") {
    const form = document.createElement("form");
    const label = document.createElement("label");
    label.textContent = "Describe what you need help with. Don’t include passwords, keys or card numbers.";
    const input = document.createElement("textarea");
    input.required = true;
    input.minLength = 3;
    input.maxLength = 2000;
    input.rows = 4;
    input.value = issue;
    label.append(input);
    const actions = document.createElement("div");
    actions.className = "ticket-actions";
    const suggest = button("Find a topic", null, true);
    suggest.type = "submit";
    actions.append(button("Choose a topic myself", () => showTopics(flow, true)), suggest);
    form.append(label, actions);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      run(async (api) => {
        const { draft, reply } = await api("/tickets/assist", { body: { message: input.value } });
        if (!draft) {
          showTopics(flow, true);
          status.textContent = [reply, "Nimbus couldn’t pick a topic. Choose one to continue."].filter(Boolean).join(" ");
          return;
        }
        flow.schema = await api(`/tickets/topics/${encodeURIComponent(draft.topic_id)}`);
        flow.draft = draft;
        showFollowUp(flow);
        if (reply) status.textContent = reply;
      });
    });
    show("Describe your issue", form);
  }

  function showFollowUp(flow) {
    const question = flow.draft.next_question;
    if (!question) {
      showForm(flow);
      return;
    }
    const field = flow.schema.fields.find((item) => item.name === question.field);
    const form = document.createElement("form");
    const label = document.createElement("label");
    label.textContent = question.text;
    const input = document.createElement(field.type === "text" ? "input" : field.type);
    input.required = true;
    if (field.max_length) input.maxLength = field.max_length;
    if (field.type === "select") {
      input.append(new Option("Choose an option", ""));
      for (const option of field.options) input.append(new Option(option, option));
    }
    label.append(input);
    const actions = document.createElement("div");
    actions.className = "ticket-actions";
    const next = button("Continue", null, true);
    next.type = "submit";
    actions.append(
      button("Change topic", () => showTopics(flow, true)),
      button("Use the form", () => showForm(flow)),
      next,
    );
    form.append(label, actions);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      run(async (api) => {
        const { id, revision } = flow.draft;
        flow.draft = await api(`/tickets/drafts/${id}/follow-up`, {
          body: { revision, value: input.value },
        });
        showFollowUp(flow);
      });
    });
    show(flow.schema.label, form);
  }

  function topicButton(topic) {
    return button(topic.label, () => run(async (api, flow) => {
      flow.schema = await api(`/tickets/topics/${encodeURIComponent(topic.id)}`);
      flow.draft = null;
      showForm(flow);
    }));
  }

  function showForm(flow, values = flow.draft?.fields ?? {}) {
    const form = document.createElement("form");
    const fieldset = document.createElement("fieldset");
    fieldset.className = "ticket-fields";
    const legend = document.createElement("legend");
    legend.textContent = "Ticket details";
    fieldset.append(legend);
    for (const field of flow.schema.fields) {
      const label = document.createElement("label");
      label.textContent = labelFor(field.name) + (field.required ? " *" : "");
      const input = document.createElement(field.type === "text" ? "input" : field.type);
      input.name = field.name;
      input.required = field.required;
      if (field.max_length) input.maxLength = field.max_length;
      if (field.type === "select") {
        input.append(new Option("Choose an option", ""));
        for (const option of field.options) input.append(new Option(option, option));
      }
      if (field.type === "textarea") input.rows = 4;
      input.value = values[field.name] ?? "";
      label.append(input);
      fieldset.append(label);
    }
    form.append(fieldset, details(flow.schema.locked));

    const actions = document.createElement("div");
    actions.className = "ticket-actions";
    const review = button("Review ticket", null, true);
    review.type = "submit";
    actions.append(button("Change topic", () => showTopics(flow)), review);
    form.append(actions);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      const fields = Object.fromEntries(new FormData(form));
      run(async (api) => {
        flow.draft = flow.draft
          ? await api(`/tickets/drafts/${flow.draft.id}`, {
            method: "PATCH", body: { revision: flow.draft.revision, fields },
          })
          : await api("/tickets/drafts", { body: { topic_id: flow.schema.topic_id, fields } });
        if (flow.draft.missing_fields.length) {
          status.textContent = `Fill in: ${flow.draft.missing_fields.map(labelFor).join(", ")}.`;
          return;
        }
        showReview(flow);
      });
    });
    if (flow.schema.notice) {
      const notice = document.createElement("p");
      notice.textContent = flow.schema.notice;
      form.prepend(notice);
    }
    show(flow.schema.label, form);
  }

  function showReview(flow) {
    const actions = document.createElement("div");
    actions.className = "ticket-actions";
    actions.append(
      button("Edit draft", () => showForm(flow)),
      button("Confirm submission", () => run(async (api) => {
        const { id, revision } = flow.draft;
        const ticket = await api(`/tickets/${id}/confirm`, { body: { confirm: true, revision } });
        const message = document.createElement("p");
        message.textContent = "Your ticket was submitted.";
        show("Ticket submitted", message, details({ ticket_id: ticket.id }));
      }), true),
    );
    show("Review your ticket", details({
      topic: flow.schema.label, ...flow.draft.fields, ...flow.draft.locked,
    }), actions);
  }

  function open(issue = "") {
    if (dialog.open) return;
    content.inert = false;
    dialog.showModal();
    const credential = getCredential();
    if (!credential) {
      const message = document.createElement("p");
      message.textContent = "Please log in to open a ticket";
      show("Open a ticket", message, button("Sign in", () => {
        reset();
        signIn(issue);
      }, true));
      return;
    }
    active = { credential, controller: new AbortController(), busy: false };
    show("Open a ticket");
    loadTopics(issue);
  }

  function loadTopics(issue) {
    run(async (api, flow) => {
      const result = await api("/tickets/topics");
      flow.topics = result.topics;
      if (issue) showAssist(flow, issue);
      else showTopics(flow);
    });
    if (!content.children.length) content.append(button("Retry loading topics", () => loadTopics(issue)));
  }

  return { open, reset };
}
