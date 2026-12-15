// Svareon mail bridge (Thunderbird MailExtension). Licensed under the Apache License, Version 2.0.
//
// The AI service on this computer (aiosd) asks for work with a long poll; this script does it with Thunderbird's own
// APIs and posts the answer back. It reads mail and opens drafts. It can't send: the manifest doesn't ask for the
// "compose.send" permission, so Thunderbird refuses messenger.compose.sendMessage, and this file never calls it.
// svareon.json (written when Svareon adds the add-on) holds aiosd's local address and this install's key.
"use strict";

const MAX_BODY = 60000;
let cfg = null;

async function loadCfg() {
  const r = await fetch(browser.runtime.getURL("svareon.json"));
  cfg = await r.json();
}

async function api(method, path, body) {
  const r = await fetch(cfg.base + path, {
    method,
    headers: { "Content-Type": "application/json", "X-Svareon-Mail": cfg.key },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
  });
  if (r.status === 204) return null;
  if (!r.ok) throw Object.assign(new Error("aiosd said " + r.status), { status: r.status });
  return r.json();
}

async function accountList() {
  const out = [];
  for (const a of await messenger.accounts.list(false)) {
    out.push({ id: a.id, name: a.name, type: a.type, addresses: (a.identities || []).map((i) => i.email).filter(Boolean) });
  }
  return out;
}

function row(m) {
  return {
    id: m.id, date: m.date ? new Date(m.date).toISOString() : "", author: m.author || "", subject: m.subject || "",
    folder: (m.folder && (m.folder.name || m.folder.path)) || "", account: (m.folder && m.folder.accountId) || "",
    recipients: m.recipients || [], read: !!m.read,
  };
}

async function collect(list, limit, seen, out) {
  let page = list;
  while (page && out.length < limit) {
    for (const m of page.messages) {
      if (out.length >= limit) break;
      if (!seen.has(m.id)) { seen.add(m.id); out.push(row(m)); }
    }
    if (!page.id || out.length >= limit) break;
    page = await messenger.messages.continueList(page.id);
  }
}

function newestFirst(out, limit) {
  out.sort((a, b) => (b.date || "").localeCompare(a.date || ""));
  return out.slice(0, limit);
}

// v0.8: subject and sender first (quick: Thunderbird keeps them in its index), in every ticked account; the whole text
// only if those found too little, because a full-text scan of a big or still-syncing account can take minutes. When the
// whole text has to be scanned, the first results go to Svareon at once (partial), so a slow scan never leaves the
// task with nothing.
async function search(args, job) {
  const limit = Math.max(1, Math.min(25, args.limit || 10));
  const allowed = args.accounts || [];
  const out = [], seen = new Set();
  const q = (args.query || "").trim();
  const quick = q ? [{ subject: q }, { author: q }] : [{}];
  for (const acc of allowed) {
    for (const t of quick) {
      if (out.length >= limit) break;
      try {
        await collect(await messenger.messages.query(Object.assign({ accountId: acc }, t)), limit, seen, out);
      } catch (e) { /* a search kind this account can't do: try the next */ }
    }
  }
  if (!q || out.length >= Math.min(limit, 5)) return newestFirst(out, limit);
  if (out.length && job) {
    try { await api("POST", "/mailbridge/result", { id: job.id, partial: true, result: newestFirst(out.slice(), limit) }); } catch (e) {}
  }
  for (const acc of allowed) {
    if (out.length >= limit) break;
    try {
      await collect(await messenger.messages.query({ accountId: acc, fullText: q }), limit, seen, out);
    } catch (e) { /* this account can't search its whole text */ }
  }
  return newestFirst(out, limit);
}

function textOf(part) {
  // Prefer the plain-text part; else the HTML part with its tags taken out.
  let plain = "", html = "";
  (function walk(p) {
    if (!p) return;
    const ct = (p.contentType || "").toLowerCase();
    if (ct === "text/plain" && p.body && !plain) plain = p.body;
    if (ct === "text/html" && p.body && !html) html = p.body;
    (p.parts || []).forEach(walk);
  })(part);
  if (plain) return plain;
  if (!html) return "";
  const doc = new DOMParser().parseFromString(html, "text/html");
  doc.querySelectorAll("script,style").forEach((n) => n.remove());
  return doc.body ? doc.body.innerText || doc.body.textContent || "" : "";
}

async function readOne(args) {
  const m = await messenger.messages.get(args.id);
  if (!m) throw new Error("No such mail.");
  const acc = m.folder && m.folder.accountId;
  if ((args.accounts || []).indexOf(acc) < 0) throw new Error("That mail is in an account the AI may not read.");
  const full = await messenger.messages.getFull(args.id);
  return Object.assign(row(m), { cc: m.ccList || [], body: textOf(full).slice(0, MAX_BODY) });
}

function fileOf(a) {
  // v0.8: a file the user OKed on the task's card, sent by Svareon as base64
  const bin = atob(a.data || "");
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return new File([bytes], a.name || "file", { type: a.type || "application/octet-stream" });
}

async function draft(args) {
  const details = { to: args.to || [], cc: args.cc || [], subject: args.subject || "", plainTextBody: args.body || "",
                    isPlainText: true };
  let tab;
  if (args.reply_to) {
    const m = await messenger.messages.get(args.reply_to);
    if (!m || (args.accounts || []).indexOf(m.folder && m.folder.accountId) < 0) throw new Error("That mail can't be answered from here.");
    tab = await messenger.compose.beginReply(args.reply_to, "replyToSender", details);
  } else {
    tab = await messenger.compose.beginNew(null, details);
  }
  const files = [];
  for (const a of (args.attachments || []).slice(0, 10)) {
    await messenger.compose.addAttachment(tab.id, { file: fileOf(a), name: a.name });
    files.push(a.name);
  }
  return { opened: true, tab: tab && tab.id, attached: files };
}

const OPS = { search, read: readOne, draft };

async function loop() {
  for (;;) {
    let job = null;
    try {
      job = await api("GET", "/mailbridge/next");
    } catch (e) {
      // aiosd is restarting, or this copy's key is old (the add-on was removed and added again): wait and retry.
      await new Promise((r) => setTimeout(r, e.status === 401 ? 60000 : 5000));
      try { await api("POST", "/mailbridge/hello", { version: browser.runtime.getManifest().version, accounts: await accountList() }); } catch (e2) {}
      continue;
    }
    if (!job || !job.id) continue;
    let answer;
    try {
      const fn = OPS[job.op];
      if (!fn) throw new Error("Unknown request.");
      answer = { id: job.id, result: await fn(job.args || {}, job) };
    } catch (e) {
      answer = { id: job.id, error: String((e && e.message) || e) };
    }
    try { await api("POST", "/mailbridge/result", answer); } catch (e) {}
  }
}

(async () => {
  await loadCfg();
  try { await api("POST", "/mailbridge/hello", { version: browser.runtime.getManifest().version, accounts: await accountList() }); } catch (e) {}
  messenger.accounts.onCreated && messenger.accounts.onCreated.addListener(async () => {
    try { await api("POST", "/mailbridge/hello", { version: browser.runtime.getManifest().version, accounts: await accountList() }); } catch (e) {}
  });
  loop();
})();
