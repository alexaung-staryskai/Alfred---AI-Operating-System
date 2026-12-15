.pragma library
// v0.8 copy (TaskDetails.qml): your messages and the AI's answers as plain text, with keys, tokens and passwords
// replaced by [hidden] before they reach the clipboard. The patterns are the kinds of secret the terminal's recorder
// hides (passwords and tokens in key=value form, GitHub, GitLab, cloud and AI service keys, Slack tokens, bearer
// tokens, JSON web tokens and private key blocks).
//
// Licensed under the Apache License, Version 2.0.

var PATTERNS = [
    /-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?(-----END [A-Z0-9 ]*PRIVATE KEY-----|$)/g,     // private key blocks
    /\bgh[pousr]_[A-Za-z0-9]{20,}\b/g,                         // GitHub tokens
    /\bgithub_pat_[A-Za-z0-9_]{20,}\b/g,                       // GitHub fine-grained tokens
    /\bglpat-[A-Za-z0-9_\-]{16,}\b/g,                          // GitLab tokens
    /\b(AKIA|ASIA)[0-9A-Z]{16}\b/g,                            // AWS access key ids
    /\bAIza[0-9A-Za-z_\-]{30,}\b/g,                            // Google API keys
    /\bya29\.[0-9A-Za-z_\-]{20,}/g,                            // Google OAuth access tokens
    /\bsk-(ant-)?[A-Za-z0-9_\-]{20,}\b/g,                      // OpenAI and Anthropic keys
    /\bxox[abprs]-[A-Za-z0-9\-]{10,}\b/g,                      // Slack tokens
    /\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}/g,   // JSON web tokens
    /\b[Bb]earer\s+[A-Za-z0-9._~+\/\-]{16,}=*/g                // bearer tokens
]
// key = value, key: value, "key": "value": the value is hidden, the name stays so the text still reads
var KEYVAL = /((?:pass(?:word|wd|phrase)?|pwd|secret|client_secret|api[_-]?key|apikey|access[_-]?token|refresh[_-]?token|auth[_-]?token|token|private[_-]?key)["']?\s*[:=]\s*["']?)([^\s"',;]{3,})/gi

function hide(s) {
    s = String(s || "")
    for (var i = 0; i < PATTERNS.length; i++) s = s.replace(PATTERNS[i], "[hidden]")
    s = s.replace(KEYVAL, function(m, k, v) { return v === "[hidden]" ? m : k + "[hidden]" })
    return s
}

// The conversation in order: "You · <time>" or "Svareon · <time>", then the text, a blank line between messages.
// whenFn(ts) gives the time in words. Run dividers (a scheduled run starting) stay as their own line.
function conversation(turns, whenFn) {
    var out = []
    for (var i = 0; i < (turns || []).length; i++) {
        var m = turns[i] || {}
        var who = m.role === "user" ? (m.label ? m.label : "You") : "Svareon"
        var head = who + " · " + (whenFn ? whenFn(m.t) : "")
        var text = String(m.text || "").trim()
        if (m.role !== "user" && (m.status === "failed" || m.status === "stopped"))
            head += m.status === "failed" ? " · didn't finish" : " · stopped"
        out.push(head + (text ? "\n" + text : ""))
    }
    return hide(out.join("\n\n"))
}
