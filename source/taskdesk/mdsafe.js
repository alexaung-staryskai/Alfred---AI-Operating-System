// Licensed under the Apache License, Version 2.0. See LICENSE.
// v0.8: Markdown for the editor's preview (Qt's own Markdown support, as the AI's answers use). A file can come from
// anywhere, so the preview never runs or fetches anything: raw HTML is shown as text (a "<" outside code becomes "\<"),
// and an image is shown as a link to it ("picture: ..."), so no picture is ever loaded from a web address. Links are
// written as anchors by this file alone, with every character of their words and address escaped.
// Links open only when you click them, and only web links (the editor checks that too).
.pragma library

var LIMIT = 2 * 1024 * 1024        // over this the preview pauses (the editor says so)

function _esc(t) {
    return String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;")
}

// Plain text outside code: links become anchors drawn in the theme's link colour (Qt's Markdown ignores a link colour),
// an image becomes a link to it, and every other "<" is shown as text.
function _plain(p, color) {
    var keep = []
    p = p.replace(/\u0000/g, "").replace(/(!?)\[([^\]\n]*)\]\(\s*<?([^\s()<>]+)>?(?:\s+"[^"]*")?\s*\)/g, function(m, bang, words, url) {
        var label = bang ? "picture: " + (words || "no description") : (words || url)
        keep.push('<a href="' + _esc(url) + '" style="color:' + color + '">' + _esc(label) + "</a>")
        return "\u0000" + (keep.length - 1) + "\u0000"
    })
    p = p.replace(/\\?</g, function(m) { return m === "<" ? "\\<" : m })
         .replace(/(^|[^\\])!\[/g, "$1\\![")
         .replace(/(^|[^\\])!\[/g, "$1\\![")       // twice: back-to-back images
    return p.replace(/\u0000(\d+)\u0000/g, function(m, i) { return keep[+i] })
}

function _inline(line, color) {
    // outside `code spans` only
    var parts = line.split(/(`+)/), out = "", open = "", buf = "", held = ""
    for (var i = 0; i < parts.length; i++) {
        var p = parts[i]
        if (/^`+$/.test(p)) {
            if (!open) { out += _plain(buf, color); buf = ""; open = p; held = p }
            else if (p === open) { out += held + p; open = ""; held = "" }
            else held += p
            continue
        }
        if (open) held += p
        else buf += p
    }
    // a code span never closed was plain text after all
    out += open ? open + _plain(held.substring(open.length), color) : _plain(buf, color)
    return out
}

function safe(text, linkColor) {
    var color = /^#[0-9a-fA-F]{6}$/.test(String(linkColor || "")) ? String(linkColor) : "#00BFA5"
    var lines = String(text || "").split("\n"), fence = "", out = []
    for (var i = 0; i < lines.length; i++) {
        var l = lines[i]
        var m = /^ {0,3}(`{3,}|~{3,})/.exec(l)
        if (fence) {
            out.push(l)
            if (m && m[1].charAt(0) === fence.charAt(0) && m[1].length >= fence.length && /^ {0,3}[`~]+\s*$/.test(l)) fence = ""
            continue
        }
        if (m) { fence = m[1]; out.push(l); continue }
        // reference-style image definitions stay as they are: with the "!" escaped they are only links
        out.push(_inline(l, color))
    }
    return out.join("\n")
}

// A link the preview may open: http and https only (never file:, a local program, or mail, which Svareon doesn't send)
function openable(link) {
    return /^https?:\/\/[^\s]+$/i.test(String(link || ""))
}

function words(text) {
    var t = String(text || "").replace(/[#>*_`~\-\[\]()|!]+/g, " ").trim()
    return t ? t.split(/\s+/).length : 0
}
