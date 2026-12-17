.pragma library

// Plain words for what a task asks to do (the kinds aiosd's Broker.ask uses).
// Used by NeedActions, AccessCard and AccessPage, so a card, a list row and the Access page say the same thing.

// Kinds that only look at things. Only these get the one-click "Allow" (for this one time).
var READ_ONLY = ["file.read", "file.list", "calendar.read", "weather.read", "web.read", "web.search",
                 "command.check", "api.call", "connector.read", "mcp.call"]

function isReadOnly(kind) { return READ_ONLY.indexOf(String(kind || "")) >= 0 }

function _first(s) { return String(s || "").trim().split("\n")[0] }
function _short(s, home) {
    s = String(s || "")
    if (home) s = s.split(home).join("~")
    return s
}
function _base(p) { p = String(p || "").replace(/\/+$/, ""); var i = p.lastIndexOf("/"); return i >= 0 ? p.substring(i + 1) : p }
function _server(scope) { var s = String(scope || ""); var i = s.indexOf(":"); return i > 0 ? s.substring(0, i).trim() : s }

// A tool name in plain words: "create_invoice", "createInvoice", "create-invoice" -> "create invoice".
function plainName(n) {
    return String(n || "").replace(/([a-z0-9])([A-Z])/g, "$1 $2").replace(/([A-Z]+)([A-Z][a-z])/g, "$1 $2")
                          .replace(/[_\-.]+/g, " ").replace(/\s+/g, " ").trim().toLowerCase()
}
// An MCP request's scope is "<server>: <tool>"; the action is the tool's name in plain words.
function mcpAction(scope) {
    var s = String(scope || ""), i = s.indexOf(":")
    return i > 0 ? plainName(s.substring(i + 1)) : ""
}
function _val(v) {
    if (v === null || v === undefined) return "(empty)"
    if (typeof v === "boolean") return v ? "yes" : "no"
    if (typeof v === "object") return JSON.stringify(v)
    return String(v).replace(/\s*\n\s*/g, " ")
}
// An MCP card's arguments as "label: value" lines (at most 6, values cut to 80 characters).
// The preview holds the arguments as JSON; when it can't be read (cut short, not JSON), null: show the raw text.
function mcpArgs(req) {
    req = req || {}
    if (String(req.kind || "").indexOf("mcp") !== 0) return null
    var o
    try { o = JSON.parse(String(req.preview || "")) } catch (e) { return null }
    if (o === null || typeof o !== "object" || Array.isArray(o)) return null
    var keys = Object.keys(o), out = []
    if (!keys.length) return ["(no details)"]
    for (var i = 0; i < keys.length && i < 6; i++) {
        var v = _val(o[keys[i]])
        out.push(plainName(keys[i]) + ": " + (v.length > 80 ? v.substring(0, 79) + "…" : v))
    }
    if (keys.length > 6) out.push("and " + (keys.length - 6) + " more")
    return out
}
function isDiff(req) {
    if (req.diff) return true
    var p = String(req.preview || "")
    return p.indexOf("@@ ") >= 0 && (p.indexOf("--- ") === 0 || p.indexOf("\n--- ") >= 0 || p.indexOf("\n+++ ") >= 0)
}
function _remote(req) {
    var p = String(req.preview || "").toLowerCase()
    if (p.indexOf("github") >= 0) return "GitHub"
    if (p.indexOf("gitlab") >= 0) return "GitLab"
    if (p.indexOf("bitbucket") >= 0) return "Bitbucket"
    return ""
}

// A routine card's verb: change, delete or turn back on.
function _routineAsk(req) {
    var a = ((req || {}).card || {}).action
    return ({ "delete": "Delete", resume: "Turn back on" })[a] || "Change"
}

// The card's heading: one short question.
function heading(req) {
    req = req || {}
    var k = String(req.kind || ""), sc = req.scope || ""
    switch (k) {
    case "policy.ask": return "Your policy asks you first"
    case "file.read": return "Read a file?"
    case "file.list": return "Look in a folder?"
    case "file.write": return isDiff(req) ? "Change a file?" : "Save a file?"
    case "file.mkdir": return "Make a folder?"
    case "file.move": return String(req.reason || "").indexOf("rename") >= 0 ? "Rename a file?" : "Move a file?"
    case "file.trash": return "Put in the Trash?"
    case "command.check": return "Run a check that changes nothing?"
    case "command.run": return "Run a command that changes things?"
    case "app.install": return "Install this app?"
    case "disk.format": return "Erase this disk?"
    case "disk.install": return "Install Svareon on this disk?"
    case "gpu.install": return "Install the NVIDIA driver?"
    case "web.read": return "Open this page in Firefox?"
    case "web.act": return "Do this in Firefox?"
    case "app.get": return "Get " + (sc || "this app") + "?"
    case "mail.open": return "Open Thunderbird?"
    case "web.search": return "Search the web?"
    case "weather.read": return "Get the weather?"
    case "calendar.read": return "Look at your calendar?"
    case "calendar.add": return "Add to your calendar?"
    case "calendar.move": return "Move a calendar event?"
    case "connector.read": return "Read from a connected service?"
    case "cloud.send": return "Send to the cloud model?"
    case "git.commit": return "Save this commit?"
    case "git.push": return _remote(req) ? "Send to " + _remote(req) + "?" : "Send your commits to the server?"
    case "git.read": return "Read " + (sc || "a repository") + "?"
    case "git.clone": return "Copy " + (sc || "a repository") + " to this computer?"
    case "git.branch": return "Push to the AI's branch?"
    case "git.pr": return /comment/i.test(String(req.reason || "")) ? "Post this comment?" : "Open a pull request?"
    case "git.ci": return "Start a workflow?"
    case "google.edit": return "Change this in Google?"
    case "api.call": return "Read from " + (sc || "an API") + "?"
    case "api.write": return "Change something in " + (sc || "an API") + "?"
    case "mcp.call":
    case "mcp.risky": return mcpAction(sc) ? "Use " + (_server(sc) || "a connected tool") + " to " + mcpAction(sc) + "?"
                                           : "Use the " + (_server(sc) || "connected") + " tool?"
    case "skill.save": return "Save this skill?"
    case "routine.save": return "Save this routine?"
    case "routine.change": return _routineAsk(req) + " this routine?"
    case "card": return "The AI asks you"
    }
    return "Allow this?"
}

// One line for lists (desk rows, the Needs-you menu): what it asks, with the thing it touches.
function line(req, home) {
    req = req || {}
    var k = String(req.kind || ""), sc = _short(req.scope, home), pv = _first(req.preview)
    switch (k) {
    case "policy.ask": return "Go on? Your policy “" + String(req.scope || "") + "” asks first"
    case "file.read": return "Read " + sc + "?"
    case "file.list": return "Look in the folder " + sc + "?"
    case "file.write": return (isDiff(req) ? "Change " : "Save ") + sc + "?"
    case "file.mkdir": return "Make the folder " + _short(pv || sc, home) + "?"
    case "file.move": return (String(req.reason || "").indexOf("rename") >= 0 ? "Rename " : "Move ") + _base(sc) + "?"
    case "file.trash": return "Put " + _base(sc) + " in the Trash?"
    case "command.check": return "Check with: " + sc + "?"
    case "command.run": return "Run: " + sc + "?"
    case "app.install": return "Install: " + sc + "?"
    case "disk.format": return "Erase " + sc + "?"
    case "disk.install": return "Erase and install on " + sc + "?"
    case "gpu.install": return "Install " + sc + "?"
    case "web.read": return "Open " + sc + " in Firefox?"
    case "web.act": return (pv || "Use the page on " + sc) + "?"
    case "app.get": return "Get " + sc + " from Flathub?"
    case "mail.open": return "Open Thunderbird so I can read your mail?"
    case "web.search": return "Search the web for “" + (pv || sc) + "”?"
    case "weather.read": return "Get the weather for " + (pv || sc) + "?"
    case "calendar.read": return "Look at your calendar?"
    case "calendar.add": return "Add to your calendar: " + sc + "?"
    case "calendar.move": return "Move the event " + sc + "?"
    case "connector.read": return "Read from " + sc + "?"
    case "cloud.send": return "Send to the cloud model (" + sc + ")?"
    case "git.commit": return "Commit in " + sc + "?"
    case "git.push": return "Send commits from " + _base(sc) + " to " + (_remote(req) || "the server") + "?"
    case "git.read": return "Read " + sc + "?"
    case "git.clone": return "Copy " + sc + " to this computer?"
    case "git.branch": return "Push to " + (pv || sc) + "?"
    case "git.pr": return "Open on " + sc + ": " + (pv || "a pull request") + "?"
    case "git.ci": return "Start " + (pv || "a workflow") + " on " + sc + "?"
    case "google.edit": return "Change in Google: " + (pv || sc) + "?"
    case "api.call": return "Read from " + sc + "?"
    case "api.write": return "Change something in " + sc + "?"
    case "mcp.call": return mcpAction(sc) ? "Use " + _server(sc) + " to " + mcpAction(sc) + "?" : "Use " + sc + "?"
    case "mcp.risky": return (mcpAction(sc) ? "Use " + _server(sc) + " to " + mcpAction(sc) : "Use " + sc) + " (it can change things)?"
    case "skill.save": return "Save the skill “" + sc + "”?"
    case "routine.save": return "Save the routine “" + sc + "”?"
    case "routine.change": return _routineAsk(req) + " the routine “" + sc + "”?"
    case "memory.save": return "Save a memory note?"
    case "card": return "Asks you a question"
    }
    return "Allow " + sc + "?"
}

// Short words for the Access page: what a grant lets the AI do, and what an activity row was.
function grantWords(kind) {
    return ({ "file.read": "Read files in", "file.list": "Look in", "file.write": "Change files in", "file.mkdir": "Make folders in",
              "file.move": "Move files in", "file.trash": "Put in the Trash from", "command.check": "Run the check",
              "command.run": "Run the command", "web.read": "Read pages on", "web.act": "Click and type on", "web.search": "Search the web",
              "weather.read": "Get the weather", "calendar.read": "Look at", "calendar.add": "Add to your calendar",
              "calendar.move": "Move calendar events", "connector.read": "Read from", "cloud.send": "Send to the cloud model",
              "git.commit": "Commit in", "git.push": "Send commits from", "git.read": "Read the repository", "git.clone": "Copy the repository",
              "git.branch": "Push to the AI's branch", "git.pr": "Open pull requests on", "git.ci": "Start workflows on",
              "google.edit": "Change in Google", "api.call": "Read from", "api.write": "Change things in",
              "mcp.call": "Use the tool", "mcp.risky": "Use the tool", "skill.save": "Save skills", "app.install": "Install",
              "routine.save": "Save routines", "routine.change": "Change routines" })[kind] || "Use"
}

// Activity rows: what was asked (the outcome column says if it was allowed), or what happened.
function activity(kind) {
    var k = String(kind || "")
    var m = { "file.read": "Read a file", "file.list": "Look in a folder", "file.write": "Change a file",
              "file.mkdir": "Make a folder", "file.move": "Move a file", "file.trash": "Put in the Trash",
              "command.check": "Run a check", "command.run": "Run a command", "app.install": "Install an app",
              "app.open": "Opened an app", "app.fail": "App didn't open", "disk.format": "Erase a disk",
              "disk.install": "Install on a disk", "gpu.install": "Install a driver",
              "web.read": "Read a web page", "web.act": "Use a page in Firefox", "web.takeover": "You took over a tab",
              "app.get": "Get an app", "mail.open": "Open Thunderbird", "mail.search": "Search mail", "mail.read": "Read mail",
              "web.search": "Search the web", "weather.read": "Get the weather",
              "calendar.read": "Look at calendar", "calendar.add": "Add to calendar", "calendar.move": "Move an event",
              "connector.read": "Read a service", "connector.connect": "Service connected", "connector.disconnect": "Service removed",
              "cloud.send": "Send to the cloud", "cloud.key": "Cloud key changed",
              "git.commit": "Save a commit", "git.push": "Send commits", "git.read": "Read a repository", "git.clone": "Copy a repository",
              "git.branch": "Push to an ai/ branch", "git.pr": "Open a pull request", "git.ci": "Start a workflow",
              "git.connect": "Git service connected", "git.disconnect": "Git service removed",
              "mail.draft": "Wrote an email draft", "google.edit": "Change in Google", "api.call": "Read from an API", "api.write": "Change via an API",
              "mcp.call": "Use a tool", "mcp.risky": "Use a tool (changes)", "skill.save": "Save a skill",
              "routine.save": "Save a routine", "routine.change": "Change a routine",
              "task.start": "Task started", "task.done": "Task finished", "task.reply": "You replied",
              "access.revoke": "Access taken back", "access.restore": "Access brought back", "log.prune": "Old log rows removed",
              "guard.note": "Quoted text kept", "guard.ask": "Bank-detail warning", "guard.block": "Hidden instruction blocked", "model.switch": "Model switched", "model.download": "Model downloaded",
              "model.embedder": "Search model set", "memory.tidy": "Memory tidied", "network.wifi": "Wi-Fi changed",
              "display.try": "Screen setting tried", "display.keep": "Screen setting kept", "display.revert": "Screen setting undone" }
    if (m[k]) return m[k]
    if (k.indexOf("power.") === 0) return "Power: " + k.substring(6)
    return k.replace(/[._]/g, " ").replace(/^./, function(c) { return c.toUpperCase() })
}

// Does this request involve money? (an amount with a currency, or money words in what it touches)
// Covers the currencies of Southeast Asia (RM, Rp, ฿, ₱, ₫, S$, kyat...) and money-moving words (remittance,
// IBAN, SWIFT, payroll...). "transfer" counts only next to money words, so "transfer the files" doesn't.
function money(req) {
    req = req || {}
    var kind = String(req.kind || "")
    // Looking never moves money, so a read, a search or a check gets no money note.
    if (/^(file\.(read|list)|web\.(read|search)|calendar\.read|connector\.read|weather\.read|command\.check|memory\.read|git\.read)$/.test(kind)) return false
    var s = String(req.scope || "") + "\n" + String(req.preview || "")
    // File places say nothing about money: "Move the invoices folder", "Rename bank_statement.pdf".
    if (/^file\./.test(kind)) s = s.replace(/(~|\/)[^\s"']*/g, " ")
    // A structured call that carries an amount or a currency: {"amount": 5000, "currency": "SGD"}
    if (/(^|[^a-z])(top[ -]?up|petty cash)([^a-z]|$)/i.test(s) && /\d/.test(s)) return true
    if (/(^|[^a-z])(amount|total_amount|totalamt)\s*=\s*-?\d/i.test(s) || /"(amount|total|totalamt|total_amount|value|sum)"\s*:\s*"?-?\d/i.test(s) || /"currency(_code)?"\s*:/i.test(s)) return true
    // A tool whose name moves money, wherever the word sits: quickbooks create_check, xero create_overpayment, withdraw_balance
    var ids = s.match(/[A-Za-z0-9]+(_[A-Za-z0-9]+)+/g) || []
    for (var i = 0; i < ids.length; i++)
        if (/(payment|transfer|payout|deposit|withdraw|cheque|check|payee|vendor_credit|purchase|refund|remit|invoice|bill)/i.test(ids[i])
                && !/(check_?(status|health|in|out|box|list)|list_|get_|read_|search_|find_|fetch_)/i.test(ids[i])) return true
    if (/(^|[^a-z])(iban|acct[ _-]?no|account[ _-]?no|account_number|bank_account|routing[ _-]?number|bsb|sort[ _-]?code)([^a-z]|$)/i.test(s)) return true
    // Local payment rails and words for money in the region
    if (/(sebanyak|sejumlah|số tiền)\s*(rm|rp|sgd|php|vnd|₫|₱|\$)?\s*\d/i.test(s) || /(^|\s)gửi\s+\S+(\s+\S+)?\s+\d[\d.,]*\s*(k|tr|triệu|nghìn|ngàn|đ|₫|vnd)/i.test(s)) return true
    if (/(^|[^a-z])(giro|fast transfer|fast payment|instapay|pesonet|napas|bi-?fast|rtgs|duitnow|paynow|new payee|add (a )?(new )?payee|kirim uang|transfer uang|pindahan|pindahkan wang|chuyển|gcash|promptpay|qris|tờ khai|raise (a )?po|issue (a )?po|raise (a )?purchase order)([^a-z]|$)/i.test(s)) return true
    if (/(^|[^a-z])(fast)\s+(transfer|payment)/i.test(s)) return true
    if (/\d\s?(k|m|mil|juta|jt|triệu|tr|lakh|ribu|rb)\b/i.test(s) && /(^|[^a-z])(send|transfer|pay|wire|move|remit|kirim|chuyển|give|deposit)/i.test(s)) return true
    if (/(^|[^a-z])(sst-?0?2|ppn|pph|spt|e-?faktur|vat (return|declaration)|gst (return|f5)|bir form|form 2307)([^a-z0-9]|$)/i.test(s)) return true
    // Letters around the word end it, but _ and . don't (create_invoice, refund.json count).
    if (/(^|[^a-z])(invoices?|payments?|refunds?|charges?|bank|banking|payouts?|billing|payroll|salary|salaries|remit|remits|remitted|remittances?|beneficiar(y|ies)|kyats?|paynow|duitnow|promptpay|gcash|grabpay|baht|ringgit|rupiah|pesos?|dong|yuan|renminbi)([^a-z]|$)/i.test(s)) return true
    // Tool names: send_money, create_bill, pay_invoice, make_transfer, wise / paypal / stripe actions that move money
    if (/(^|[^a-z])(send|transfer|move|pay|wire)[_ -]?(money|funds|out)|(create|pay|approve)[_ -]?bills?|(make|create|initiate|execute)[_ -]?(transfer|payment|payout)s?/i.test(s)) return true
    if (/(^|[^a-z])((bank|wire|money|fund|funds|telegraphic|interbank)[ _-]?transfers?|transfer[ _-](of[ _-])?(funds|money|payment))([^a-z]|$)/i.test(s)) return true
    if (/(^|[^a-z])swift[ _-]?(code|bic|transfer)s?([^a-z]|$)/i.test(s) || /\b(IBAN|SWIFT)\b/.test(s)) return true
    var codes = "(SGD|USD|MMK|MYR|THB|IDR|VND|KHR|BND|EUR|GBP|AUD|JPY|INR|CNY|RMB|HKD|TWD|KRW|LAK|NZD|CHF|CAD)"
    if (new RegExp("\\b" + codes + "\\s?\\d", "i").test(s) || new RegExp("\\d[\\d,.]*\\s?" + codes + "\\b", "i").test(s)) return true
    if (/\bPhp\.?\s?\d/.test(s) || /(HK\$|NT\$|A\$|C\$)\s?\d/.test(s)) return true
    // PHP (pesos) only in capitals and with a real amount, so a .php file or "PHP 8.2" doesn't count.
    if (/\bPHP\s?(\d{1,3}(,\d{3})+|\d+\.\d{2}\b|\d{3,})/.test(s) || /\b(\d{1,3}(,\d{3})+|\d+\.\d{2})\s?PHP\b/.test(s)) return true
    if (/(S\$|US\$|€|£|¥|฿|₱|₫|₹)\s?\d/.test(s) || /\d\s?(฿|₱|₫|€)/.test(s)) return true
    if (/(^|[^A-Za-z])(RM|Rp\.?)\s?\d/.test(s)) return true
    // Paying words, in English and the region's languages: "Pay the supplier", "Bayar EPF", "Pelunasan tagihan".
    if (/(^|[^a-z])(pay|pays|paying|bayar|bayaran|pelunasan|lunasi|lunaskan|settle|settles|settling|magbayad|bayaran)([^a-z]|$)(?!\s*(attention|a visit|respect|tribute|off\b|the merge|merge|conflicts?|in\b|down|the dispute|for\b))/i.test(s)) return true
    // A move of an amount: "Send 5,000 to supplier", "Transfer 4500".
    if (/(^|[^a-z])(send|transfer|move|wire|give|deposit|withdraw)\s+\d[\d,.]*\b(?!\s*(files?|items?|folders?|photos?|pictures?|docs?|documents?|rows?|lines?|e?mails?|messages?|tasks?|notes?|pages?|copies|apps?|skills?|days?|hours?|minutes?|weeks?|reminders?|invites?|invitations?|people|times|of\b))/i.test(s)) return true
    if (/(^|[^a-z])(cheques?|checks?\s+for\s+\d|credit[ _-]?notes?|debit[ _-]?notes?|write[ _-]?offs?|written off|expense[ _-]?claims?|reimburse\w*)([^a-z]|$)/i.test(s)) return true
    if (/(^|[^a-z])((gst|vat|sst|tax|withholding)[ _-]?(payable|return|payment|filing|f5)|cpf|epf|kwsp|socso|perkeso|iras|lhdn|bir|sss|philhealth|pag-?ibig|bpjs)(?![a-z]|\.[a-z])/i.test(s)) return true
    if (/(^|[^a-z])((purchase[ _-]?order|po)\s+(for|of|worth)\s+\S*\d|(vendor|supplier|payee|bank)[ _-]?(account|acct|a\/c)[ _-]?(number|no\.?|details?)|account[ _-]?(number|no\.?)\s+(to|change|update))/i.test(s)) return true
    if (/(^|[^a-z])approve\w*\s[^\n]{0,30}\d[\d,.]{2,}/i.test(s) && !/\b(pr|pull request|issue|ticket|merge)\b/i.test(s)) return true
    if (/付款|转账|轉賬|轉帳|汇款|匯款|支付|付钱|付錢|\d\s*元|โอนเงิน|ชำระ|บาท|chuyển khoản|chuyển tiền|thanh toán|đồng|VNĐ|tagihan|transfer\s+wang|pindahan\s+wang/i.test(s)) return true
    // A bare $ needs a real amount ($12, $1,200, $5.50), so shell fields like $1 don't count.
    return /(^|[^\w$])\$\s?(\d{2,}|\d{1,3}(,\d{3})+|\d+\.\d{2})\b/.test(s)
}

// A grant in a few words, for lists (the Access page, a task's Standing OKs).
function grantText(g, home) {
    g = g || {}
    var sc = String(g.scope || "")
    if (home) sc = sc.split(home).join("~")
    if (g.kind === "calendar.read") return "Look at your calendar"
    if (g.kind === "web.search" || g.kind === "weather.read") return grantWords(g.kind)
    if (g.kind === "cloud.send") return "Send to the cloud model (" + sc + ")"
    if ((g.kind === "mcp.call" || g.kind === "mcp.risky") && mcpAction(sc)) return "Use " + _server(sc) + " to " + mcpAction(sc)
    return grantWords(g.kind) + " " + sc
}
// How long a grant lasts, in words.
function grantLasts(g) {
    g = g || {}
    if (g.standing) return "Every run, until you take it back"
    return g.level === "always" ? "Always, for every task" : g.level === "once" ? "Once" : "For this task"
}
