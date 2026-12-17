// Licensed under the Apache License, Version 2.0. See LICENSE.
// v0.8: Markdown for the editor's preview, and (v0.8.2) for every answer on a task card and in the task window
// (Qt's own Markdown support). Text can come from anywhere, so it never runs or fetches anything: raw HTML is
// shown as text (a "<" outside code becomes "\<"), and a picture, inline or by reference, is shown as a link to it
// ("picture: ..."), so no picture is ever loaded from a web address. Links are written as anchors by this file alone,
// with every character of their words and address escaped.
// Links open only when you click them, and only web links (the editor checks that too).
.pragma library

var LIMIT = 2 * 1024 * 1024        // over this the preview pauses (the editor says so)

var WJ = "\u2060"                  // word joiner: invisible, and it splits "<b" or "![" so they are only text

function _esc(t) {
    return String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;")
}

// The words of a link this file writes: Markdown marks in them are character references, so the words can't start
// a link, a picture or code of their own inside the link.
function _escWords(t) {
    return _esc(t).replace(/[!\[\]()\\`*_~#|]/g, function(c) { return "&#" + c.charCodeAt(0) + ";" })
}

// Inside a fence that may not be code: split "<" before a letter, "/", "!" or "?" and "![" with an invisible word joiner. The code reads the
// same, and if Qt reads it as plain text after all, it is still only text.
function _join(t) {
    return String(t).replace(/<(?=[A-Za-z\/!?])/g, "<" + WJ).replace(/!\[/g, "!" + WJ + "[")
}

var _WORDS = "((?:[^\\[\\]\\n]|\\[[^\\[\\]\\n]*\\])*)"      // link words, with one level of [nested] brackets

// Plain text outside code: links become anchors drawn in the theme's link colour (Qt's Markdown ignores a link colour),
// a picture becomes a link to it, and every other "<" and "![" is shown as text. A backslash before them counts:
// "\\<" is a shown backslash followed by a real "<", so it gets one more.
function _plain(p, color) {
    var keep = []
    var put = function(html) { keep.push(html); return "\u0000" + (keep.length - 1) + "\u0000" }
    p = p.replace(/\u0000/g, "")
    p = p.replace(new RegExp("(!?)\\[" + _WORDS + "\\]\\(\\s*<?([^\\s()<>]+)>?(?:\\s+\"[^\"]*\")?\\s*\\)", "g"),
                  function(m, bang, words, url) {
        var label = bang ? "picture: " + (words || "no description") : (words || url)
        return put('<a href="' + _esc(url) + '" style="color:' + color + '">' + _escWords(label) + "</a>")
    })
    // reference-style pictures ![words][ref] and ![words][] become plain reference links
    p = p.replace(new RegExp("!\\[" + _WORDS + "\\]\\[([^\\[\\]\\n]*)\\]", "g"), function(m, words, ref) {
        return "[picture: " + (words || "no description") + "][" + (ref || words) + "]"
    })
    p = p.replace(/(\\*)(<|!\[)/g, function(m, bs, what) { return bs.length % 2 ? m : bs + "\\" + what })
    return p.replace(/\u0000(\d+)\u0000/g, function(m, i) { return keep[+i] })
}

// A code span's text, written as code by this file: every character that could be Markdown or HTML is a character
// reference, so it reads exactly as written (nothing invisible added) and can't become a picture, a tag or a link.
function _code(inner) {
    inner = String(inner)
    if (inner.length > 1 && inner.charAt(0) === " " && inner.charAt(inner.length - 1) === " " && /[^ ]/.test(inner))
        inner = inner.substring(1, inner.length - 1)
    return "<code>" + _escWords(inner) + "</code>"
}

function _inline(line, color) {
    // outside `code spans` only; a code span is written as code by this file (see _code)
    var parts = line.split(/(`+)/), out = "", open = "", buf = "", held = ""
    for (var i = 0; i < parts.length; i++) {
        var p = parts[i]
        if (/^`+$/.test(p)) {
            if (!open) {
                // a backslash escapes the run's first backtick: it is text, and the rest of the run may still open
                var bs = /\\*$/.exec(buf)[0].length
                if (bs % 2) { buf += "`"; p = p.substring(1); if (!p) continue }
                out += _plain(buf, color); buf = ""; open = p; held = ""
            }
            else if (p === open) { out += _code(held); open = ""; held = "" }
            else held += p
            continue
        }
        if (open) held += p
        else buf += p
    }
    // a code span never closed was plain text after all
    out += open ? _plain(open + held, color) : _plain(buf, color)
    return out
}

// A line that may open or close fenced code, here or inside a list or a quote: [fence marks, its prefix]
function _fence(l) {
    var m = /^([ \t>]*(?:(?:[-+*]|\d{1,9}[.)])[ \t]+[ \t>]*)*)(`{3,}|~{3,})(.*)$/.exec(l)
    if (!m) return null
    if (m[2].charAt(0) === "`" && m[3].indexOf("`") >= 0) return null   // not a fence: a backtick in its words
    return { marks: m[2], prefix: m[1], rest: m[3] }
}

function safe(text, linkColor) {
    var color = /^#[0-9a-fA-F]{6}$/.test(String(linkColor || "")) ? String(linkColor) : "#00BFA5"
    var lines = String(text || "").split("\n"), out = []
    // Code is left exactly as written only in a fence that starts at the very start of a line, and only while no
    // fence has appeared inside a list, a quote or an indent: Qt then reads code where this file does. Any other
    // fence's lines are joined (see _join): they read the same, and a misjudged fence can't bring a picture in.
    var trusted = true, fence = null, kept = false
    for (var i = 0; i < lines.length; i++) {
        var l = lines[i], f = _fence(l)
        if (fence) {
            var closes = f && f.marks.charAt(0) === fence.charAt(0) && f.marks.length >= fence.length && /^[ \t]*$/.test(f.rest)
                         && (!kept || /^ {0,3}$/.test(f.prefix))
            out.push(kept ? l : _join(l))
            if (closes) fence = null
            if (f && !kept && f.prefix !== "") trusted = false
            continue
        }
        if (f) {
            kept = trusted && f.prefix === ""
            if (f.prefix !== "") trusted = false
            fence = f.marks
            out.push(kept ? l : _join(l))
            continue
        }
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
