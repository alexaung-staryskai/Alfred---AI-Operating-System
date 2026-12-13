import QtQuick
import QtQuick.Controls.Basic

// Home: the ring map. Four rings round the model: APPS, ROUTINES, MEMORY and SKILLS. A small dot for
// each item on its ring, and a marker for each task: amber "!" needs you, pulsing ring running,
// hollow scheduled, tick done today. Hover shows the name, a click pins it (dashed ring), a
// double-click (or Enter on the pinned one) opens it.
Item {
    id: rm
    property var dots: []               // [{id, name, ring, line, hint, area?}]
    property var markers: []            // [{id, title, state: need|run|sched|done, ring, line, area?}]
    property string centerName: ""
    property string areaFilter: "all"   // "all", an area, or a ring when the items have no area
    property string stateFilter: ""     // "", need, run, sched, done
    property string hover: ""
    property string picked: ""
    signal openNode(var node)

    readonly property real s: Math.max(0.45, Math.min(width / 600, height / 440))
    readonly property real cx: width / 2
    readonly property real cy: height / 2
    readonly property var radii: ({ apps: 205, routines: 160, memory: 115, skills: 72 })
    readonly property var ringNames: ["apps", "routines", "memory", "skills"]
    readonly property var ringKind: ({ apps: "App", routines: "Routine", memory: "Note", skills: "Skill" })
    readonly property bool byArea: dots.some(function(d) { return !!d.area }) || markers.some(function(m) { return !!m.area })

    function hash(str, salt) {
        var h = 2166136261 ^ (salt || 0); str = String(str)
        for (var i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = (h * 16777619) >>> 0 }
        return (h % 10007) / 10007
    }
    function ringOf(r) { return radii[r] !== undefined ? r : "routines" }
    function areaColor(a) {
        var known = { work: "#4c7bd9", mail: "#d0802e", files: "#2f9c8f", personal: "#a463d1", system: "#8c8c8c" }
        if (known[a]) return known[a]
        var ser = app.th.series
        return ser[Math.floor(hash(a, 3) * ser.length) % ser.length]
    }
    function ringColor(r) { return app.th.series[Math.max(0, ringNames.indexOf(r))] }
    function dotColor(d) { return byArea ? areaColor(d.area || "other") : ringColor(ringOf(d.ring)) }
    function lit(d) {
        if (stateFilter !== "") return false
        if (areaFilter === "all") return true
        return byArea ? (d.area || "") === areaFilter : ringOf(d.ring) === areaFilter
    }
    function markerColor(m) {
        if (m.state === "need") return app.th.amber
        if (m.area) return areaColor(m.area)
        return m.state === "run" ? app.th.primary : m.state === "done" ? app.th.good : app.th.muted
    }

    // Places, in design units round the centre (the board is 600 x 440)
    readonly property var placed: {
        var out = { dots: [], marks: [] }
        ringNames.forEach(function(r) {
            var g = rm.dots.filter(function(d) { return rm.ringOf(d.ring) === r })
            g.sort(function(a, b) { var x = String(a.area || "") + String(a.name || a.id), y = String(b.area || "") + String(b.name || b.id); return x < y ? -1 : x > y ? 1 : 0 })
            var n = g.length, step = n ? 360 / n : 0, start = -150 + rm.hash(r, 1) * 20
            for (var i = 0; i < n; i++) {
                var d = g[i]
                var a = (start + i * step + (rm.hash(d.id, 2) - 0.5) * step * 0.5) * Math.PI / 180
                var rr = rm.radii[r] + (rm.hash(d.id, 4) - 0.5) * (r === "skills" ? 10 : 16)
                out.dots.push({ id: d.id, x: rr * Math.cos(a), y: rr * Math.sin(a), d: d, kind: "dot" })
            }
        })
        ringNames.forEach(function(r) {
            var g = rm.markers.filter(function(m) { return rm.ringOf(m.ring) === r })
            var angs = g.map(function(m) { return { m: m, a: -170 + rm.hash(m.id, 7) * 340 } })
            angs.sort(function(p, q) { return p.a - q.a })
            var gap = Math.min(34, 360 / Math.max(1, angs.length))
            for (var i = 1; i < angs.length; i++) if (angs[i].a - angs[i - 1].a < gap) angs[i].a = angs[i - 1].a + gap
            angs.forEach(function(p) {
                // keep clear of the ring's name at the top
                if (Math.abs(((p.a + 90) % 360 + 360) % 360) < 12 || Math.abs(((p.a + 90) % 360 + 360) % 360) > 348) p.a += 16
                var a = p.a * Math.PI / 180, R = rm.radii[r]
                out.marks.push({ id: p.m.id, x: R * Math.cos(a), y: R * Math.sin(a), m: p.m, kind: "mark" })
            })
        })
        return out
    }
    function nodeAt(px, py) {
        var best = null, bd = 1e9, i, p, dx, dy, dd
        for (i = 0; i < placed.marks.length; i++) {
            p = placed.marks[i]; dx = cx + p.x * s - px; dy = cy + p.y * s - py; dd = dx * dx + dy * dy
            if (dd < 16 * 16 && dd < bd) { bd = dd; best = p }
        }
        if (best) return best
        for (i = 0; i < placed.dots.length; i++) {
            p = placed.dots[i]; dx = cx + p.x * s - px; dy = cy + p.y * s - py; dd = dx * dx + dy * dy
            if (dd < 9 * 9 && dd < bd) { bd = dd; best = p }
        }
        return best
    }
    function nodeById(id) {
        var all = placed.marks.concat(placed.dots)
        for (var i = 0; i < all.length; i++) if (all[i].id === id) return all[i]
        return null
    }
    function info(p) {
        if (!p) return null
        if (p.kind === "mark") return { id: p.id, name: p.m.title || "", line: p.m.line || "", hint: p.m.hint || "", kind: "mark", m: p.m }
        var r = ringOf(p.d.ring)
        return { id: p.id, name: p.d.name || "", line: p.d.line || ringKind[r] + (p.d.area ? " · " + p.d.area.charAt(0).toUpperCase() + p.d.area.slice(1) : ""),
                 hint: p.d.hint || "", kind: "dot", d: p.d, ring: r }
    }

    onPlacedChanged: cv.requestPaint()
    onHoverChanged: cv.requestPaint()
    onPickedChanged: cv.requestPaint()
    onAreaFilterChanged: cv.requestPaint()
    onStateFilterChanged: cv.requestPaint()
    onWidthChanged: cv.requestPaint()
    onHeightChanged: cv.requestPaint()
    onCenterNameChanged: cv.requestPaint()
    Connections { target: app; function onThemeNameChanged() { cv.requestPaint() } }

    Canvas {
        id: cv
        anchors.fill: parent
        onPaint: {
            var c = getContext("2d"), s = rm.s, cx = rm.cx, cy = rm.cy
            c.clearRect(0, 0, width, height)
            var ringCol = app.th.hud ? "#1d4258" : app.th.dark ? "#3a3229" : "#cfc8bb"
            // rings
            rm.ringNames.forEach(function(r) {
                c.beginPath(); c.lineWidth = 1; c.strokeStyle = ringCol
                if (r === "skills") c.setLineDash([3, 4]); else c.setLineDash([])
                c.arc(cx, cy, rm.radii[r] * s, 0, Math.PI * 2); c.stroke()
            })
            c.setLineDash([])
            // dots
            rm.placed.dots.forEach(function(p) {
                var on = rm.lit(p.d)
                c.globalAlpha = on ? 0.9 : 0.15
                c.fillStyle = rm.dotColor(p.d)
                c.beginPath(); c.arc(cx + p.x * s, cy + p.y * s, on ? 4 : 3, 0, Math.PI * 2); c.fill()
                if (rm.hover === p.id || rm.picked === p.id) { c.globalAlpha = 1; c.lineWidth = 2; c.strokeStyle = app.th.text; c.stroke() }
            })
            c.globalAlpha = 1
            // the pinned item: a dashed ring
            var pk = rm.picked ? rm.nodeById(rm.picked) : null
            if (pk) {
                c.setLineDash([3, 3]); c.lineWidth = 1.5; c.strokeStyle = app.th.text
                c.beginPath(); c.arc(cx + pk.x * s, cy + pk.y * s, pk.kind === "mark" ? 17 : 9, 0, Math.PI * 2); c.stroke()
                c.setLineDash([])
            }
            // the model in the middle
            c.beginPath(); c.arc(cx, cy, 40 * s, 0, Math.PI * 2)
            c.fillStyle = app.th.card; c.fill(); c.lineWidth = 2; c.strokeStyle = app.th.primary; c.stroke()
            c.fillStyle = app.th.text; c.textAlign = "center"
            var fs = Math.max(0.85, Math.min(s, 1.2))
            c.font = "bold " + Math.round(12 * fs) + "px 'Ubuntu Sans'"
            // two lines: break at the space (or dash) nearest the middle, "Qwen3.5 4B", "Qwen3.5-4B-test"
            var nm = String(rm.centerName || "No model"), sp = -1, best = 1e9
            for (var k = 1; k < nm.length - 1; k++) if (nm[k] === " " || nm[k] === "-") { var dd = Math.abs(k - nm.length / 2); if (dd < best) { best = dd; sp = k } }
            var l1 = sp > 0 ? nm.substring(0, nm[sp] === "-" ? sp + 1 : sp) : nm, l2 = sp > 0 ? nm.substring(sp + 1) : ""
            var maxW = 70 * s
            while (l1.length > 2 && c.measureText(l1).width > maxW) l1 = l1.substring(0, l1.length - 2) + "…"
            while (l2.length > 2 && c.measureText(l2).width > maxW) l2 = l2.substring(0, l2.length - 2) + "…"
            if (l2) { c.fillText(l1, cx, cy - 3 * fs); c.fillText(l2, cx, cy + 13 * fs) }
            else c.fillText(l1, cx, cy + 4 * fs)
            // ring names
            c.fillStyle = app.th.muted; c.font = "600 " + Math.round(11 * fs) + "px 'Ubuntu Sans'"
            var nmz = { apps: "APPS", routines: "ROUTINES", memory: "MEMORY", skills: "SKILLS" }
            rm.ringNames.forEach(function(r) { c.fillText(nmz[r], cx, cy - rm.radii[r] * s - 4) })
        }
    }

    // task markers
    Repeater {
        model: rm.placed.marks
        delegate: Item {
            id: mk
            readonly property var m: modelData.m
            readonly property color col: rm.markerColor(m)
            readonly property bool lit: rm.stateFilter === "" || rm.stateFilter === m.state
            readonly property bool toRight: modelData.x >= 0
            x: rm.cx + modelData.x * rm.s; y: rm.cy + modelData.y * rm.s
            opacity: lit ? 1 : 0.15
            // need: pulsing ring, amber disc with "!"
            Rectangle { visible: mk.m.state === "need"; width: 28; height: 28; radius: 14; x: -14; y: -14; color: "transparent"; border.width: 2.5; border.color: mk.col
                        SequentialAnimation on opacity { running: mk.m.state === "need" && app.motion; loops: Animation.Infinite
                            NumberAnimation { to: 0.35; duration: 600 } NumberAnimation { to: 1; duration: 600 } } }
            Rectangle { visible: mk.m.state === "need"; width: 18; height: 18; radius: 9; x: -9; y: -9; color: mk.col
                        Text { anchors.centerIn: parent; text: "!"; font.family: app.th.font; font.pixelSize: 13; font.weight: Font.Black; color: "#ffffff" } }
            // run: pulsing ring and a dot
            Rectangle { visible: mk.m.state === "run"; width: 22; height: 22; radius: 11; x: -11; y: -11; color: "transparent"; border.width: 2; border.color: mk.col
                        SequentialAnimation on opacity { running: mk.m.state === "run" && app.motion; loops: Animation.Infinite
                            NumberAnimation { to: 0.35; duration: 600 } NumberAnimation { to: 1; duration: 600 } } }
            Rectangle { visible: mk.m.state === "run"; width: 12; height: 12; radius: 6; x: -6; y: -6; color: mk.col }
            // scheduled: hollow
            Rectangle { visible: mk.m.state === "sched"; width: 13; height: 13; radius: 6.5; x: -6.5; y: -6.5; color: app.th.card; border.width: 2.5; border.color: mk.col }
            // done today: a tick
            Rectangle { visible: mk.m.state === "done"; width: 14; height: 14; radius: 7; x: -7; y: -7; color: mk.col
                        Text { anchors.centerIn: parent; text: "✓"; font.pixelSize: 10; font.weight: Font.Bold; color: "#ffffff" } }
            Text {
                visible: mk.lit && (mk.m.state === "need" || mk.m.state === "run")
                width: Math.min(implicitWidth, 170 * Math.max(0.8, rm.s)); elide: Text.ElideRight
                x: mk.toRight ? (mk.m.state === "need" ? 20 : 16) : -width - (mk.m.state === "need" ? 20 : 16); y: -height / 2
                text: mk.m.label || mk.m.title || ""
                font.family: app.th.font; font.pixelSize: 12; font.weight: Font.DemiBold; color: app.th.text
                style: Text.Outline; styleColor: app.th.bg
            }
        }
    }

    MouseArea {
        id: ma
        anchors.fill: parent; hoverEnabled: true
        cursorShape: rm.hover ? Qt.PointingHandCursor : Qt.ArrowCursor
        onPositionChanged: function(e) { var p = rm.nodeAt(e.x, e.y); rm.hover = p ? p.id : "" }
        onExited: rm.hover = ""
        onClicked: function(e) { rm.forceActiveFocus(); var p = rm.nodeAt(e.x, e.y); rm.picked = p ? (rm.picked === p.id ? "" : p.id) : "" }
        onDoubleClicked: function(e) { var p = rm.nodeAt(e.x, e.y); if (p) { rm.hover = ""; rm.openNode(rm.info(p)) } }
    }
    Keys.onReturnPressed: if (picked) openNode(info(nodeById(picked)))
    Keys.onEnterPressed: if (picked) openNode(info(nodeById(picked)))
    Keys.onEscapePressed: picked = ""

    // the name card for the item under the pointer (or the pinned one)
    Rectangle {
        id: tip
        readonly property var p: rm.nodeById(rm.hover || rm.picked)
        readonly property var i: rm.info(p)
        visible: !!p
        width: 250; height: tcol.implicitHeight + 18; z: 5
        radius: 8; color: app.th.card; border.width: 1; border.color: app.th.line
        x: !p ? 0 : (rm.cx + p.x * rm.s > rm.cx ? Math.max(0, rm.cx + p.x * rm.s - 264) : Math.min(rm.width - width, rm.cx + p.x * rm.s + 14))
        y: !p ? 0 : Math.max(4, Math.min(rm.height - height - 4, rm.cy + p.y * rm.s - 34))
        Column {
            id: tcol; x: 12; y: 9; width: parent.width - 24; spacing: 2
            Text { width: parent.width; elide: Text.ElideRight; text: tip.i ? tip.i.name : ""
                   font.family: app.th.font; font.pixelSize: 13; font.weight: Font.Bold; color: app.th.text }
            Text { width: parent.width; elide: Text.ElideRight; text: tip.i ? tip.i.line : ""
                   font.family: app.th.font; font.pixelSize: 12; color: app.th.muted }
            Text { width: parent.width; elide: Text.ElideRight
                   text: tip.i && tip.i.hint ? tip.i.hint : (rm.picked && tip.p && rm.picked === tip.p.id ? "Double-click or press Enter to open" : "Double-click to open")
                   font.family: app.th.font; font.pixelSize: 11; font.weight: Font.DemiBold; color: app.th.primary }
        }
    }
}
