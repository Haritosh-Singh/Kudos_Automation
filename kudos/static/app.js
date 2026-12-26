const el = (id) => document.getElementById(id);
function node(tag, text, cls = "") {
  const n = document.createElement(tag);
  n.textContent = text;
  n.className = cls;
  return n;
}
async function api(path, data) {
  const res = await fetch(
    "/api/" + path,
    data
      ? {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": document.querySelector("[name=csrfmiddlewaretoken]")
              .value,
          },
          body: JSON.stringify(data),
        }
      : {},
  );
  if (res.status === 401) {
    location.assign("/login");
    throw Error("Sign in again.");
  }
  const result = await res.json();
  if (!res.ok) throw Error(result.message);
  return result;
}

// Ignore stale results if a newer search or feed refresh wins the race.
function pager(target, more, note, query, render, empty) {
  let version = 0,
    next = null;
  async function load(append = false) {
    const current = ++version;
    more.hidden = true;
    if (!append) {
      target.replaceChildren();
      next = null;
    }
    note.textContent = "Loading…";
    try {
      const [path, params] = query();
      if (next) params.cursor = next;
      const page = await api(path + "?" + new URLSearchParams(params));
      if (current !== version) return;
      if (!append) target.replaceChildren();
      render(page.items, append);
      next = page.next_cursor;
      more.hidden = !next;
      note.textContent = target.children.length ? "" : empty;
    } catch (e) {
      if (current !== version) return;
      note.textContent = e.message + " ";
      const retry = node("button", "Retry", "quiet");
      retry.type = "button";
      retry.onclick = () => load(append);
      note.append(retry);
    }
  }
  more.onclick = () => load(true);
  return () => load();
}
const people = pager(
  el("recipient"),
  el("morePeople"),
  el("directoryNote"),
  () => ["colleagues", { q: el("search").value }],
  (items, append) => {
    if (!append)
      el("recipient").add(
        new Option(items.length ? "Choose a colleague" : "No matches", ""),
      );
    for (const u of items)
      el("recipient").add(new Option(u.name + " · " + u.team, u.id));
  },
  "No matches",
);
el("search").oninput = people;
people();
function card(p) {
  const article = node("article", "");
  const heading = node("div", "", "row");
  const names = node("div", "");
  names.append(
    node("b", p.sender),
    " → ",
    node("b", p.recipient),
    node("time", new Date(p.created_at).toLocaleString()),
  );
  heading.append(
    node(
      "span",
      p.sender
        .split(" ")
        .map((s) => s[0])
        .slice(0, 2)
        .join(""),
      "avatar",
    ),
    names,
  );
  article.append(heading, node("p", p.message));
  if (p.events) {
    const details = node("details", "");
    details.append(node("summary", "Moderate · " + p.status));
    for (const e of p.events)
      details.append(
        node(
          "p",
          e.action +
            " by #" +
            e.actor +
            " · " +
            new Date(e.time).toLocaleString() +
            " — " +
            e.reason,
        ),
      );
    const reason = node("input", "");
    reason.placeholder = "Reason for action";
    reason.setAttribute("aria-label", "Reason for action");
    const note = node("div", "");
    note.role = "status";
    details.append(reason);
    for (const action of [
      p.status === "visible" ? "hide" : "restore",
      "delete",
    ]) {
      const btn = node(
        "button",
        action === "hide"
          ? "Hide"
          : action === "restore"
            ? "Restore"
            : "Delete permanently",
        action === "delete" ? "danger" : "",
      );
      btn.onclick = async () => {
        if (!reason.value.trim()) {
          note.textContent = "Enter a reason.";
          return;
        }
        if (action === "delete" && !confirm("Permanently delete this message?"))
          return;
        btn.disabled = true;
        try {
          await api("moderation/" + p.id, {
            action,
            reason: reason.value,
            expected_event_id: p.events.at(-1)?.id ?? null,
          });
          refresh();
        } catch (e) {
          note.textContent = e.message;
          btn.disabled = false;
        }
      };
      details.append(btn);
    }
    details.append(note);
    article.append(details);
  }
  return article;
}
const mode = el("mode");
const refresh = pager(
  el("posts"),
  el("more"),
  el("feedNote"),
  () => (mode?.value ? ["moderation", { status: mode.value }] : ["kudos", {}]),
  (items) => el("posts").append(...items.map(card)),
  "No kudos here yet.",
);
el("refresh").onclick = refresh;
if (mode) mode.onchange = refresh;
refresh();
const message = el("message");
message.oninput = () => {
  const size = Array.from(message.value.trim()).length;
  el("count").textContent = size + " / 500";
  message.setCustomValidity(
    size > 500 || !size ? "Enter 1–500 characters." : "",
  );
};
let pending;
el("compose").onsubmit = async (e) => {
  e.preventDefault();
  const payload = {
    recipient_id: Number(el("recipient").value),
    message: message.value.trim(),
  };
  if (
    !pending ||
    pending.message !== payload.message ||
    pending.recipient_id !== payload.recipient_id
  )
    pending = { ...payload, request_id: crypto.randomUUID() };
  const fields = [...e.target.elements];
  fields.forEach((f) => (f.disabled = true));
  el("notice").textContent = "Sending…";
  try {
    await api("kudos", pending);
    pending = null;
    e.target.reset();
    el("count").textContent = "0 / 500";
    el("notice").textContent = "Kudos sent!";
    if (mode) mode.value = "";
    people();
    refresh();
  } catch (error) {
    el("notice").textContent = error.message + " Retry by pressing Send kudos.";
  } finally {
    fields.forEach((f) => (f.disabled = false));
  }
};
