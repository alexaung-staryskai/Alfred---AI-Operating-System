import QtQuick
import QtQuick.Controls.Basic

// Home: the ring map (v0.6). Rings from the centre: the model, TOOLS, SKILLS, TASKS, MEMORY and APPS.
// Curved lines join each task to the skills it used and to the notes it read or saved, so you can
// see which skills and memories a task leans on. One-time tasks and routines have their own colours.
// Hover a skill or a memory dot to light the tasks that use it; hover or click a task to light its
// lines (a click keeps them lit, Esc lets go). Double-click anything (or Enter on the kept task)
// to open its card. Data: GET /api/homemap (aiosd/homemap.py).
Item {
    id: rm
    property var graph: ({})
    property string centerName: ""
    property string filter: "all"        // all | one | rout | need
    property string hovT: ""
    property string hovS: ""             // a skill's name
    property string hovM: ""             // a note's id (as a string)
    property string hovX: ""             // an app ("a:<id>") or a tool ("o:<n>") under the pointer
    property string sel: ""              // the kept task
    property string pendTask: ""         // the task the Remember card is asking about: its lines show dashed
    signal openNode(var node)           // v0.8: double-click or Enter: open it (ringopen.js)
    signal showNode(var node)           // v0.8: one click: its small card

    readonly property var tasks: graph.tasks || []
    readonly property var skills: graph.skills || []
    readonly property var mems: graph.mems || []
    readonly property var apps: graph.apps || []
    readonly property var tools: graph.tools || []
    readonly property var taskLinks: graph.links || []      // v0.8: [{from, to, reruns, why}]: "to" uses the result of "from"
    readonly property bool empty: tasks.length === 0

    readonly property real s: Math.max(0.42, Math.min(width / 640, height / 636))
    readonly property real cx: width / 2
    readonly property real cy: height / 2 + 6 * s
    readonly property var radii: ({ model: 40, tools: 76, skills: 120, tasks: 174, memory: 230, apps: 286 })
    readonly property var ringKind: ({ apps: "App", skills: "Skill", memory: "Memory", tools: "Tool", tasks: "Task" })

    // one-time, routine, memory, tool, skill: each theme has its own set
    readonly property var col: app.th.hud ? { one: "#5ab8ff", rout: "#c49bff", mem: "#3fe0c8", tool: "#6d93a6", sk: "#ff6b7d" }
                             : app.th.helm ? { one: "#78a8f0", rout: "#c29be8", mem: "#5cc4b2", tool: "#8f8676", sk: "#e0735c" }
                             : app.th.aurora ? { one: "#6FB7FF", rout: "#B79CFF", mem: "#00BFA5", tool: "#8FA3BA", sk: "#FF8A80" }
                             : { one: "#2d6fd6", rout: "#8a4fd1", mem: "#13897b", tool: "#7a8594", sk: "#d9534f" }
    function kindColor(k) { return k === "rout" ? col.rout : col.one }
    function kindName(k) { return k === "rout" ? "Routine" : "One-time" }

    // ------------------------------------------------------------ angles
    function rad(a) { return a * Math.PI / 180 }
    function norm(a) { while (a < -180) a += 360; while (a >= 180) a -= 360; return a }
    function cmean(angs) {
        var x = 0, y = 0
        angs.forEach(function(a) { x += Math.cos(rad(a)); y += Math.sin(rad(a)) })
        return Math.atan2(y, x) * 180 / Math.PI
    }
    function spread(arr, min) {
        for (var it = 0; it < 80; it++)
            for (var i = 0; i < arr.length; i++)
                for (var j = 0; j < arr.length; j++) {
                    if (i === j) continue
                    var d = norm(arr[j] - arr[i])
                    if (Math.abs(d) < min) {
                        var push = (min - Math.abs(d)) / 4 * (d >= 0 ? 1 : -1)
                        arr[i] = norm(arr[i] - push); arr[j] = norm(arr[j] + push)
                    }
                }
        return arr
    }
    function hashA(str) {
        var h = 2166136261; str = String(str)
        for (var i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = (h * 16777619) >>> 0 }
        return (h % 3600) / 10 - 180
    }
    readonly property var layout: {
        var out = { sk: {}, task: {}, mem: {}, skillAng: [], taskAng: [], memAng: [], appAng: [], toolAng: [] }
        var n = skills.length
        skills.forEach(function(k, i) { var a = -90 + (i + 0.5) * 360 / Math.max(1, n); out.sk[k.name] = a; out.skillAng.push(a) })
        var ta = tasks.map(function(t) {
            var as = (t.skills || []).filter(function(x) { return out.sk[x] !== undefined }).map(function(x) { return out.sk[x] })
            return as.length ? cmean(as) : hashA(t.id)
        })
        ta = spread(ta, Math.min(34, 340 / Math.max(1, tasks.length)))
        tasks.forEach(function(t, i) { out.task[t.id] = ta[i] })
        out.taskAng = ta
        var ma = mems.map(function(m) {
            var as = (m.tasks || []).filter(function(id) { return out.task[id] !== undefined }).map(function(id) { return out.task[id] })
            return as.length ? cmean(as) : hashA("m" + m.id)
        })
        ma = spread(ma, Math.min(24, 340 / Math.max(1, mems.length)))
        mems.forEach(function(m, i) { out.mem[String(m.id)] = ma[i] })
        out.memAng = ma
        apps.forEach(function(a, i) { out.appAng.push(-90 + (i + 0.5) * 360 / Math.max(1, apps.length)) })
        tools.forEach(function(o, i) { out.toolAng.push(-90 + (i + 0.5) * 360 / Math.max(1, tools.length)) })
        return out
    }
    function px(r, a) { return cx + r * s * Math.cos(rad(a)) }
    function py(r, a) { return cy + r * s * Math.sin(rad(a)) }

    // ------------------------------------------------------------ focus
    function shown(t) { return filter === "all" || (filter === "one" && t.kind === "one") || (filter === "rout" && t.kind === "rout") || (filter === "need" && t.st === "need") }
    readonly property string focusT: hovS || hovM ? "" : (hovT || sel || pendTask)
    readonly property var focusTask: { for (var i = 0; i < tasks.length; i++) if (tasks[i].id === focusT) return tasks[i]; return null }
    function memsOf(t) { return (t.mems || []).map(function(x) { return String(x) }) }
    function taskHot(t) { return hovS ? (t.skills || []).indexOf(hovS) >= 0 : hovM ? memsOf(t).indexOf(hovM) >= 0 : t.id === focusT }
    readonly property bool anyFocus: !!(hovS || hovM || focusT)
    readonly property var usage: {
        var u = {}
        tasks.forEach(function(t) { if (shown(t)) (t.skills || []).forEach(function(n) { u[n] = (u[n] || 0) + 1 }) })
        return u
    }
    function memById(id) { for (var i = 0; i < mems.length; i++) if (String(mems[i].id) === String(id)) return mems[i]; return null }
    function taskById(id) { for (var i = 0; i < tasks.length; i++) if (tasks[i].id === id) return tasks[i]; return null }
    function plural(n, w) { return n + " " + w + (n === 1 ? "" : "s") }
    // the line under "Your agent"
    readonly property string sub: {
        if (empty) return "No tasks yet · " + plural(skills.length, "skill") + " ready"
        if (hovS) return hovS + " is used by " + plural(usage[hovS] || 0, "task")
        if (hovM) { var m = memById(hovM); return (m ? m.name : "This note") + " is used by " + plural(m ? m.tasks.length : 0, "task") }
        var f = focusTask
        if (f) {
            var ms = memsOf(f).map(function(id) { var m2 = memById(id); return m2 ? m2.name : "" }).filter(function(x) { return x })
            return f.title + ((f.skills || []).length ? " uses " + f.skills.join(", ") : "") +
                   (ms.length ? " · remembers " + ms.join(", ") : f.pend ? " · asks before remembering" : "")
        }
        var nRun = tasks.filter(function(t) { return t.st === "run" }).length, nNeed = tasks.filter(function(t) { return t.st === "need" }).length
        return nRun + " running, " + nNeed + " need you · lines go skill to task to memory"
    }

    // ------------------------------------------------------------ hit test
    function nodeAt(x, y) {
        var L = layout, R = radii, best = null, bd = 1e9
        function tryAt(kind, id, r, a, reach) {
            var dx = px(r, a) - x, dy = py(r, a) - y, dd = dx * dx + dy * dy
            if (dd < reach * reach && dd < bd) { bd = dd; best = { kind: kind, id: id } }
        }
        tasks.forEach(function(t) { if (shown(t)) tryAt("task", t.id, R.tasks, L.task[t.id], Math.max(11, 14 * s)) })
        if (best) return best
        skills.forEach(function(k, i) { tryAt("skill", k.name, R.skills, L.skillAng[i], Math.max(7, 10 * s)) })
        mems.forEach(function(m, i) { tryAt("mem", String(m.id), R.memory, L.memAng[i], Math.max(8, 11 * s)) })
        apps.forEach(function(a, i) { tryAt("app", a.id, R.apps, L.appAng[i], Math.max(10, 14 * s)) })
        tools.forEach(function(o, i) { tryAt("tool", o, R.tools, L.toolAng[i], Math.max(6, 8 * s)) })
        return best
    }
    function info(p) {
        if (!p) return null
        if (p.kind === "task") {
            var t = taskById(p.id); if (!t) return null
            var uses = taskLinks.filter(function(l) { return l.to === t.id }).map(function(l) { return l.why })
            return { id: t.id, name: t.title, line: kindName(t.kind) + " · " + t.status, kind: "mark", m: { state: t.st, title: t.title }, t: t,
                     why: uses.concat(t.closes ? [t.closes] : []).join("\n") }
        }
        if (p.kind === "skill") return { id: p.id, name: p.id, line: "Skill · used by " + plural(usage[p.id] || 0, "task"), kind: "dot", ring: "skills", d: { name: p.id } }
        if (p.kind === "mem") {
            var m = memById(p.id); if (!m) return null
            // v0.8: why the note is there; for the task in focus, why that task got it
            var ft = rm.sel ? taskById(rm.sel) : null, fw = ft && ft.mem_why ? ft.mem_why[String(m.id)] : ""
            return { id: String(m.id), name: m.name, line: m.tasks.length ? "Memory · used by " + plural(m.tasks.length, "task") : "Memory · not linked to a task",
                     kind: "dot", ring: "memory", d: m, why: fw || m.why || "" }
        }
        if (p.kind === "app") { var a = apps.filter(function(x) { return x.id === p.id })[0]; return a ? { id: a.id, name: a.name, line: "App" + (a.running ? " · running" : ""), kind: "dot", ring: "apps", d: a } : null }
        if (p.kind === "tool") return { id: p.id, name: p.id, line: "Tool · the agent uses it inside tasks", kind: "dot", ring: "tools", d: { name: p.id } }
        return null
    }
    function setHover(p) {
        hovT = p && p.kind === "task" ? p.id : ""
        hovS = p && p.kind === "skill" ? p.id : ""
        hovM = p && p.kind === "mem" ? p.id : ""
        hovX = p && p.kind === "app" ? "a:" + p.id : p && p.kind === "tool" ? "o:" + p.id : ""
    }

    // ------------------------------------------------------------ paint
    function repaint() { cv.requestPaint() }
    onLayoutChanged: repaint()
    onFilterChanged: repaint()
    onFocusTChanged: repaint()
    onHovSChanged: repaint()
    onHovMChanged: repaint()
    onHovXChanged: repaint()
    onWidthChanged: repaint()
    onHeightChanged: repaint()
    onCenterNameChanged: repaint()
    onColChanged: repaint()
    Connections { target: app; function onThemeNameChanged() { rm.repaint() } }

    Canvas {
        id: cv
        anchors.fill: parent
        renderStrategy: Canvas.Cooperative
        onPaint: {
            var c = getContext("2d"), s = rm.s, L = rm.layout, R = rm.radii, C = rm.col, th = app.th
            c.clearRect(0, 0, width, height)
            c.setLineDash([])
            var fs = Math.max(0.85, Math.min(s, 1.2))
            // rings and their names
            var lineCol = th.line
            ;[["tools", "TOOLS"], ["skills", "SKILLS"], ["tasks", "TASKS"], ["memory", "MEMORY"], ["apps", "APPS"]].forEach(function(r) {
                c.beginPath(); c.strokeStyle = lineCol; c.lineWidth = r[0] === "tasks" ? 1.5 : 1
                c.setLineDash(r[0] === "skills" ? [2, 5] : r[0] === "tasks" && rm.empty ? [4, 5] : [])
                c.arc(rm.cx, rm.cy, R[r[0]] * s, 0, Math.PI * 2); c.stroke()
            })
            c.setLineDash([])
            // apps: their own icon in a small rounded square, a green dot while running
            var isz = Math.max(16, Math.round(24 * s)), rr = th.helm || th.hud ? 3 : 7 * isz / 24
            rm.apps.forEach(function(a, i) {
                var x = rm.px(R.apps, L.appAng[i]), y = rm.py(R.apps, L.appAng[i]), hot = rm.hovX === "a:" + a.id
                c.globalAlpha = rm.anyFocus && !hot ? 0.6 : 1
                c.beginPath()
                c.moveTo(x - isz / 2 + rr, y - isz / 2); c.arcTo(x + isz / 2, y - isz / 2, x + isz / 2, y + isz / 2, rr)
                c.arcTo(x + isz / 2, y + isz / 2, x - isz / 2, y + isz / 2, rr); c.arcTo(x - isz / 2, y + isz / 2, x - isz / 2, y - isz / 2, rr)
                c.arcTo(x - isz / 2, y - isz / 2, x + isz / 2, y - isz / 2, rr); c.closePath()
                c.fillStyle = th.card; c.fill(); c.lineWidth = hot ? 2 : 1; c.strokeStyle = hot ? th.text : th.cardLine; c.stroke()
                c.save(); c.translate(x - isz * 0.32, y - isz * 0.32)
                app.paintIcon(c, a.icon || "apps", isz * 0.64, a.running ? th.text : th.muted)
                c.restore()
                if (a.running) { c.beginPath(); c.arc(x + isz / 2 - 1, y - isz / 2 + 1, Math.max(2.5, 3.5 * s), 0, Math.PI * 2); c.fillStyle = th.good; c.fill()
                                 c.lineWidth = 1.5; c.strokeStyle = th.bg; c.stroke() }
            })
            c.globalAlpha = 1
            // tools: small squares
            var tz = Math.max(5, 7 * s)
            rm.tools.forEach(function(o, i) {
                var x = rm.px(R.tools, L.toolAng[i]), y = rm.py(R.tools, L.toolAng[i])
                c.globalAlpha = rm.hovX === "o:" + o ? 1 : 0.85; c.fillStyle = C.tool
                c.fillRect(x - tz / 2, y - tz / 2, tz, tz)
                if (rm.hovX === "o:" + o) { c.lineWidth = 1.5; c.strokeStyle = th.text; c.strokeRect(x - tz / 2 - 1.5, y - tz / 2 - 1.5, tz + 3, tz + 3) }
            })
            c.globalAlpha = 1
            // lines: skill to task, task to memory (dashed while the task waits on Remember this?)
            function curve(ra, aa, rb, ab) {
                var d = rm.norm(ab - aa), mid = aa + d / 2, rmid = (ra + rb) / 2
                var rc = rmid * (2 - Math.cos(rm.rad(d / 2)))
                c.beginPath(); c.moveTo(rm.px(ra, aa), rm.py(ra, aa))
                c.quadraticCurveTo(rm.px(rc, mid), rm.py(rc, mid), rm.px(rb, ab), rm.py(rb, ab))
            }
            var links = []
            rm.tasks.forEach(function(t) {
                if (!rm.shown(t)) return
                var hot = rm.taskHot(t), ta = L.task[t.id]
                ;(t.skills || []).forEach(function(n) {
                    if (L.sk[n] === undefined) return
                    var on = hot && (!rm.hovS || n === rm.hovS)
                    links.push({ a: [R.skills, L.sk[n], R.tasks, ta], color: rm.kindColor(t.kind), on: on, dash: false })
                })
                rm.memsOf(t).forEach(function(id) {
                    if (L.mem[id] === undefined) return
                    var on = hot && (!rm.hovM || id === rm.hovM)
                    links.push({ a: [R.tasks, ta, R.memory, L.mem[id]], color: C.mem, on: on, dash: false })
                })
            })
            links.sort(function(p, q) { return (p.on ? 1 : 0) - (q.on ? 1 : 0) })
            c.lineCap = "round"
            links.forEach(function(l) {
                c.globalAlpha = l.on ? 1 : rm.anyFocus ? 0.07 : 0.4
                c.lineWidth = (l.on ? 2.6 : 1.4) * Math.max(0.8, s); c.strokeStyle = l.color
                c.setLineDash(l.dash ? [4, 4] : [])
                curve(l.a[0], l.a[1], l.a[2], l.a[3]); c.stroke()
            })
            c.setLineDash([]); c.globalAlpha = 1
            // v0.8: a task that uses another's result: an arrow inside the tasks ring, from the result to the task using it
            rm.taskLinks.forEach(function(l) {
                var fa = L.task[l.from], ta2 = L.task[l.to]
                if (fa === undefined || ta2 === undefined) return
                var ft = rm.taskById(l.from), tt = rm.taskById(l.to)
                if (!ft || !tt || !rm.shown(ft) || !rm.shown(tt)) return
                var on = rm.focusT === l.from || rm.focusT === l.to
                var r0 = R.tasks - 10, d = rm.norm(ta2 - fa), mid = fa + d / 2
                var rc = Math.max(R.tools + 12, r0 * Math.cos(rm.rad(Math.min(170, Math.abs(d)) / 2)) - 30)
                var x0 = rm.px(r0, fa), y0 = rm.py(r0, fa), x1 = rm.px(r0, ta2), y1 = rm.py(r0, ta2), qx = rm.px(rc, mid), qy = rm.py(rc, mid)
                c.globalAlpha = on ? 1 : rm.anyFocus ? 0.15 : 0.7
                c.strokeStyle = th.text; c.fillStyle = th.text; c.lineWidth = (on ? 2.2 : 1.4) * Math.max(0.8, s)
                c.setLineDash(l.reruns ? [] : [5, 4])
                c.beginPath(); c.moveTo(x0, y0); c.quadraticCurveTo(qx, qy, x1, y1); c.stroke()
                c.setLineDash([])
                var ang = Math.atan2(y1 - qy, x1 - qx), ah = 8 * Math.max(0.8, s)
                c.beginPath(); c.moveTo(x1, y1)
                c.lineTo(x1 - ah * Math.cos(ang - 0.45), y1 - ah * Math.sin(ang - 0.45))
                c.lineTo(x1 - ah * Math.cos(ang + 0.45), y1 - ah * Math.sin(ang + 0.45)); c.closePath(); c.fill()
            })
            c.globalAlpha = 1
            // skills
            var fSkills = rm.hovS ? [rm.hovS] : rm.focusTask ? (rm.focusTask.skills || []) : []
            rm.skills.forEach(function(k, i) {
                var x = rm.px(R.skills, L.skillAng[i]), y = rm.py(R.skills, L.skillAng[i])
                var u = rm.usage[k.name] || 0, hot = fSkills.indexOf(k.name) >= 0
                var r = (hot ? 6.5 : u ? 4 + Math.min(u, 3) * 0.6 : 3) * Math.max(0.75, s)
                c.globalAlpha = hot ? 1 : rm.anyFocus ? 0.3 : u ? 0.95 : 0.4
                c.beginPath(); c.arc(x, y, r, 0, Math.PI * 2); c.fillStyle = k.gone ? th.muted : C.sk; c.fill()
                if (hot) { c.globalAlpha = 1; c.lineWidth = 2; c.strokeStyle = th.text; c.stroke() }
            })
            // memories
            var fMems = rm.hovM ? [rm.hovM] : rm.focusTask ? rm.memsOf(rm.focusTask) : []
            rm.mems.forEach(function(m, i) {
                var x = rm.px(R.memory, L.memAng[i]), y = rm.py(R.memory, L.memAng[i])
                var id = String(m.id), hot = fMems.indexOf(id) >= 0, linked = m.tasks.length > 0
                c.globalAlpha = hot ? 1 : rm.anyFocus ? 0.35 : linked ? 0.95 : 0.4
                c.beginPath(); c.arc(x, y, (hot ? 6.5 : linked ? 5 : 3.5) * Math.max(0.75, s), 0, Math.PI * 2)
                c.fillStyle = C.mem; c.fill()
                if (hot) { c.globalAlpha = 1; c.lineWidth = 2; c.strokeStyle = th.text; c.stroke() }
            })
            c.globalAlpha = 1
            // the model in the middle
            c.beginPath(); c.arc(rm.cx, rm.cy, R.model * s, 0, Math.PI * 2)
            c.fillStyle = th.card; c.fill(); c.lineWidth = 2; c.strokeStyle = th.primary; c.stroke()
            c.fillStyle = th.text; c.textAlign = "center"
            c.font = "bold " + Math.round(12 * fs) + "px 'Ubuntu Sans'"
            var nm = String(rm.centerName || "No model"), sp = -1, best = 1e9
            for (var k2 = 1; k2 < nm.length - 1; k2++) if (nm[k2] === " " || nm[k2] === "-") { var dd = Math.abs(k2 - nm.length / 2); if (dd < best) { best = dd; sp = k2 } }
            var l1 = sp > 0 ? nm.substring(0, nm[sp] === "-" ? sp + 1 : sp) : nm, l2 = sp > 0 ? nm.substring(sp + 1) : ""
            var maxW = 70 * s
            while (l1.length > 2 && c.measureText(l1).width > maxW) l1 = l1.substring(0, l1.length - 2) + "…"
            while (l2.length > 2 && c.measureText(l2).width > maxW) l2 = l2.substring(0, l2.length - 2) + "…"
            if (l2) { c.fillText(l1, rm.cx, rm.cy - 3 * fs); c.fillText(l2, rm.cx, rm.cy + 13 * fs) }
            else c.fillText(l1, rm.cx, rm.cy + 4 * fs)
            // tasks
            rm.tasks.forEach(function(t) {
                var a = L.task[t.id], x = rm.px(R.tasks, a), y = rm.py(R.tasks, a)
                var vis = rm.shown(t), hot = rm.taskHot(t), hollow = t.st === "done" || t.st === "sched", kc = rm.kindColor(t.kind)
                c.globalAlpha = !vis ? 0.15 : rm.anyFocus && !hot ? 0.35 : 1
                c.beginPath(); c.arc(x, y, (hot ? 9 : 7) * Math.max(0.8, s), 0, Math.PI * 2)
                c.fillStyle = hollow ? th.bg : kc; c.fill()
                var ring = t.st === "need" ? th.amber : hollow ? kc : hot ? th.text : ""
                if (ring) { c.lineWidth = t.st === "need" ? 3.5 : 2.5; c.strokeStyle = ring; c.stroke() }
                if (rm.sel === t.id) {
                    c.setLineDash([3, 3]); c.lineWidth = 1.5; c.strokeStyle = th.text
                    c.beginPath(); c.arc(x, y, 15 * Math.max(0.8, s), 0, Math.PI * 2); c.stroke(); c.setLineDash([])
                }
            })
            c.globalAlpha = 1
            // ring names
            c.font = "600 " + Math.round(10 * fs) + "px 'Ubuntu Sans'"
            c.lineWidth = 3; c.strokeStyle = th.bg; c.fillStyle = th.muted; c.textAlign = "center"
            ;[["tools", "TOOLS"], ["skills", "SKILLS"], ["tasks", "TASKS"], ["memory", "MEMORY"], ["apps", "APPS"]].forEach(function(r) {
                var ly = rm.cy - R[r[0]] * s - 6
                if (r[0] === "apps") ly -= Math.max(16, 24 * s) / 2 + 2
                c.strokeText(r[1], rm.cx, ly); c.fillText(r[1], rm.cx, ly)
            })
            // labels for what is lit
            var labels = []
            function place(list, r, color) {
                var side = { L: [], R: [], C: [] }
                list.forEach(function(p) {
                    var x = rm.px(r, p.a), y = rm.py(r, p.a) + 4, co = Math.cos(rm.rad(p.a))
                    var k = co > 0.3 ? "R" : co < -0.3 ? "L" : "C"
                    side[k].push({ text: p.text, x: x, y: y, anchor: k === "R" ? "left" : k === "L" ? "right" : "center", color: color })
                })
                ;["L", "R", "C"].forEach(function(k) {
                    var arr = side[k].sort(function(p, q) { return p.y - q.y })
                    for (var i = 1; i < arr.length; i++) if (arr[i].y - arr[i - 1].y < 15) arr[i].y = arr[i - 1].y + 15
                    arr.forEach(function(l) { if (k === "C") l.y += l.y < rm.cy ? -8 : 10; labels.push(l) })
                })
            }
            place(fSkills.filter(function(n) { return L.sk[n] !== undefined }).map(function(n) { return { text: n, a: L.sk[n] } }), R.skills + 12 / s, th.text)
            place(fMems.filter(function(id) { return L.mem[id] !== undefined }).map(function(id) { var m = rm.memById(id); return { text: m ? m.name : "", a: L.mem[id] } }), R.memory + 12 / s, C.mem)
            var tLab = rm.hovS || rm.hovM ? rm.tasks.filter(function(t) { return rm.taskHot(t) && rm.shown(t) }) : rm.focusTask ? [rm.focusTask] : []
            tLab.forEach(function(t) {
                // the task's name goes outside its dot (above it in the top half), away from the skill names
                var ang = L.task[t.id], up = Math.sin(rm.rad(ang)) < 0
                labels.push({ text: t.title, x: rm.px(R.tasks, ang), y: rm.py(R.tasks, ang) + (up ? -14 : 24) * Math.max(0.8, s), anchor: "center", color: rm.kindColor(t.kind) })
            })
            c.font = "bold " + Math.round(12 * fs) + "px 'Ubuntu Sans'"; c.lineWidth = 4; c.lineJoin = "round"
            labels.forEach(function(l) {
                var tx = l.text.length > 34 ? l.text.substring(0, 33) + "…" : l.text
                c.textAlign = l.anchor; c.strokeStyle = th.bg; c.strokeText(tx, l.x, l.y); c.fillStyle = l.color; c.fillText(tx, l.x, l.y)
            })
            if (rm.empty) {
                c.font = Math.round(13 * fs) + "px 'Ubuntu Sans'"; c.textAlign = "center"; c.fillStyle = th.muted
                var ey = rm.cy + 193 * s
                var msg = "No tasks yet. Lines will join skills to tasks, and tasks to what they remember."
                if (c.measureText(msg).width > rm.width - 16) {
                    var a1 = "No tasks yet. Lines will join skills to tasks,", a2 = "and tasks to what they remember."
                    c.strokeText(a1, rm.cx, ey); c.fillText(a1, rm.cx, ey); c.strokeText(a2, rm.cx, ey + 17); c.fillText(a2, rm.cx, ey + 17)
                } else { c.strokeText(msg, rm.cx, ey); c.fillText(msg, rm.cx, ey) }
            }
        }
    }

    // a running task pulses
    Repeater {
        model: rm.tasks.filter(function(t) { return t.st === "run" && !t.paused })
        delegate: Rectangle {
            readonly property real a: rm.layout.task[modelData.id] || 0
            readonly property bool lit: rm.shown(modelData) && (!rm.anyFocus || rm.taskHot(modelData))
            visible: lit
            width: 24 * Math.max(0.8, rm.s); height: width; radius: width / 2
            x: rm.px(rm.radii.tasks, a) - width / 2; y: rm.py(rm.radii.tasks, a) - height / 2
            color: "transparent"; border.width: 2; border.color: rm.kindColor(modelData.kind)
            // v0.8.2 DK-1: pulses only while the map is on screen and nothing is frozen (no endless animation when idle or hidden)
            SequentialAnimation on opacity { running: app.motion && rm.visible && parent.visible && !app.frozen; loops: Animation.Infinite
                NumberAnimation { to: 0.2; duration: 700 } NumberAnimation { to: 1; duration: 700 } }
        }
    }

    MouseArea {
        anchors.fill: parent; hoverEnabled: true
        cursorShape: rm.hovT || rm.hovS || rm.hovM || rm.hovX ? Qt.PointingHandCursor : Qt.ArrowCursor
        onPositionChanged: function(e) { rm.setHover(rm.nodeAt(e.x, e.y)) }
        onExited: rm.setHover(null)
        onClicked: function(e) {
            rm.forceActiveFocus()
            var p = rm.nodeAt(e.x, e.y)
            if (p && p.kind === "task") rm.sel = rm.sel === p.id ? "" : p.id
            else if (!p) rm.sel = ""
            if (p) { oneClick.node = rm.info(p); oneClick.restart() }     // the card waits, in case this is a double-click
        }
        onDoubleClicked: function(e) { oneClick.stop(); var p = rm.nodeAt(e.x, e.y); if (p) { rm.setHover(null); rm.openNode(rm.info(p)) } }
    }
    Timer { id: oneClick; property var node: null; interval: Qt.styleHints.mouseDoubleClickInterval + 20; onTriggered: if (node) rm.showNode(node) }
    Keys.onReturnPressed: if (sel) openNode(info({ kind: "task", id: sel }))
    Keys.onEnterPressed: if (sel) openNode(info({ kind: "task", id: sel }))
    Keys.onEscapePressed: sel = ""

    // the name card for what is under the pointer
    Rectangle {
        id: tip
        readonly property var p: rm.hovT ? { kind: "task", id: rm.hovT } : rm.hovS ? { kind: "skill", id: rm.hovS } : rm.hovM ? { kind: "mem", id: rm.hovM }
                                 : rm.hovX ? { kind: rm.hovX.charAt(0) === "a" ? "app" : "tool", id: rm.hovX.substring(2) } : null
        readonly property var i: rm.info(p)
        readonly property var at: {
            if (!p) return [0, 0]
            var L = rm.layout, r, a
            if (p.kind === "task") { r = rm.radii.tasks; a = L.task[p.id] }
            else if (p.kind === "skill") { r = rm.radii.skills; a = L.sk[p.id] }
            else if (p.kind === "mem") { r = rm.radii.memory; a = L.mem[p.id] }
            else if (p.kind === "app") { r = rm.radii.apps; a = L.appAng[rm.apps.map(function(x) { return x.id }).indexOf(p.id)] }
            else { r = rm.radii.tools; a = L.toolAng[rm.tools.indexOf(p.id)] }
            return [rm.px(r, a || 0), rm.py(r, a || 0)]
        }
        visible: !!i
        width: Math.min(260, rm.width - 8); height: tcol.implicitHeight + 18; z: 5
        radius: app.th.radius; color: app.th.card; border.width: 1; border.color: app.th.line
        // on the outer side of the item, so it doesn't cover the lines it is about
        x: at[0] > rm.cx ? (at[0] + 16 + width <= rm.width - 4 ? at[0] + 16 : Math.max(4, at[0] - width - 16))
                         : (at[0] - 16 - width >= 4 ? at[0] - 16 - width : Math.min(rm.width - width - 4, at[0] + 16))
        y: Math.max(4, Math.min(rm.height - height - 4, at[1] - 34))
        Column {
            id: tcol; x: 12; y: 9; width: parent.width - 24; spacing: 2
            Text { textFormat: Text.PlainText; width: parent.width; elide: Text.ElideRight; text: tip.i ? tip.i.name : ""
                   font.family: app.th.font; font.pixelSize: 13; font.weight: Font.Bold; color: app.th.text }
            Text { textFormat: Text.PlainText; width: parent.width; elide: Text.ElideRight; text: tip.i ? tip.i.line : ""
                   font.family: app.th.font; font.pixelSize: 12; color: app.th.muted }
            Text { textFormat: Text.PlainText; objectName: "ringWhy"; visible: !!(tip.i && tip.i.why); width: parent.width; wrapMode: Text.WordWrap; maximumLineCount: 4; elide: Text.ElideRight
                   text: tip.i && tip.i.why ? tip.i.why : ""; font.family: app.th.font; font.pixelSize: 12; color: app.th.text }
            Text { width: parent.width; elide: Text.ElideRight
                   text: tip.p && tip.p.kind === "task" ? "Click to keep its lines lit, double-click to open" : "Double-click to open"
                   font.family: app.th.font; font.pixelSize: 11; font.weight: Font.DemiBold; color: app.th.primary }
        }
    }
}
