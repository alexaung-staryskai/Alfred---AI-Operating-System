import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import "esc.js" as Esc

// Memory: the AI's notes as Markdown files in Documents/Memory, linked with [[note name]].
// Four views: Notes (list and editor), Mind map (You, tags, notes), Link graph (notes and their
// links) and Facts (what the AI sees of each note, the nightly tidy-up and task history).
// Everything stays on this computer. Forgetting a note always asks first.
Item {
    id: mp
    property string view: "notes"           // notes | map | graph | facts
    property var notes: []                  // GET /api/notes
    property string notesJson: ""
    property string folder: ""
    property var graph: ({ nodes: [], edges: [], missing: [], total: 0, hidden: 0 })
    property string graphJson: ""
    property var gpos: ({})                 // note name -> [x, y] in 0..1, from layoutGraph()
    property var mind: ({ root: "You", branches: [], total: 0, hidden: 0 })
    property var facts: []                  // GET /api/memory: each note as the AI's index has it
    property var history: []
    property bool meaning: false
    property real tidiedAt: 0
    property var report: null
    property string sel: ""                 // selected note name
    property string tierF: "all"            // all | pin | hot | warm | cold
    property string q: ""
    property var meaningHits: []
    property bool editing: false
    property bool askForget: false
    property bool showCold: false
    property string factAsk: ""             // fact id waiting for "Forget it", or "all"
    property bool askHistory: false
    property string snapOpen: ""            // test pictures: --snapshot=...:memory:THEME:mem-VIEW
    property var linkQ: null                // the name typed after [[ in the editor, or null

    // ------------------------------------------------------------ data
    readonly property var idx: {
        var m = {}
        for (var i = 0; i < notes.length; i++) m[notes[i].name.toLowerCase()] = notes[i]
        return m
    }
    readonly property var cur: idx[sel.toLowerCase()] || null
    function note(name) { return idx[String(name || "").toLowerCase()] || null }
    // v0.8.2: who a note came from (a file's own settings lines are never taken)
    function srcWords(s) {
        return s === "you" ? "you wrote it" : s === "merged" ? "merged by the tidy-up" : s === "file" ? "from a file in your Memory folder"
             : s === "ai-outside" ? "the AI learned it after reading outside text" : "the AI learned it"
    }
    function srcChip(s) { return s === "you" ? "You wrote" : s === "file" ? "From a file" : s === "ai-outside" ? "AI learned · outside text" : "AI learned" }
    function tierRank(t) { return t === "hot" ? 0 : t === "cold" ? 2 : 1 }
    function tierDot(t) { return t === "hot" ? (app.th.helm ? app.th.c1 : app.th.amber) : t === "cold" ? app.th.muted : app.th.accent }
    function tierName(t) { return t === "hot" ? "Always in mind" : t === "cold" ? "Archive" : "Looked up when needed" }
    function backlinks(name) {
        var l = String(name).toLowerCase()
        return notes.filter(function(n) { return n.name.toLowerCase() !== l && n.links.some(function(x) { return x.toLowerCase() === l }) })
    }
    function outlinks(n) {
        if (!n) return []
        var out = []
        n.links.forEach(function(x) { var t = mp.note(x); if (t && t.name !== n.name && out.indexOf(t) < 0) out.push(t) })
        return out
    }
    function missing(n) { return n ? n.links.filter(function(x) { return !mp.note(x) }) : [] }
    function factFor(name) {
        var f = name + ".md"
        for (var i = 0; i < facts.length; i++) if (facts[i].file === f) return facts[i]
        return null
    }
    function plain(body) { return String(body || "").replace(/\[\[([^\]\n|]+)(\|([^\]\n]*))?\]\]/g, function(m, a, b, c) { return c || a }) }
    function bare(body) {          // the text without Markdown marks, for short summaries
        return plain(body).split("\n").map(function(l) { return l.trim().replace(/^([^:\n]{1,80}:\s)?(#{1,6}|[-*+>]|\d+\.)\s+/, "$1").replace(/\*\*|`/g, "") })
                          .filter(function(l) { return l }).join("\n")
    }
    function firstLine(body) {      // first line of text, skipping headings, without Markdown marks
        var ls = plain(body).split("\n").map(function(l) { return l.trim() }).filter(function(l) { return l })
        var txt = ls.filter(function(l) { return !/^#{1,6}\s/.test(l) })
        var l = txt.length ? txt[0] : ls.length ? ls[0] : ""
        return l.replace(/^(#{1,6}|[-*+>]|\d+\.)\s+/, "").replace(/[*`]/g, "") || "Empty note"
    }
    function when(ts) {
        if (!ts) return ""
        var d = new Date(ts * 1000), today = new Date()
        return d.toDateString() === today.toDateString() ? "today " + Qt.formatTime(d, "hh:mm") : Qt.formatDate(d, "d MMM")
    }
    // The note's Markdown drawn as rich text: headings, lists, bold, italic, code, and
    // [[links]] and #tags as links the reader can click (a link to a missing note makes it).
    function esc(t) { return Esc.esc(t) }     // v0.8.2: the shared escape (esc.js)
    function inline(t) {
        var acc = String(app.th.accent), muted = String(app.th.muted)
        var keep = []
        var put = function(html) { keep.push(html); return "\u0001" + (keep.length - 1) + "\u0002" }
        t = t.replace(/`([^`]+)`/g, function(m, c) { return put("<span style=\"font-family:'" + app.th.mono + "'\">" + mp.esc(c) + "</span>") })
        t = t.replace(/\[\[([^\]\n|]{1,80})(?:\|([^\]\n]*))?\]\]/g, function(m, name, alias) {
            var n = name.trim(), label = mp.esc((alias || name).trim())
            return put(mp.note(n) ? "<a href=\"note:" + encodeURIComponent(n) + "\" style=\"color:" + acc + "; text-decoration:none\"><b>" + label + "</b></a>"
                                  : "<a href=\"new:" + encodeURIComponent(n) + "\" style=\"color:" + muted + "\"><i>" + label + "</i></a>")
        })
        t = t.replace(/\[([^\]\n]+)\]\(([^)\s]+)\)/g, function(m, label, url) { return put("<u>" + mp.esc(label) + "</u>") })
        t = mp.esc(t)
        t = t.replace(/(^|\s)#([A-Za-z][\w-]{1,30})/g, function(m, pre, tag) { return pre + "<a href=\"tag:" + tag + "\" style=\"color:" + acc + "; text-decoration:none\">#" + tag + "</a>" })
        t = t.replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>").replace(/(^|[^*])\*([^*\s][^*]*)\*/g, "$1<i>$2</i>").replace(/(^|\s)_([^_]+)_/g, "$1<i>$2</i>")
        return t.replace(/\u0001(\d+)\u0002/g, function(m, i) { return keep[+i] })
    }
    function toHtml(body) {
        var out = [], code = false
        String(body || "").replace(/\s+$/, "").split("\n").forEach(function(l) {
            if (/^\s*```/.test(l)) { code = !code; return }
            if (code) { out.push("<span style=\"font-family:'" + app.th.mono + "'\">" + (mp.esc(l) || "&nbsp;") + "</span>"); return }
            var h = l.match(/^(#{1,6})\s+(.*)$/)
            if (h) { out.push("<span style=\"font-size:" + app.fs([0, 22, 19, 17, 16, 15, 15][h[1].length]) + "px\"><b>" + mp.inline(h[2]) + "</b></span>"); return }
            var b = l.match(/^(\s*)[-*+]\s+(\[( |x)\]\s+)?(.*)$/)
            if (b) { out.push("&nbsp;".repeat(2 + b[1].length * 2) + (b[2] ? (b[3] === "x" ? "\u2611" : "\u2610") : "\u2022") + "&nbsp;&nbsp;" + mp.inline(b[4])); return }
            var qt = l.match(/^>\s?(.*)$/)
            if (qt) { out.push("<span style=\"color:" + String(app.th.muted) + "\">\u2502&nbsp;" + mp.inline(qt[1]) + "</span>"); return }
            out.push(mp.inline(l))
        })
        return out.join("<br>")
    }
    function openLink(link) {
        var i = link.indexOf(":"), kind = link.substring(0, i), v = decodeURIComponent(link.substring(i + 1))
        if (kind === "note") pick(v)
        else if (kind === "tag") { qf.value = "#" + v; q = "#" + v }
        else if (kind === "new") newNote(v)
    }

    readonly property var counts: {
        var c = { all: notes.length, pin: 0, hot: 0, warm: 0, cold: 0 }
        notes.forEach(function(n) { c[n.tier] = (c[n.tier] || 0) + 1; if (n.pinned) c.pin++ })
        return c
    }
    readonly property var shown: {
        var words = q.trim().toLowerCase().split(/\s+/).filter(function(w) { return w })
        var hits = meaningHits
        return notes.filter(function(n) {
            if (tierF === "pin" ? !n.pinned : (tierF !== "all" && n.tier !== tierF)) return false
            if (!words.length) return true
            var hay = (n.name + " " + n.body).toLowerCase()
            return words.every(function(w) { return hay.indexOf(w) >= 0 }) || hits.indexOf(n.name) >= 0
        })
    }

    function load() {
        app.api("GET", "/api/notes", null, function(o) {
            if (!o || !o.notes) return
            mp.folder = o.folder || ""
            var s = JSON.stringify(o.notes)
            if (s !== mp.notesJson) {
                mp.notesJson = s
                mp.notes = o.notes.slice().sort(function(a, b) {
                    return (b.pinned - a.pinned) || (mp.tierRank(a.tier) - mp.tierRank(b.tier)) || a.name.localeCompare(b.name)
                })
            }
            if (!mp.cur && mp.notes.length) mp.sel = mp.notes[0].name
        })
        app.api("GET", "/api/notes/graph", null, function(o) {
            if (!o || !o.nodes) return
            var s = JSON.stringify(o)
            if (s !== mp.graphJson) { mp.graphJson = s; mp.graph = o; mp.relayout() }
        })
        app.api("GET", "/api/notes/mindmap", null, function(o) { if (o && o.branches && JSON.stringify(o) !== JSON.stringify(mp.mind)) mp.mind = o })
        app.api("GET", "/api/memory", null, function(o) {
            if (!o) return
            mp.facts = o.notes || []; mp.history = o.history || []
            mp.meaning = !!o.meaning; mp.tidiedAt = o.consolidated_at || 0; mp.report = o.report
        })
    }
    onVisibleChanged: if (visible) load()
    Timer { interval: 5000; running: mp.visible && !mp.editing; repeat: true; onTriggered: mp.load() }
    Timer {
        id: meaningTimer; interval: 400
        onTriggered: {
            var t = mp.q.trim()
            if (t.length < 3 || t.charAt(0) === "#") { mp.meaningHits = []; return }
            app.api("GET", "/api/memory/search?q=" + encodeURIComponent(t), null, function(o) {
                if (!o || t !== mp.q.trim()) return
                mp.meaningHits = (o.notes || []).filter(function(r) { return r.file }).map(function(r) { return String(r.file).replace(/\.md$/, "") })
            })
        }
    }
    onQChanged: { meaningHits = []; meaningTimer.restart() }
    onShowColdChanged: relayout()

    Component.onCompleted: {
        var a = Qt.application.arguments
        for (var i = 0; i < a.length; i++)
            if (String(a[i]).indexOf("--snapshot=") === 0) snapOpen = String(a[i]).split(":")[4] || ""
        var v = snapOpen.indexOf("mem-") === 0 ? snapOpen.substring(4) : ""
        if (["map", "graph", "facts"].indexOf(v) >= 0) view = v
        if (v === "edit" || v === "forget" || v === "link") snapTimer.start()
    }
    Timer {      // test pictures: open the editor or the "are you sure" step after the notes load
        id: snapTimer; interval: 1600
        onTriggered: {
            if (mp.snapOpen === "mem-forget") { mp.askForget = true; return }
            mp.startEdit()
            if (mp.snapOpen === "mem-link") { ed.cursorPosition = ed.length; ed.insert(ed.length, "\nSee [[ho"); ed.cursorPosition = ed.length }
        }
    }

    // ------------------------------------------------------------ actions
    function pick(name) {
        if (editing && cur && name !== cur.name) save(name)
        else { sel = name; askForget = false }
    }
    function startEdit() {
        if (!cur) return
        titleEd.value = cur.name; ed.text = cur.body; editing = true; askForget = false
        ed.forceActiveFocus()
    }
    function save(thenPick) {
        var c = cur
        if (!c) { editing = false; return }
        var newName = titleEd.value.trim(), body = ed.text
        var done = function(name) {
            app.api("POST", "/api/notes/note", { name: name, body: body }, function(o) {
                if (!o || !o.ok) return
                mp.editing = false
                mp.sel = thenPick || o.name
                mp.load()
            })
        }
        if (newName && newName !== c.name)
            app.api("POST", "/api/notes/rename", { old: c.name, "new": newName }, function(o) { if (o && o.ok) done(o.name) })
        else if (body !== c.body) done(c.name)
        else { editing = false; if (thenPick) sel = thenPick }
    }
    // [[ in the editor offers the notes whose names match what follows it
    readonly property var linkHits: {
        if (linkQ === null || !editing) return []
        var t = String(linkQ).toLowerCase(), me = cur ? cur.name : ""
        var starts = [], has = []
        notes.forEach(function(n) {
            var l = n.name.toLowerCase()
            if (n.name === me) return
            if (l.indexOf(t) === 0) starts.push(n); else if (l.indexOf(t) > 0) has.push(n)
        })
        return starts.concat(has).slice(0, 6)
    }
    function findLinkQ() {
        var m = ed.text.substring(0, ed.cursorPosition).match(/\[\[([^\]\n|]{0,60})$/)
        linkQ = m ? m[1] : null
    }
    function putLink(name) {
        var pos = ed.cursorPosition, m = ed.text.substring(0, pos).match(/\[\[([^\]\n|]{0,60})$/)
        if (!m) return
        var start = pos - m[1].length, closed = ed.text.substring(pos, pos + 2) === "]]"
        ed.remove(start, pos)
        ed.insert(start, name + (closed ? "" : "]]"))
        ed.cursorPosition = start + name.length + 2
        linkQ = null
    }
    function newNote(name) {
        app.api("POST", "/api/notes/note", { name: name || "New note", body: "", "new": true }, function(o) {
            if (!o || !o.ok) return
            mp.editing = false; mp.view = "notes"; mp.tierF = "all"; qf.value = ""; mp.q = ""
            mp.notesJson = ""
            app.api("GET", "/api/notes", null, function(r) {
                if (r && r.notes) mp.notes = r.notes.slice().sort(function(a, b) { return (b.pinned - a.pinned) || (mp.tierRank(a.tier) - mp.tierRank(b.tier)) || a.name.localeCompare(b.name) })
                mp.sel = o.name; mp.startEdit(); mp.load()
            })
        })
    }
    function setNote(fields) {
        var c = cur
        if (!c) return
        var b = { name: c.name, body: c.body }
        for (var k in fields) b[k] = fields[k]
        app.api("POST", "/api/notes/note", b, function() { mp.load() })
    }
    function forget() {
        var c = cur
        if (!c) return
        app.api("DELETE", "/api/notes/note?name=" + encodeURIComponent(c.name), null, function(o) {
            if (!o || !o.ok) return
            app.say("Forgot “" + c.name + "”")
            mp.askForget = false; mp.editing = false; mp.sel = ""; mp.notesJson = ""; mp.load()
        })
    }
    function show(v) { if (editing) save(); view = v; askForget = false }

    // ------------------------------------------------------------ layouts
    // Link graph: a small force layout (pull along links, push apart), kept between loads.
    function relayout() {
        var g = graph, cold = showCold, keep = sel
        var all = (g.nodes || []).filter(function(n) { return cold || n.tier !== "cold" || n.id === keep })
        var vis = {}
        all.forEach(function(n) { vis[n.id] = true })
        var linked = {}
        ;(g.edges || []).forEach(function(e) { if (vis[e.from] && vis[e.to]) { linked[e.from] = true; linked[e.to] = true } })
        var nodes = all.filter(function(n) { return linked[n.id] })
        var alone = all.filter(function(n) { return !linked[n.id] })     // notes without links
        var n = nodes.length, pos = {}
        var ring = alone.length > 6 || (alone.length && !n)
        alone.forEach(function(nd, i) {     // a few: a row at the bottom; more: a ring around the linked notes
            if (!ring) { pos[nd.id] = [alone.length === 1 ? 1 : i / (alone.length - 1), 1.08]; return }
            var a = Math.PI / 2 + 2 * Math.PI * i / alone.length
            pos[nd.id] = [0.5 + 0.5 * Math.cos(a), 0.5 + 0.5 * Math.sin(a)]
        })
        if (!n) { gpos = pos; return }
        var A = (area.width > 100 && area.height > 100) ? area.width / area.height : 1.2, ix = {}, P = []
        for (var i = 0; i < n; i++) {
            ix[nodes[i].id] = i
            var a = 2 * Math.PI * i / n
            P.push({ x: A / 2 + 0.45 * A * Math.cos(a), y: 0.5 + 0.45 * Math.sin(a), dx: 0, dy: 0 })
        }
        var E = []
        ;(g.edges || []).forEach(function(e) { var s = ix[e.from], t = ix[e.to]; if (s !== undefined && t !== undefined) E.push([s, t]) })
        var k = Math.sqrt(A / n) * 1.1, temp = 0.15, rounds = n > 80 ? 140 : 260
        for (var it = 0; it < rounds; it++) {
            for (i = 0; i < n; i++) { P[i].dx = 0; P[i].dy = 0 }
            for (i = 0; i < n; i++) for (var j = i + 1; j < n; j++) {
                var dx = P[i].x - P[j].x, dy = P[i].y - P[j].y, d = Math.max(0.01, Math.sqrt(dx * dx * 0.45 + dy * dy)), f = k * k / d
                P[i].dx += dx / d * f; P[i].dy += dy / d * f; P[j].dx -= dx / d * f; P[j].dy -= dy / d * f
            }
            for (var m = 0; m < E.length; m++) {
                var p = P[E[m][0]], q2 = P[E[m][1]]
                dx = p.x - q2.x; dy = p.y - q2.y; d = Math.max(0.01, Math.sqrt(dx * dx + dy * dy)); f = d * d / k
                p.dx -= dx / d * f; p.dy -= dy / d * f; q2.dx += dx / d * f; q2.dy += dy / d * f
            }
            for (i = 0; i < n; i++) {
                var grav = k * (0.35 + n / 50)
                P[i].dx += (A / 2 - P[i].x) * grav; P[i].dy += (0.5 - P[i].y) * grav
                var l = Math.sqrt(P[i].dx * P[i].dx + P[i].dy * P[i].dy)
                if (l > 0) { var s2 = Math.min(l, temp) / l; P[i].x += P[i].dx * s2; P[i].y += P[i].dy * s2 }
            }
            temp = Math.max(0.003, temp * 0.97)
        }
        var x0 = 1e9, x1 = -1e9, y0 = 1e9, y1 = -1e9
        P.forEach(function(p) { x0 = Math.min(x0, p.x); x1 = Math.max(x1, p.x); y0 = Math.min(y0, p.y); y1 = Math.max(y1, p.y) })
        var sc = ring ? 0.66 : 1, off = ring ? 0.17 : 0, sy = alone.length && !ring ? 0.9 : sc
        for (i = 0; i < n; i++) pos[nodes[i].id] = [off + sc * (P[i].x - x0) / Math.max(0.001, x1 - x0), off + sy * (P[i].y - y0) / Math.max(0.001, y1 - y0)]
        gpos = pos
    }
    function graphLayout(w, h) {
        var out = { nodes: [], edges: [], pills: true }
        if (w < 80 || h < 80) return out
        var pos = gpos, names = Object.keys(pos), pills = names.length <= 45
        out.pills = pills
        var mx = pills ? 78 : 40, my = pills ? 24 : 16
        var at = {}
        var near = {}
        if (cur) { near[cur.name] = true; outlinks(cur).concat(backlinks(cur.name)).forEach(function(n) { near[n.name] = true }) }
        ;(graph.nodes || []).forEach(function(nd) {
            var p = pos[nd.id]
            if (!p) return
            var x = mx + p[0] * (w - 2 * mx), y = Math.min(h - 30, my + p[1] * (h - 2 * my))
            at[nd.id] = [x, y]
            out.nodes.push({ kind: nd.id === sel ? "root" : nd.degree >= 4 ? "hub" : "note", label: nd.id, tier: nd.tier, pinned: nd.pinned,
                             x: x, y: y, degree: nd.degree, labelled: pills || nd.id === sel, named: !!near[nd.id] || nd.degree >= 6 })
        })
        if (pills) {     // push labels apart so none covers another
            var ns = out.nodes
            spread(ns, w, h)
            ns.forEach(function(nd) { at[nd.label] = [nd.x, nd.y] })
        } else out.nodes.forEach(function(nd) {     // keep the selected pill inside
            if (!nd.labelled) return
            var hw = Math.min(95, nd.label.length * app.fs(15) * 0.3 + 20)
            nd.x = Math.max(hw, Math.min(w - hw, nd.x)); nd.y = Math.max(20, Math.min(h - 46, nd.y)); at[nd.label] = [nd.x, nd.y]
        })
        ;(graph.edges || []).forEach(function(e) {
            var a = at[e.from], b = at[e.to]
            if (!a || !b) return
            var hot = e.from === sel || e.to === sel
            out.edges.push({ x1: a[0], y1: a[1], x2: b[0], y2: b[1], color: hot ? app.th.accent : app.th.muted, w: hot ? 2 : 1.2, a: hot ? 0.9 : 0.5 })
        })
        return out
    }
    // Mind map: You in the middle, one branch per tag, the notes around their tag.
    function mindLayout(w, h) {
        var out = { nodes: [], edges: [] }
        if (w < 80 || h < 80) return out
        var cold = showCold, keep = sel
        var br = (mind.branches || []).map(function(b) {
            return { label: b.label, notes: b.notes.filter(function(nm) { var n = mp.note(nm); return cold || !n || n.tier !== "cold" || nm === keep }) }
        }).filter(function(b) { return b.notes.length })
        var total = 0
        br.forEach(function(b) { total += b.notes.length })
        var many = total > 14, crowd = total > 30     // crowd: notes become dots, named when picked or pinned
        var cx = w / 2, cy = h / 2 - 8
        var rx1 = w * 0.2, ry1 = h * 0.2, rx2 = w / 2 - 82, ry2 = h / 2 - 36
        var root = { kind: "root", label: mind.root || "You", x: cx, y: cy, fixed: true }
        var tags = [], leaves = []
        var pad = Math.max(1, total * 0.05), whole = Math.max(1, total + pad * br.length)     // small tags still get room
        var a0 = -Math.PI / 2 - (br.length ? Math.PI * (br[0].notes.length + pad) / whole : 0)
        br.forEach(function(b, i) {
            var span = 2 * Math.PI * (b.notes.length + pad) / whole
            var am = a0 + span / 2
            var col = app.th.series[i % app.th.series.length]
            var t = { kind: "branch", label: b.label, x: cx + rx1 * Math.cos(am), y: cy + ry1 * Math.sin(am), color: col,
                      tag: b.label !== "other" && b.label !== "pinned", count: crowd ? b.notes.length : 0, kids: [] }
            tags.push(t)
            b.notes.forEach(function(nm, j) {
                var a = a0 + span * (j + 0.5) / b.notes.length
                var r = crowd ? [1, 0.87, 0.74][j % 3] : many && (j % 2) ? 0.78 : 1
                var n = mp.note(nm)
                var leaf = { kind: "note", label: nm, tier: n ? n.tier : "warm", pinned: n ? n.pinned : false,
                             x: cx + rx2 * r * Math.cos(a), y: cy + ry2 * r * Math.sin(a), color: col,
                             labelled: !crowd || nm === keep, named: crowd && n && n.pinned, degree: 1 }
                t.kids.push(leaf); leaves.push(leaf)
            })
            a0 += span
        })
        spread([root].concat(tags).concat(crowd ? [] : leaves), w, h)       // labels never cover each other
        tags.forEach(function(t) {
            out.edges.push({ x1: cx, y1: cy, x2: t.x, y2: t.y, color: t.color, w: 3, a: 0.8 })
            t.kids.forEach(function(l) { out.edges.push({ x1: t.x, y1: t.y, x2: l.x, y2: l.y, color: t.color, w: 1.5, a: 0.55 }) })
        })
        out.nodes = [root].concat(leaves).concat(tags)
        return out
    }
    // Push labelled nodes apart until none covers another; nodes with fixed: true stay put.
    function spread(ns, w, h) {
        var px = app.fs(12) * 0.56
        ns.forEach(function(nd) {
            var txt = nd.kind === "branch" ? nd.label.length + 1 + (nd.count ? String(nd.count).length + 1 : 0) : nd.label.length
            nd.hw = Math.min(150, txt * px * (nd.kind === "note" ? 1 : 1.15) + 30) / 2 + 5; nd.hh = (nd.kind === "note" ? 26 : nd.kind === "root" ? 38 : 30) / 2 + 4
        })
        for (var r = 0; r < 80; r++) {
            var moved = false
            for (var i = 0; i < ns.length; i++) for (var j = i + 1; j < ns.length; j++) {
                var a = ns[i], b = ns[j], ox = a.hw + b.hw - Math.abs(a.x - b.x), oy = a.hh + b.hh - Math.abs(a.y - b.y)
                if (ox <= 0 || oy <= 0) continue
                moved = true
                var fa = a.fixed ? 0 : b.fixed ? 2 : 1, fb = 2 - fa
                if (ox * 0.35 < oy) { var sx = (a.x < b.x ? -1 : 1) * Math.min(ox, 12) / 2; a.x += sx * fa; b.x -= sx * fb }
                else { var sy = (a.y < b.y ? -1 : 1) * Math.min(oy, 12) / 2; a.y += sy * fa; b.y -= sy * fb }
            }
            ns.forEach(function(nd) { nd.x = Math.max(nd.hw, Math.min(w - nd.hw, nd.x)); nd.y = Math.max(nd.hh, Math.min(h - 26 - nd.hh, nd.y)) })
            if (!moved) break
        }
    }

    function inkOn(c) { c = Qt.lighter(c, 1.0); return (0.299 * c.r + 0.587 * c.g + 0.114 * c.b) > 0.6 ? "#120E0A" : "#ffffff" }
    function css(c, a) { c = Qt.lighter(c, 1.0); return "rgba(" + Math.round(c.r * 255) + "," + Math.round(c.g * 255) + "," + Math.round(c.b * 255) + "," + (a === undefined ? c.a : a) + ")" }

    // ------------------------------------------------------------ small parts
    component Card: Rectangle {         // a card that fills what the layout gives it
        property color stripe: app.th.c1
        color: app.th.card; radius: app.th.cardRadius
        border.width: 1; border.color: app.th.helm ? app.th.line : app.th.cardLine
        Rectangle { visible: app.th.helm; width: 6; height: parent.height; color: parent.stripe }
    }
    component Dot: Rectangle { property color c: app.th.accent; width: 9; height: 9; radius: 4.5; color: c }
    component Small: Text { textFormat: Text.PlainText; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted; wrapMode: Text.WordWrap }
    component Head: Text { textFormat: Text.PlainText;
        font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.Bold; font.letterSpacing: 1
        color: app.th.helm ? app.th.c1 : app.th.muted; font.capitalization: Font.AllUppercase
    }
    component Tab: Rectangle {          // view switch, tier and filter pills
        id: tb
        property string text: ""
        property bool on: false
        property bool filled: true
        property color dot: "transparent"
        signal clicked()
        implicitHeight: 30; implicitWidth: tbl.implicitWidth + 20
        radius: app.th.hud ? 2 : app.th.helm ? 4 : 15
        color: on && filled ? app.th.primary : on ? app.th.soft : tma.containsMouse ? app.th.hover : (filled ? app.th.card : "transparent")
        border.width: 1; border.color: on ? (filled ? app.th.primary : app.th.accent) : app.th.line
        Row {
            id: tbl; anchors.centerIn: parent; spacing: 6
            Rectangle { visible: tb.dot !== Qt.color("transparent"); width: 8; height: 8; radius: 4; color: tb.dot; anchors.verticalCenter: parent.verticalCenter }
            Text { textFormat: Text.PlainText; text: app.th.up(tb.text); font.family: app.th.font; font.pixelSize: app.fs(12); font.letterSpacing: app.th.caps ? 0.8 : 0
                   font.weight: tb.on ? Font.Bold : Font.DemiBold; color: tb.on && tb.filled ? app.th.inkAccent : app.th.text }
        }
        MouseArea { id: tma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: tb.clicked() }
    }
    component LinkRow: Rectangle {      // a note in "Linked from" and "Links to"
        id: lr
        property var n: null
        Layout.fillWidth: true; implicitHeight: 26; radius: app.th.radius
        color: lrm.containsMouse ? app.th.hover : "transparent"
        Row {
            anchors.verticalCenter: parent.verticalCenter; x: 4; spacing: 7
            Dot { c: mp.tierDot(lr.n ? lr.n.tier : "warm"); anchors.verticalCenter: parent.verticalCenter; width: 8; height: 8 }
            Text { textFormat: Text.PlainText; text: lr.n ? lr.n.name : ""; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text; width: lr.width - 24; elide: Text.ElideRight }
        }
        MouseArea { id: lrm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: if (lr.n) mp.pick(lr.n.name) }
    }
    component MapNode: Rectangle {      // a node on the mind map or the link graph
        id: mn
        property var d: ({})
        readonly property bool picked: d.kind !== "branch" && d.label === mp.sel
        readonly property bool big: d.kind === "root"
        readonly property bool pill: d.labelled !== false
        x: d.x - width / 2; y: d.y - height / 2
        z: picked ? 3 : big ? 2 : 1
        width: pill ? Math.min(big ? 190 : 150, mnr.implicitWidth + (big ? 30 : 18)) : 8 + Math.min(10, (d.degree || 0) * 2)
        height: pill ? (big ? 38 : d.kind === "branch" || d.kind === "hub" ? 30 : 26) : width
        radius: pill ? (big ? (app.th.caps ? app.th.radius : height / 2) : app.th.radius) : width / 2
        color: !pill ? mp.tierDot(d.tier) : big ? app.th.primary : d.kind === "branch" ? d.color : mnm.containsMouse ? app.th.hover : app.th.card
        border.width: picked ? 2 : 1
        border.color: picked ? app.th.accent : d.kind === "branch" ? d.color : app.th.line
        Rectangle {     // selection halo
            visible: mn.picked && !mn.big; anchors.fill: parent; anchors.margins: -4; radius: parent.radius + 4
            color: "transparent"; border.width: 2; border.color: Qt.rgba(app.th.accent.r, app.th.accent.g, app.th.accent.b, 0.35)
        }
        Row {
            id: mnr; visible: mn.pill; anchors.centerIn: parent; spacing: 6
            Rectangle { visible: mn.d.kind === "note" || mn.d.kind === "hub" || (mn.big && mn.d.tier !== undefined)
                        width: 8; height: 8; radius: 4; color: mn.big ? app.th.inkAccent : mp.tierDot(mn.d.tier); anchors.verticalCenter: parent.verticalCenter }
            Text { textFormat: Text.PlainText;
                text: mn.d.kind === "branch" ? (mn.d.tag ? "#" + mn.d.label : mn.d.label === "other" ? "No tag" : "Pinned") + (mn.d.count ? " " + mn.d.count : "") : (mn.d.label || "")
                width: Math.min(implicitWidth, (mn.big ? 190 : 150) - 34); elide: Text.ElideRight
                font.family: app.th.font; font.pixelSize: app.fs(mn.big ? 15 : mn.d.kind === "note" ? 12 : 13)
                font.weight: mn.big || mn.d.kind !== "note" ? Font.Bold : Font.Normal
                color: mn.big ? app.th.inkAccent : mn.d.kind === "branch" ? mp.inkOn(mn.d.color) : app.th.text
            }
        }
        Text { textFormat: Text.PlainText;          // label beside a dot in a big graph
            visible: !mn.pill && !!mn.d.named; x: parent.width + 4; anchors.verticalCenter: parent.verticalCenter
            text: mn.d.label || ""; font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted
        }
        MouseArea {
            id: mnm; anchors.fill: parent; anchors.margins: mn.pill ? 0 : -4; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
            onClicked: {
                if (mn.d.kind === "branch") { if (mn.d.tag) { qf.value = "#" + mn.d.label; mp.q = qf.value; mp.show("notes") } }
                else if (mn.d.label !== (mp.mind.root || "You") || mp.note(mn.d.label)) mp.pick(mn.d.label)
            }
            onDoubleClicked: if (mn.d.kind !== "branch" && mp.note(mn.d.label)) { mp.pick(mn.d.label); mp.show("notes") }
        }
        ToolTip.visible: mnm.containsMouse && !mn.pill; ToolTip.text: mn.d.label || ""; ToolTip.delay: 300
    }

    Shortcut { sequence: StandardKey.Save; enabled: mp.visible && mp.editing; onActivated: mp.save() }

    // ------------------------------------------------------------ the page
    RowLayout {
        anchors.fill: parent; anchors.leftMargin: 20; anchors.rightMargin: 20; anchors.topMargin: 14; anchors.bottomMargin: 8
        spacing: 14

        // ---------------- left: views, search, tiers, notes
        ColumnLayout {
            Layout.preferredWidth: 270; Layout.maximumWidth: 270; Layout.fillHeight: true; spacing: 8
            RowLayout {
                Layout.fillWidth: true; spacing: 8
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: app.th.up("Memory"); font.family: app.th.font; font.pixelSize: app.fs(app.th.hud ? 15 : app.th.helm ? 20 : 22)
                       font.weight: Font.Bold; font.letterSpacing: app.th.caps ? 2 : 0; color: app.th.text }
                Btn { small: true; kind: "primary"; text: "New note"; onClicked: mp.newNote("") }
            }
            RowLayout {
                Layout.fillWidth: true; spacing: 4
                Repeater {
                    model: [["notes", "Notes"], ["map", "Mind map"], ["graph", "Link graph"]]
                    Tab { Layout.fillWidth: true; text: modelData[1]; on: mp.view === modelData[0]; onClicked: mp.show(modelData[0]) }
                }
            }
            Field {
                id: qf; Layout.fillWidth: true; placeholder: mp.meaning ? "Search words or meaning" : "Search words"
                onEdited: function(v) { mp.q = v }
            }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 1
                Repeater {
                    model: [["all", "All notes"], ["pin", "Pinned"], ["hot", "Always in mind"], ["warm", "Looked up when needed"], ["cold", "Archive"]]
                    delegate: Rectangle {
                        Layout.fillWidth: true; implicitHeight: 27; radius: app.th.radius
                        color: mp.tierF === modelData[0] ? app.th.soft : trm.containsMouse ? app.th.hover : "transparent"
                        RowLayout {
                            anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8; spacing: 8
                            Dot { c: modelData[0] === "all" ? app.th.text : modelData[0] === "pin" ? mp.tierDot("hot") : mp.tierDot(modelData[0])
                                  opacity: modelData[0] === "pin" ? 0.6 : 1 }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: modelData[1]; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text
                                   font.weight: mp.tierF === modelData[0] ? Font.Bold : Font.Normal }
                            Text { textFormat: Text.PlainText; text: mp.counts[modelData[0]] || 0; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                        }
                        MouseArea { id: trm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: mp.tierF = modelData[0] }
                    }
                }
            }
            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: app.th.line }
            ListView {
                id: list
                Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                model: mp.shown
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { policy: list.contentHeight > list.height ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff }
                delegate: Rectangle {
                    id: row
                    required property var modelData
                    readonly property bool picked: modelData.name === mp.sel && mp.view !== "facts"
                    width: list.width; implicitHeight: rc.implicitHeight + 12
                    color: picked ? app.th.soft : lrma.containsMouse ? app.th.hover : "transparent"
                    Rectangle { width: 3; height: parent.height; color: row.picked ? app.th.accent : "transparent" }
                    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: app.th.line; opacity: 0.6 }
                    ColumnLayout {
                        id: rc; x: 10; y: 6; width: parent.width - 18; spacing: 1
                        RowLayout {
                            Layout.fillWidth: true; spacing: 6
                            Dot { c: mp.tierDot(row.modelData.tier); width: 8; height: 8 }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: row.modelData.name; elide: Text.ElideRight
                                   font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
                            Text { visible: row.modelData.pinned; text: "Pinned"; font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                        }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: mp.firstLine(row.modelData.body); elide: Text.ElideRight
                               font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                    }
                    MouseArea { id: lrma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: { mp.pick(row.modelData.name); if (mp.view === "facts") mp.show("notes") } }
                }
                Text { textFormat: Text.PlainText;
                    visible: list.count === 0; width: list.width; y: 10; wrapMode: Text.WordWrap
                    text: mp.notes.length === 0 ? "No notes yet. Press New note, or say \"remember that ...\" in the bar."
                          : "No note matches." + (mp.meaning ? " Search also looks at meaning, so try other words." : "")
                    font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted
                }
            }
            Tab {
                Layout.fillWidth: true; filled: false; on: mp.view === "facts"; text: "What the AI remembers"
                onClicked: mp.show("facts")
            }
        }

        // ---------------- middle: the note, a map or the facts
        Card {
            id: noteCard
            visible: mp.view === "notes"
            Layout.fillWidth: true; Layout.fillHeight: true; stripe: app.th.c2
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 16; anchors.leftMargin: app.th.helm ? 22 : 20; anchors.rightMargin: 20; spacing: 10
                Text { textFormat: Text.PlainText; visible: !mp.cur; text: mp.notes.length ? "Pick a note on the left." : "No notes yet."; font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.muted }
                RowLayout {
                    visible: !!mp.cur; Layout.fillWidth: true; spacing: 8
                    Field { id: titleEd; visible: mp.editing; Layout.fillWidth: true; font.pixelSize: app.fs(18); font.weight: Font.Bold; implicitHeight: 38
                            onAccepted: ed.forceActiveFocus() }
                    Text { textFormat: Text.PlainText; visible: !mp.editing; Layout.fillWidth: true; text: mp.cur ? mp.cur.name : ""; elide: Text.ElideRight
                           font.family: app.th.font; font.pixelSize: app.fs(22); font.weight: Font.Bold; color: app.th.text }
                    Btn { small: true; kind: mp.cur && mp.cur.pinned ? "amber" : "normal"; text: mp.cur && mp.cur.pinned ? "Pinned" : "Pin"
                          onClicked: mp.setNote({ pinned: !mp.cur.pinned }) }
                    Btn { small: true; visible: !mp.editing && !!(mp.cur && mp.cur.file); text: "Open in editor"     // v0.8: the Markdown editor
                          onClicked: app.openEditor({ note: mp.cur.file }) }
                    Btn { small: true; kind: "ghost"; visible: mp.editing; text: "Cancel"; onClicked: mp.editing = false }
                    Btn { small: true; kind: "primary"; text: mp.editing ? "Save" : "Edit"; onClicked: mp.editing ? mp.save() : mp.startEdit() }
                }
                RowLayout {
                    visible: !!mp.cur; Layout.fillWidth: true; spacing: 8
                    Rectangle {
                        readonly property bool you: !mp.cur || mp.cur.source === "you"
                        implicitHeight: 22; implicitWidth: srct.implicitWidth + 16; radius: app.th.caps ? app.th.radius : 11
                        color: you ? app.th.soft : app.th.amberSoft
                        Text { textFormat: Text.PlainText; id: srct; anchors.centerIn: parent; text: mp.srcChip(mp.cur ? mp.cur.source : "you"); font.family: app.th.font; font.pixelSize: app.fs(11)
                               font.weight: Font.Bold; color: parent.you ? app.th.text : app.th.amberText }
                    }
                    Small { Layout.fillWidth: true; elide: Text.ElideRight; wrapMode: Text.NoWrap
                            text: mp.cur ? "Changed " + mp.when(mp.cur.modified) + " · " + mp.cur.words + " words · Documents/Memory/" + mp.cur.file : "" }
                }
                RowLayout {
                    visible: !!mp.cur; Layout.fillWidth: true; spacing: 6
                    Small { text: "Keep it"; font.pixelSize: app.fs(13); Layout.rightMargin: 4 }
                    Repeater {
                        model: ["hot", "warm", "cold"]
                        Tab { text: mp.tierName(modelData); dot: mp.tierDot(modelData); filled: false; implicitHeight: 28
                              on: !!mp.cur && mp.cur.tier === modelData; onClicked: if (!on) mp.setNote({ tier: modelData }) }
                    }
                    Item { Layout.fillWidth: true }
                }
                Small {
                    visible: !!mp.cur; Layout.fillWidth: true
                    text: {
                        if (!mp.cur) return ""
                        var f = mp.factFor(mp.cur.name)
                        var base = { hot: "Given to the AI with every task.", warm: "Looked up when a request matches.", cold: "In the archive: found only when you search it. Use it again and it moves back." }[mp.cur.tier] || ""
                        if (!f) return base
                        return base + (f.uses ? " Used in " + f.uses + (f.uses === 1 ? " answer" : " answers") + ", last " + mp.when(f.last_used) + "." : " Not used in an answer yet.")
                    }
                }
                // reading: Markdown with clickable [[links]]
                Flickable {
                    id: readView
                    visible: !!mp.cur && !mp.editing
                    Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                    contentWidth: width; contentHeight: md.implicitHeight + 8
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar { policy: readView.contentHeight > readView.height ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff }
                    Text {
                        id: md; width: readView.width - 12
                        textFormat: Text.RichText; wrapMode: Text.WordWrap
                        text: mp.cur ? (mp.cur.body.trim() ? mp.toHtml(mp.cur.body) : "") : ""
                        font.family: app.th.font; font.pixelSize: app.fs(15); lineHeight: 1.3; color: app.th.text; linkColor: app.th.accent
                        onLinkActivated: function(link) { mp.openLink(link) }
                        MouseArea { anchors.fill: parent; acceptedButtons: Qt.NoButton; cursorShape: parent.hoveredLink ? Qt.PointingHandCursor : Qt.IBeamCursor }
                    }
                    Text { visible: !!mp.cur && !mp.cur.body.trim(); text: "Empty note. Press Edit to write."; font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.muted }
                }
                Small { visible: !mp.editing && md.hoveredLink.indexOf("new:") === 0; text: "No note has this name yet. Click to make it." }
                // editing: the Markdown text itself
                Rectangle {
                    visible: !!mp.cur && mp.editing
                    Layout.fillWidth: true; Layout.fillHeight: true
                    radius: app.th.radius; color: app.th.codeBg; border.width: ed.activeFocus ? 2 : 1; border.color: ed.activeFocus ? app.th.accent : app.th.line
                    ScrollView {
                        anchors.fill: parent; anchors.margins: 2
                        TextArea {
                            id: ed
                            wrapMode: TextEdit.Wrap; selectByMouse: true; persistentSelection: true
                            font.family: app.th.mono; font.pixelSize: app.fs(14); color: app.th.text
                            selectionColor: app.th.accent; selectedTextColor: app.th.inkAccent
                            placeholderText: "Write here. [[Another note]] links to it, #tag groups it."; placeholderTextColor: app.th.muted
                            leftPadding: 10; rightPadding: 10; topPadding: 8; bottomPadding: 8
                            background: null
                            onCursorPositionChanged: mp.findLinkQ()
                            onTextChanged: mp.findLinkQ()
                            Keys.onPressed: function(e) {
                                if (mp.linkHits.length && (e.key === Qt.Key_Return || e.key === Qt.Key_Enter || e.key === Qt.Key_Tab)) { mp.putLink(mp.linkHits[0].name); e.accepted = true }
                                else if (mp.linkQ !== null && e.key === Qt.Key_Escape) { mp.linkQ = null; e.accepted = true }
                            }
                        }
                    }
                    Rectangle {     // note names offered after [[
                        id: sugg
                        visible: mp.linkHits.length > 0 && ed.activeFocus
                        readonly property point at: ed.mapToItem(parent, ed.cursorRectangle.x, ed.cursorRectangle.y + ed.cursorRectangle.height)
                        x: Math.max(4, Math.min(parent.width - width - 4, at.x)); y: Math.min(parent.height - height - 4, at.y + 4)
                        width: 260; height: sgc.implicitHeight + 8; z: 5
                        radius: app.th.radius; color: app.th.card; border.width: 1; border.color: app.th.accent
                        Column {
                            id: sgc; x: 4; y: 4; width: parent.width - 8
                            Repeater {
                                model: mp.linkHits
                                Rectangle {
                                    width: sgc.width; height: 28; radius: app.th.radius
                                    color: index === 0 ? app.th.soft : sgm.containsMouse ? app.th.hover : "transparent"
                                    Row { x: 8; anchors.verticalCenter: parent.verticalCenter; spacing: 7
                                        Dot { c: mp.tierDot(modelData.tier); width: 8; height: 8; anchors.verticalCenter: parent.verticalCenter }
                                        Text { textFormat: Text.PlainText; text: modelData.name; width: sgc.width - 60; elide: Text.ElideRight; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text } }
                                    Text { visible: index === 0; anchors.right: parent.right; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter
                                           text: "Enter"; font.family: app.th.font; font.pixelSize: app.fs(10); color: app.th.muted }
                                    MouseArea { id: sgm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { mp.putLink(modelData.name); ed.forceActiveFocus() } }
                                }
                            }
                        }
                    }
                }
                Small { visible: mp.editing; Layout.fillWidth: true
                        text: "Write [[ and a note's name to link it. Saved as a Markdown file in Documents/Memory, so any editor can open it. Ctrl+S saves." }
                // Forget asks first
                Rectangle {
                    visible: mp.askForget && !!mp.cur
                    Layout.fillWidth: true; implicitHeight: fr.implicitHeight + 20
                    radius: app.th.radius; color: app.th.amberSoft; border.width: 2; border.color: app.th.amber
                    RowLayout {
                        id: fr; anchors.fill: parent; anchors.margins: 10; spacing: 10
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.amberText
                               text: mp.cur ? "Forget “" + mp.cur.name + "”? The AI stops using it at once and it leaves the mind map. Links to it stay as plain text. This can't be undone." : "" }
                        Btn { small: true; kind: "danger"; text: "Forget it"; onClicked: mp.forget() }
                        Btn { small: true; text: "Keep"; onClicked: mp.askForget = false }
                    }
                }
                Rectangle { visible: !!mp.cur; Layout.fillWidth: true; implicitHeight: 1; color: app.th.line }
                RowLayout {
                    visible: !!mp.cur; Layout.fillWidth: true; spacing: 8
                    Btn { small: true; kind: "ghost"; text: "Show in mind map"; onClicked: mp.show("map") }
                    Btn { small: true; kind: "ghost"; text: "Show in link graph"; onClicked: mp.show("graph") }
                    Item { Layout.fillWidth: true }
                    Rectangle {
                        implicitHeight: 28; implicitWidth: fgt.implicitWidth + 20; radius: app.th.radius
                        color: fgm.containsMouse ? app.th.hover : "transparent"; border.width: 1; border.color: app.th.line
                        Text { textFormat: Text.PlainText; id: fgt; anchors.centerIn: parent; text: app.th.helm ? "FORGET…" : "Forget…"; font.family: app.th.font; font.pixelSize: app.fs(12)
                               font.weight: Font.DemiBold; font.letterSpacing: app.th.helm ? 1 : 0; color: app.th.danger }
                        MouseArea { id: fgm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: mp.askForget = true }
                    }
                }
            }
        }

        Card {
            id: mapCard
            visible: mp.view === "map" || mp.view === "graph"
            Layout.fillWidth: true; Layout.fillHeight: true; stripe: mp.view === "map" ? app.th.c5 : app.th.c4
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 10; anchors.leftMargin: app.th.helm ? 16 : 12; anchors.rightMargin: 12; spacing: 8
                RowLayout {
                    Layout.fillWidth: true; spacing: 8
                    Head { text: mp.view === "map" ? "Mind map" : "Link graph" }
                    Small {
                        Layout.fillWidth: true; elide: Text.ElideRight; maximumLineCount: 2
                        text: {
                            var n = area.lay.nodes.filter(function(x) { return x.kind !== "branch" && (mp.view === "graph" || x.kind === "note") }).length
                            var tot = mp.view === "map" ? mp.mind.total : mp.graph.total
                            var hid = mp.view === "map" ? mp.mind.hidden : mp.graph.hidden
                            var s = n + " of " + tot + " notes" + (hid ? " (at most 150 shown)" : "") + ". "
                            return s + (mp.view === "map" ? "Grouped by #tag. Double-click to open a note." : "Lines are links. Double-click to open a note.")
                        }
                    }
                    Tab { text: mp.showCold ? "Archive shown" : "Archive hidden"; filled: false; on: mp.showCold; implicitHeight: 26; onClicked: mp.showCold = !mp.showCold }
                }
                Rectangle {
                    id: area
                    Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                    radius: app.th.radius; color: app.th.soft
                    readonly property var mapLayout: mp.view === "map" ? mp.mindLayout(width, height) : ({ nodes: [], edges: [] })
                    readonly property var graphLayout: mp.view === "graph" ? mp.graphLayout(width, height) : ({ nodes: [], edges: [] })
                    readonly property var lay: mp.view === "map" ? mapLayout : graphLayout
                    onLayChanged: lines.requestPaint()
                    property real aspect: height > 100 ? Math.round(width / height * 10) / 10 : 0
                    onAspectChanged: if (aspect > 0 && mp.view === "graph") relayTimer.restart()
                    Timer { id: relayTimer; interval: 120; onTriggered: mp.relayout() }
                    Canvas {
                        id: lines; anchors.fill: parent
                        onPaint: {
                            var c = getContext("2d")
                            c.clearRect(0, 0, width, height)
                            c.lineCap = "round"
                            var es = area.lay.edges
                            for (var i = 0; i < es.length; i++) {
                                var e = es[i]
                                c.strokeStyle = mp.css(e.color, e.a); c.lineWidth = e.w
                                c.beginPath(); c.moveTo(e.x1, e.y1); c.lineTo(e.x2, e.y2); c.stroke()
                            }
                        }
                        Connections { target: app; function onThemeNameChanged() { lines.requestPaint() } }
                    }
                    Repeater {
                        model: area.lay.nodes
                        MapNode { d: modelData }
                    }
                    Text { textFormat: Text.PlainText;
                        visible: area.lay.nodes.length === 0; anchors.centerIn: parent; width: parent.width - 40; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                        text: mp.notes.length ? "Nothing to show. The archive is hidden." : "No notes yet. Notes you write and things the AI learns show up here."
                        font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.muted
                    }
                    Row {
                        x: 10; anchors.bottom: parent.bottom; anchors.bottomMargin: 8; spacing: 12
                        Repeater {
                            model: ["hot", "warm", "cold"]
                            Row { spacing: 5
                                Dot { c: mp.tierDot(modelData); width: 8; height: 8; anchors.verticalCenter: parent.verticalCenter }
                                Text { textFormat: Text.PlainText; text: mp.tierName(modelData); font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted } }
                        }
                    }
                }
            }
        }

        Card {
            id: factsCard
            visible: mp.view === "facts"
            Layout.fillWidth: true; Layout.fillHeight: true; stripe: app.th.c3
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 16; anchors.leftMargin: app.th.helm ? 22 : 18; anchors.rightMargin: 16; spacing: 8
                RowLayout {
                    Layout.fillWidth: true; spacing: 8
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 2
                        Text { textFormat: Text.PlainText; text: app.th.up("What the AI remembers"); font.family: app.th.font; font.pixelSize: app.fs(app.th.caps ? 15 : 18); font.weight: Font.Bold
                               font.letterSpacing: app.th.caps ? 1.5 : 0; color: app.th.text }
                        Small { Layout.fillWidth: true
                                text: "Each note as the AI finds it when it answers, with how often it was used. " +
                                      (mp.meaning ? "Search finds notes by meaning too." : "Meaning search is off; turn it on in Settings.") }
                    }
                    Btn { small: true; kind: "ghost"; text: "Forget all…"; enabled2: mp.facts.length > 0; onClicked: mp.factAsk = "all" }
                }
                Rectangle {
                    visible: mp.factAsk === "all"
                    Layout.fillWidth: true; implicitHeight: far.implicitHeight + 20
                    radius: app.th.radius; color: app.th.amberSoft; border.width: 2; border.color: app.th.amber
                    RowLayout {
                        id: far; anchors.fill: parent; anchors.margins: 10; spacing: 10
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.amberText
                               text: "Forget all " + mp.facts.length + " notes? Their files in Documents/Memory are deleted too and the AI starts with an empty memory. This can't be undone." }
                        Btn { small: true; kind: "danger"; text: "Forget all"
                              onClicked: {
                                  var ids = mp.facts.map(function(f) { return f.id }), left = ids.length
                                  mp.factAsk = ""
                                  ids.forEach(function(id) { app.api("DELETE", "/api/memory/" + id, null, function() { if (--left === 0) { app.say("Memory is empty now"); mp.sel = ""; mp.notesJson = ""; mp.load() } }) })
                              } }
                        Btn { small: true; text: "Keep"; onClicked: mp.factAsk = "" }
                    }
                }
                ListView {
                    id: factList
                    Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 0
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar { policy: factList.contentHeight > factList.height ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff }
                    model: {
                        var words = mp.q.trim().toLowerCase().split(/\s+/).filter(function(w) { return w })
                        return mp.facts.filter(function(f) {
                            if (mp.tierF === "pin" ? !f.pinned : (mp.tierF !== "all" && (f.tier || "warm") !== mp.tierF)) return false
                            var hay = String(f.text).toLowerCase()
                            return !words.length || words.every(function(w) { return hay.indexOf(w) >= 0 }) || mp.meaningHits.indexOf(String(f.file || "").replace(/\.md$/, "")) >= 0
                        })
                    }
                    delegate: Rectangle {
                        id: fr2
                        required property var modelData
                        width: factList.width; implicitHeight: fcol.implicitHeight + 14; color: "transparent"
                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: app.th.line; opacity: 0.6 }
                        ColumnLayout {
                            id: fcol; y: 7; width: parent.width; spacing: 6
                            RowLayout {
                                Layout.fillWidth: true; spacing: 8
                                Dot { c: mp.tierDot(fr2.modelData.tier || "warm"); Layout.alignment: Qt.AlignTop; Layout.topMargin: 5 }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 2
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; maximumLineCount: 3; elide: Text.ElideRight
                                           text: mp.bare(fr2.modelData.text); font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                                    Small { Layout.fillWidth: true
                                            text: mp.tierName(fr2.modelData.tier || "warm") + (fr2.modelData.pinned ? " · pinned" : "") +
                                                  " · " + mp.srcWords(fr2.modelData.source) +
                                                  " · " + (fr2.modelData.uses ? "used " + fr2.modelData.uses + (fr2.modelData.uses === 1 ? " time" : " times") : "not used yet") }
                                }
                                Btn { small: true; kind: "ghost"; text: fr2.modelData.file ? "Open" : ""; visible: !!fr2.modelData.file
                                      onClicked: { mp.sel = String(fr2.modelData.file).replace(/\.md$/, ""); mp.show("notes") } }
                                Btn { small: true; kind: "ghost"; text: fr2.modelData.pinned ? "Unpin" : "Pin"
                                      onClicked: app.api("POST", "/api/memory/" + fr2.modelData.id, { pinned: !fr2.modelData.pinned }, function() { mp.load() }) }
                                Btn { small: true; kind: "ghost"; text: "Forget…"; onClicked: mp.factAsk = String(fr2.modelData.id) }
                            }
                            RowLayout {
                                visible: mp.factAsk === String(fr2.modelData.id)
                                Layout.fillWidth: true; Layout.leftMargin: 17; spacing: 8
                                Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: "Forget this? Its file goes too. This can't be undone."
                                       font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.amberText }
                                Btn { small: true; kind: "danger"; text: "Forget it"
                                      onClicked: app.api("DELETE", "/api/memory/" + fr2.modelData.id, null, function() { mp.factAsk = ""; mp.notesJson = ""; mp.load() }) }
                                Btn { small: true; text: "Keep"; onClicked: mp.factAsk = "" }
                            }
                        }
                    }
                    Text { textFormat: Text.PlainText; visible: factList.count === 0; y: 8; text: mp.facts.length ? "Nothing matches." : "The AI remembers nothing yet."
                           font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                }
            }
        }

        // ---------------- right: about the note, links, how memory works (or tidy-up and history)
        Flickable {
            Layout.preferredWidth: 290; Layout.maximumWidth: 290; Layout.fillHeight: true
            contentWidth: width; contentHeight: side.implicitHeight; clip: true; boundsBehavior: Flickable.StopAtBounds
            ColumnLayout {
                id: side; width: parent.width; spacing: 10

                Card {      // the selected note, on the map views
                    visible: (mp.view === "map" || mp.view === "graph") && !!mp.cur
                    Layout.fillWidth: true; implicitHeight: sumc.implicitHeight + 24; stripe: app.th.c2
                    ColumnLayout {
                        id: sumc; x: app.th.helm ? 18 : 14; y: 12; width: parent.width - x - 14; spacing: 6
                        RowLayout { spacing: 7; Layout.fillWidth: true
                            Dot { c: mp.tierDot(mp.cur ? mp.cur.tier : "warm") }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: mp.cur ? mp.cur.name : ""; elide: Text.ElideRight; font.family: app.th.font; font.pixelSize: app.fs(16); font.weight: Font.Bold; color: app.th.text } }
                        Small { Layout.fillWidth: true; text: mp.cur ? mp.tierName(mp.cur.tier) + (mp.cur.pinned ? " · pinned" : "") + " · " + mp.srcWords(mp.cur.source) : "" }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; maximumLineCount: 7; elide: Text.ElideRight
                               text: mp.cur ? mp.bare(mp.cur.body) || "Empty note." : ""; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                        Flow { spacing: 6; Layout.topMargin: 4; Layout.fillWidth: true
                            Btn { small: true; kind: "primary"; text: "Open and edit"; onClicked: { mp.show("notes"); mp.startEdit() } }
                            Btn { small: true; text: mp.view === "map" ? "In link graph" : "In mind map"; onClicked: mp.show(mp.view === "map" ? "graph" : "map") } }
                    }
                }
                Card {      // links in and out
                    visible: mp.view !== "facts"
                    Layout.fillWidth: true; implicitHeight: lkc.implicitHeight + 24; stripe: app.th.c4
                    ColumnLayout {
                        id: lkc; x: app.th.helm ? 18 : 14; y: 12; width: parent.width - x - 14; spacing: 3
                        readonly property var back: mp.cur ? mp.backlinks(mp.cur.name) : []
                        readonly property var outs: mp.outlinks(mp.cur)
                        readonly property var miss: mp.missing(mp.cur)
                        Head { text: "Linked from (" + lkc.back.length + ")" }
                        Repeater { model: lkc.back; LinkRow { n: modelData } }
                        Small { visible: lkc.back.length === 0; Layout.fillWidth: true; text: "No other note links here yet." }
                        Head { Layout.topMargin: 8; text: "Links to (" + lkc.outs.length + ")" }
                        Repeater { model: lkc.outs; LinkRow { n: modelData } }
                        Small { visible: lkc.outs.length === 0 && lkc.miss.length === 0; Layout.fillWidth: true; text: "This note links to nothing." }
                        Repeater {
                            model: lkc.miss
                            Rectangle {
                                Layout.fillWidth: true; implicitHeight: 26; radius: app.th.radius; color: msm.containsMouse ? app.th.hover : "transparent"
                                Text { textFormat: Text.PlainText; x: 4; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 8; elide: Text.ElideRight
                                       text: modelData + "  (not written yet)"; font.family: app.th.font; font.pixelSize: app.fs(13); font.italic: true; color: app.th.muted }
                                MouseArea { id: msm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: mp.newNote(modelData) }
                                ToolTip.visible: msm.containsMouse; ToolTip.text: "Make this note"; ToolTip.delay: 500
                            }
                        }
                    }
                }
                Card {      // how memory works
                    visible: mp.view !== "facts"
                    Layout.fillWidth: true; implicitHeight: hwc.implicitHeight + 24; stripe: app.th.c5
                    ColumnLayout {
                        id: hwc; x: app.th.helm ? 18 : 14; y: 12; width: parent.width - x - 14; spacing: 5
                        Head { text: "How memory works" }
                        Repeater {
                            model: [["Always in mind:", "given to the AI with every task. Keep it short."],
                                    ["Looked up when needed:", "found by words and meaning when a request matches."],
                                    ["Archive:", "unused for 90 days. Found only when you search it."]]
                            Small { Layout.fillWidth: true; textFormat: Text.StyledText
                                    text: "<b><font color=\"" + app.th.text + "\">" + Esc.esc(modelData[0]) + "</font></b> " + Esc.esc(modelData[1]) }
                        }
                        Small { Layout.fillWidth: true; text: "After a one-time task, Home asks \"Remember this?\" before anything is kept (unless you chose Always there). When the AI saves a note with the remember tool, the task says so. Nothing leaves this computer." }
                    }
                }
                Card {      // nightly tidy-up (facts view)
                    visible: mp.view === "facts"
                    Layout.fillWidth: true; implicitHeight: tdc.implicitHeight + 24; stripe: app.th.c4
                    ColumnLayout {
                        id: tdc; x: app.th.helm ? 18 : 14; y: 12; width: parent.width - x - 14; spacing: 6
                        Head { text: "Nightly tidy-up" }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap
                               text: mp.tidiedAt ? "Last run " + Qt.formatDateTime(new Date(mp.tidiedAt * 1000), "d MMM, hh:mm") +
                                     (mp.report ? ": merged " + mp.report.merged + ", moved " + (mp.report.to_cold || 0) + " to the archive, " + (mp.report.to_hot || 0) + " to always in mind." : ".")
                                     : "Runs at 3 a.m. when the computer is on and no task is running. It merges repeats and moves unused notes to the archive."
                               font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                        Btn { small: true; text: "Tidy up now"
                              onClicked: app.api("POST", "/api/memory/consolidate", {}, function(o) { if (o) app.say("Merged " + o.merged + ", moved " + (o.to_cold || 0) + " to the archive"); mp.load() }) }
                    }
                }
                Card {      // task history (facts view)
                    visible: mp.view === "facts"
                    Layout.fillWidth: true; implicitHeight: hsc.implicitHeight + 24; stripe: app.th.c5
                    ColumnLayout {
                        id: hsc; x: app.th.helm ? 18 : 14; y: 12; width: parent.width - x - 14; spacing: 6
                        RowLayout { Layout.fillWidth: true
                            Head { Layout.fillWidth: true; text: "Task history" }
                            Btn { small: true; kind: "ghost"; text: "Clear…"; visible: mp.history.length > 0; onClicked: mp.askHistory = true } }
                        Small { Layout.fillWidth: true; text: "What you asked and how it went. The AI uses it to find earlier work." }
                        RowLayout {
                            visible: mp.askHistory; Layout.fillWidth: true; spacing: 6
                            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: "Clear all task history?"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.amberText }
                            Btn { small: true; kind: "danger"; text: "Clear"; onClicked: app.api("DELETE", "/api/history", null, function() { mp.askHistory = false; mp.load() }) }
                            Btn { small: true; text: "Keep"; onClicked: mp.askHistory = false }
                        }
                        Small { visible: mp.history.length === 0; text: "Nothing yet." }
                        Repeater {
                            model: mp.history.slice(0, 10)
                            delegate: ColumnLayout {
                                Layout.fillWidth: true; spacing: 1
                                Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: modelData.prompt; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                                Small { Layout.fillWidth: true; elide: Text.ElideRight; wrapMode: Text.NoWrap
                                        text: modelData.status + " · " + (modelData.summary || "") }
                            }
                        }
                    }
                }
            }
        }
    }
}
