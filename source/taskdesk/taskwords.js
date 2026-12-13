.pragma library
// Words for tasks, shared by every screen so they say the same thing:
// the kind of a task, how often it repeats, plurals.

var DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
var DAYS_SHORT = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
var MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
var MONTHS_SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

// "1 run", "2 runs"; plural(n, "match", "matches") for odd ones
function plural(n, one, many) {
    n = n || 0
    return n + " " + (n === 1 ? one : (many || one + "s"))
}

// The kind of a task in one word: "One-off", "Project" or "Repeats"
function kindWord(ttype) {
    if (ttype === "project") return "Project"
    if (ttype === "recurring") return "Repeats"
    return "One-off"
}
// oneoff | project | recurring, from the task itself: a schedule or trigger makes it repeat
function kindKey(t) {
    t = t || {}
    if (t.schedule || t.trigger || t.ttype === "recurring") return "recurring"
    if (t.ttype === "project" || t.project) return "project"
    return "oneoff"
}
function kindOf(t) { return kindWord(kindKey(t)) }

function weekdays(s) {     // the weekday or weekdays of a weekly schedule, as a sorted list
    var w = (s || {}).weekday
    var l = Array.isArray(w) ? w.slice() : [w || 0]
    return l.map(function(x) { return parseInt(x) || 0 }).sort()
}
function joinAnd(l) {
    if (l.length <= 1) return l.join("")
    return l.slice(0, -1).join(", ") + " and " + l[l.length - 1]
}
// 31 means "the last day of the month"
function dayWord(md) {
    md = md || 1
    return md >= 31 ? "Last day" : "Day " + md
}
function quarterMonths(m) {       // 1 -> "Jan, Apr, Jul, Oct"
    m = Math.max(1, Math.min(3, m || 1))
    return [0, 3, 6, 9].map(function(o) { return MONTHS_SHORT[o + m - 1] }).join(", ")
}
function monthLen(m) { return [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][(m || 1) - 1] }

// Short: Hourly, Daily, Weekdays, Weekly, Mon and Thu, Monthly, Quarterly, Yearly, Every 3 h
function everyShort(s, tr) {
    if (tr) return tr.type === "mail" ? "On new mail" : "On new file"
    s = s || {}
    if (s.every === "hours") return (s.n || 1) > 1 ? "Every " + s.n + " h" : "Hourly"
    if (s.every === "once") return "Once"
    if (s.every === "week") {
        var w = weekdays(s)
        return w.length > 1 ? w.map(function(x) { return DAYS_SHORT[x] }).join(", ") : "Weekly"
    }
    return ({ day: "Daily", weekdays: "Weekdays", month: "Monthly", quarter: "Quarterly", year: "Yearly" })[s.every] || "Repeats"
}

// Long: "Every Monday and Thursday at 16:00", "Every quarter on the last day of Mar, Jun, Sep, Dec at 17:00"
function everyLong(s, tr, home) {
    if (tr) {
        if (tr.type === "file") return "When a new file arrives in " + String(tr.folder || "~/Downloads").replace(home || "\u0000", "~")
        return "When new mail arrives" + (tr.match ? " about " + tr.match : "")
    }
    if (!s) return "No schedule yet"
    var at = " at " + (s.at || "08:00"), md = s.monthday || 1
    if (s.every === "once") {
        var p = String(s.date || "").split("-")
        var dd = p.length === 3 ? new Date(parseInt(p[0]), parseInt(p[1]) - 1, parseInt(p[2])) : null
        return "Once" + (dd ? ", on " + DAYS[(dd.getDay() + 6) % 7] + " " + dd.getDate() + " " + MONTHS[dd.getMonth()] + " " + dd.getFullYear() : "") + at
    }
    var onDay = md >= 31 ? "on the last day" : "on day " + md
    switch (s.every) {
    case "hours": return (s.n || 1) > 1 ? "Every " + s.n + " hours" : "Every hour"
    case "weekdays": return "Every weekday" + at
    case "week": return "Every " + joinAnd(weekdays(s).map(function(x) { return DAYS[x] })) + at
    case "month": return "Every month " + onDay + at
    case "quarter": return "Every quarter " + onDay + " of " + quarterMonths(s.month) + at
    case "year":
        var m = Math.max(1, Math.min(12, s.month || 1))
        return "Every year " + (md >= monthLen(m) && md > 28 ? "on the last day of " + MONTHS[m - 1] : "on " + md + " " + MONTHS[m - 1]) + at
    }
    return "Every day" + at
}

// The next run after `after` (seconds), the same rule as next_run() in aiosd
function nextRun(s, after) {
    s = s || {}
    if (s.every === "hours") return after + Math.max(1, Math.min(s.n || 1, 24)) * 3600
    if (s.every === "once") {
        var q = String(s.date || "").split("-"), t = String(s.at || "09:00").split(":")
        if (q.length !== 3) return 0
        var ts1 = new Date(parseInt(q[0]), parseInt(q[1]) - 1, parseInt(q[2]), parseInt(t[0]) || 0, parseInt(t[1]) || 0).getTime() / 1000
        return ts1 > after + 30 ? ts1 : 0
    }
    var p = String(s.at || "08:00").split(":"), hh = parseInt(p[0]) || 0, mm = parseInt(p[1]) || 0
    var wds = weekdays(s), md = s.monthday || 1, mo = s.month || 1
    var base = new Date(after * 1000)
    for (var k = 0; k < 400; k++) {
        var day = new Date(base.getFullYear(), base.getMonth(), base.getDate() + k, hh, mm, 0)
        var ts = day.getTime() / 1000, wd = (day.getDay() + 6) % 7
        if (ts <= after + 30) continue
        if (s.every === "weekdays" && wd >= 5) continue
        if (s.every === "week" && wds.indexOf(wd) < 0) continue
        if (s.every === "month" || s.every === "quarter" || s.every === "year") {
            var len = new Date(day.getFullYear(), day.getMonth() + 1, 0).getDate()
            if (day.getDate() !== Math.min(md, len)) continue
            if (s.every === "quarter" && day.getMonth() % 3 !== mo - 1) continue
            if (s.every === "year" && day.getMonth() !== mo - 1) continue
        }
        return ts
    }
    return after + 86400
}

// ---------------------------------------------------------------- reading a repeat from a request
// A port of the common cases of parse_schedule_text() in aiosd, for a hint under the request box only:
// the service reads the request again and decides. Returns { schedule } for a repeat it can read,
// { unclear: true } when the request starts like a repeat but the service won't set one, or null.
var _DAYMAP = { monday: 0, mon: 0, tuesday: 1, tue: 1, tues: 1, wednesday: 2, wed: 2, thursday: 3, thu: 3, thur: 3, thurs: 3,
                friday: 4, fri: 4, saturday: 5, sat: 5, sunday: 6, sun: 6 }
var _PARTS = { morning: "08:00", afternoon: "14:00", evening: "18:00", night: "21:00", noon: "12:00" }
var _MONTHMAP = (function() {
    var o = {}, full = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
    full.forEach(function(m, i) { o[m] = i + 1 })
    full.forEach(function(m, i) { o[m.substring(0, 3)] = i + 1 })
    return o
})()
function _byLen(o) { return Object.keys(o).sort(function(a, b) { return b.length - a.length }).join("|") }
function _pad(n) { return (n < 10 ? "0" : "") + n }
function _clock(text, part) {   // "BAD" for a time that can't be; a bare hour follows the part of day, else 1-6 means pm
    var m = /\bat\s+(noon|midnight|(\d{1,2})(?:[:.]?(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?)(?![\d:])/.exec(text) ||
            /\b(noon|midnight)\b|\b(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)(?!\w)/.exec(text) ||
            /\b()(\d{1,2})[:.](\d{2})()\b/.exec(text)
    if (!m) return null
    if (m[1] === "noon") return "12:00"
    if (m[1] === "midnight") return "00:00"
    var raw = String(m[2] || ""), h = parseInt(raw), mi = parseInt(m[3] || "0"), ap = String(m[4] || "").replace(/\./g, "")
    if (isNaN(h)) return null
    if (ap && (h < 1 || h > 12)) return "BAD"
    if (ap === "pm" && h < 12) h += 12
    if (ap === "am" && h === 12) h = 0
    if (!ap && raw.charAt(0) !== "0" && h <= 12) {
        if ((part === "afternoon" || part === "evening" || part === "night") && h >= 1 && h < 12) h += 12
        else if (!part && h >= 1 && h <= 6) h += 12
    }
    if (h > 23 || mi > 59) return "BAD"
    return _pad(h) + ":" + _pad(mi)
}
var _UNCLEAR = /\bevery\s+(other|second|third|\d+\s*(weeks?|months?|days?|minutes?|mins?)|few|couple)\b|\bminutes?\b|\bevery\s+(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty)\s+\w+|\b\d{1,2}(st|nd|rd|th)\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tue|wed|thu|fri|sat|sun|week(day)?|working day|business day|work day)s?\b|\b(first|second|third|fourth|last)\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tue|wed|thu|fri|sat|sun|week(day)?|working day|business day)s?\b|\bexcept\b|\bbut not\b|\bfortnight(ly)?\b|\bbi-?weekly\b|\bbi-?monthly\b|\btwice\b|\b(public )?holidays?\b/
var _LEADRE = /^(please\s+|can you\s+|could you\s+|pls\s+)?((remind|ping|alert|notify|tell|send|give|show|email|text)\s+(me|us)\s+|check\s+)?/

function readRepeat(text) {
    var raw = String(text || "").trim()
    var head = raw.toLowerCase().split(/[,;\n]|:(?!\d)|\. /)[0].substring(0, 160)
    if (head.indexOf("?") >= 0 || (raw.charAt(raw.length - 1) === "?" && !_clock(head))) return null
    var lead = _LEADRE.exec(head)
    var body = lead ? head.substring(lead[0].length) : head
    if (!/^(every|each|daily|weekly|monthly|quarterly|yearly|annually|hourly|on (the )?(\d|last|first)|at \d)/.test(body)) {
        // a repeat at the end of the first sentence: "Remind me to call Mr Tan every Monday"
        var tail = /\b(every|each|daily|weekly|monthly|quarterly|yearly|annually|hourly)\b.*$|\bon\s+((mon|tues|wednes|thurs|fri|satur|sun)days)\b.*$/.exec(body)
        var reminder = !!(lead && lead[3] && /^(remind|ping|alert|notify)$/.test(lead[3]))
        if (tail && (reminder || !/\b(this|last|past|since|ago|today|yesterday|tomorrow|so far|until)\b/.test(tail[0]))) {
            var tt = tail[0]
            if (tail[2]) tt = "every " + tail[3] + "day" + tt.substring(("on " + tail[2]).length)
            return readRepeat(tt)
        }
        if (/^(on\s+)?(the\s+)?(first|second|third|fourth|last)\s+\w+\s+of\s+(every|each)\b/.test(body)) return { unclear: true }
        return null
    }
    if (/^(every|each|on|on the|at)$/.test(body.trim())) return null      // only the first word typed so far
    var times = body.match(/\b\d{1,2}([:.]\d{2})?\s*(am|pm)\b|\bat\s+\d/g) || []
    if (_UNCLEAR.test(body) || times.length > 1) return { unclear: true }
    var part = null, pl = ["morning", "afternoon", "evening", "night", "noon"]
    for (var i = 0; i < pl.length; i++) if (new RegExp("\\b" + pl[i] + "s?\\b").test(body)) { part = pl[i]; break }
    var at = _clock(body, part), m
    if (at === "BAD") return { unclear: true }
    function atOr(def) { return at || def }
    if ((m = /\bevery\s+(\d{1,3})\s+hours?\b/.exec(body))) {
        if (!(parseInt(m[1]) >= 1 && parseInt(m[1]) <= 24)) return { unclear: true }
        return { schedule: { every: "hours", n: parseInt(m[1]) } }
    }
    if (/\b(every|each)\s+hour\b|\bhourly\b/.test(body)) return { schedule: { every: "hours", n: 1 } }
    var def = part ? _PARTS[part] : "08:00"
    if (/\b(every|each)\s+(weekday|work ?day|working day|business day)s?\b/.test(body)) return { schedule: { every: "weekdays", at: atOr(def) } }
    var mw = new RegExp("\\b(" + _byLen(_MONTHMAP) + ")\\b").exec(body)
    var days = [], dre = new RegExp("\\b(" + _byLen(_DAYMAP) + ")s?\\b", "g"), dm
    while ((dm = dre.exec(body)) !== null) if (days.indexOf(_DAYMAP[dm[1]]) < 0) days.push(_DAYMAP[dm[1]])
    days.sort()
    if (mw && (mw[1] === "mar" || mw[1] === "may") && !/\d/.test(body)) mw = null
    if (days.length && !mw && /\b(every|each|on)\b/.test(body))
        return { schedule: { every: "week", weekday: days.length > 1 ? days : days[0], at: atOr(def) } }
    if (/\bweekly\b|\b(every|each)\s+week\b/.test(body))
        return { schedule: { every: "week", weekday: 0, at: atOr(def) }, note: "no day was named, so Monday" }
    var mday = /\blast day\b|\bend of (the |every |each )?(month|quarter|year)\b|\b(month|quarter|year)[- ]end\b/.test(body) ? 31 : 0
    var mons = Object.keys(_MONTHMAP).join("|")
    m = new RegExp("\\b(\\d{1,2})(st|nd|rd|th)\\b|\\b(?:on|the)\\s+(\\d{1,2})\\b(?!\\s*(am|pm|[:.]\\d))|\\b(\\d{1,2})\\s+(?=" + mons +
                   ")\\b|\\b(?:" + mons + ")\\s+(\\d{1,2})\\b(?!\\s*(am|pm|[:.]\\d))").exec(body)
    if (m && !mday) {
        mday = parseInt(m[1] || m[3] || m[5] || m[6])
        if (!(mday >= 1 && mday <= 31)) return null
    }
    if (/\bquarter(ly)?\b/.test(body)) return { schedule: { every: "quarter", monthday: mday || 1, month: mday === 31 ? 3 : 1, at: atOr("09:00") } }
    if (/\b(year|yearly|annually)\b/.test(body) || mw) {
        var mon = mw ? _MONTHMAP[mw[1]] : (mday === 31 && body.indexOf("year") >= 0 ? 12 : new Date().getMonth() + 1)
        return { schedule: { every: "year", monthday: mday || 1, month: mon, at: atOr("09:00") } }
    }
    if (/\bmonth(ly)?\b|\bmonth[- ]end\b/.test(body)) return { schedule: { every: "month", monthday: mday || 1, at: atOr("09:00") } }
    if ((m = /\b(every|each)\s+(day|morning|afternoon|evening|night)\b|\bdaily\b/.exec(body))) {
        var p2 = m[2] && _PARTS[m[2]] ? m[2] : part
        return { schedule: { every: "day", at: atOr(p2 ? _PARTS[p2] : "08:00") } }
    }
    return { unclear: true }     // it starts like a repeat, but the service won't set one from it
}

// The one-line hint under the request box, or "" when the request doesn't start like a repeat.
function repeatHint(text) {
    if (/^\s*\$ /.test(String(text || ""))) return ""      // "$ ..." runs a command, never a repeat
    var r = readRepeat(text)
    if (!r) return ""
    if (r.unclear) return "I can't read how often from this, so it runs once now. You can set the repeat in the task's window."
    var w = everyLong(r.schedule, null, "")
    return "Repeats: " + w.charAt(0).toLowerCase() + w.substring(1) + (r.note ? " (" + r.note + ")" : "") + " · the first run is now"
}
