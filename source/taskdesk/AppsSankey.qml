import QtQuick
import QtQuick.Controls.Basic

// Apps inventory, middle: a Sankey diagram App > Runs as · groups > Files path · owner > Dependencies > Kernel.
// Links are drawn on one Canvas (light on the software renderer); bars and names are plain items, so they can be
// clicked. Clicking a bar lights every flow through it; the page shows that bar's details on the right.
//   apps: [{id, name, chains: [[user, dep, kernel, weight]], path: {short, full, perm}, sub, source}]
//   users, deps, kernel: {id: {label, sub, ...}} from the service
Item {
    id: sk
    property var apps: []
    property var users: ({})
    property var deps: ({})
    property var kernel: ({})
    property string kernelVersion: ""
    property bool models: false
    property string sel: ""
    property color ring: app.th.helm ? "#3a3229" : app.th.dark ? app.th.line : "#cfc8bb"
    signal picked(string id)

    readonly property int nw: 10                         // bar width
    readonly property int headRoom: 22                        // room for the column names
    readonly property real labelRoom: Math.min(150, Math.max(80, width * 0.19))
    readonly property real colGap: Math.max(60, (width - 16 - labelRoom) / 4)
    function colX(c) { return 8 + c * colGap }

    function uniq(arr) { return arr.filter(function(x, i) { return arr.indexOf(x) === i }) }
    function sum(arr) { var t = 0; for (var i = 0; i < arr.length; i++) t += arr[i].v; return t }

    // ---- the layout, worked out again when the apps or the size change
    readonly property var lay: build(apps, width, height)
    function build(list, W, Ht) {
        var H = Math.max(120, Ht - headRoom - 8)
        var chains = [], links = []
        list.forEach(function(a) {
            (a.chains || []).forEach(function(c) { chains.push({ a: a.id, u: c[0], d: c[1] || "self", k: c[2], v: c[3] || 1 }) })
        })
        list.forEach(function(a) {
            var mine = chains.filter(function(c) { return c.a === a.id })
            uniq(mine.map(function(c) { return c.u })).forEach(function(u) {
                var mu = mine.filter(function(c) { return c.u === u })
                links.push({ s: "a-" + a.id, t: "u-" + u, v: sum(mu), a: a.id, u: u, d: null, k: null })
                links.push({ s: "u-" + u, t: "p-" + a.id, v: sum(mu), a: a.id, u: u, d: null, k: null })
                uniq(mu.map(function(c) { return c.d })).forEach(function(d) {
                    links.push({ s: "p-" + a.id, t: "d-" + d, v: sum(mu.filter(function(c) { return c.d === d })), a: a.id, u: u, d: d, k: null })
                })
            })
        })
        chains.forEach(function(c) { links.push({ s: "d-" + c.d, t: "k-" + c.k, v: c.v, a: c.a, u: c.u, d: c.d, k: c.k }) })
        var nodes = {}, order = []
        function add(id, col, label, kind, sub, full) {
            if (nodes[id]) return
            nodes[id] = { id: id, col: col, label: label, kind: kind, sub: sub || "", full: full || label, vin: 0, vout: 0 }
            order.push(id)
        }
        list.forEach(function(a) {
            add("a-" + a.id, 0, a.name, "app", sk.models ? (a.sub || "") : "", a.name + " · " + (a.source || ""))
        })
        ;["me", "sbx", "agent"].forEach(function(u) {
            if (!chains.some(function(c) { return c.u === u })) return
            var uu = sk.users[u] || { label: u, sub: "" }
            add("u-" + u, 1, uu.label, "user", uu.sub, (uu.title || u) + " · groups " + ((uu.groups || []).join(", ") || "none"))
        })
        list.forEach(function(a) {
            var p = a.path || {}
            add("p-" + a.id, 2, p.short || "", "path", p.perm || "", (p.full || "") + (p.perm ? " · " + p.perm : ""))
        })
        chains.forEach(function(c) {
            var d = sk.deps[c.d] || { label: c.d === "self" ? "No shared libraries" : c.d }
            add("d-" + c.d, 3, d.label, "dep", "", (d.label || "") + (d.path ? " · " + d.path : (d.pkg ? " · " + d.pkg : "")))
        })
        ;["fs", "net", "gfx", "snd", "input", "cam", "box", "mem"].forEach(function(k) {
            if (!chains.some(function(c) { return c.k === k })) return
            var kk = sk.kernel[k] || { label: k, sub: "" }
            add("k-" + k, 4, kk.label, "kern", kk.sub, kk.label + " · " + (kk.access || kk.sub || ""))
        })
        links.forEach(function(l) { nodes[l.s].vout += l.v; nodes[l.t].vin += l.v })
        var N = order.map(function(id) { var n = nodes[id]; n.v = Math.max(n.vin, n.vout, 0.5); return n })
        var cols = [0, 1, 2, 3, 4].map(function(c) { return N.filter(function(n) { return n.col === c }) })
        var maxN = Math.max.apply(null, cols.map(function(c) { return c.length || 1 }))
        var gap = Math.max(4, Math.min(12, H * 0.28 / maxN))
        var minH = Math.max(6, Math.min(22, (H - gap * (maxN - 1)) / maxN * 0.8))
        // a scale that fits every column, keeping each bar at least minH tall
        var k = 1e9
        cols.forEach(function(c) {
            if (!c.length) return
            var fixed = 0, vsum = 0, kk = (H - gap * (c.length - 1)) / sum(c)
            for (var pass = 0; pass < 3; pass++) {
                fixed = 0; vsum = 0
                c.forEach(function(n) { if (n.v * kk < minH) fixed += minH; else vsum += n.v })
                if (vsum <= 0) break
                kk = Math.max(0.1, (H - gap * (c.length - 1) - fixed) / vsum)
            }
            k = Math.min(k, kk)
        })
        if (k > 1e8) k = 10
        var byId = {}
        cols.forEach(function(c) {
            var tot = 0
            c.forEach(function(n) { n.h = Math.max(minH, n.v * k); tot += n.h })
            tot += gap * Math.max(0, c.length - 1)
            var y = headRoom + Math.max(0, (H - tot) / 2)
            c.forEach(function(n) { n.x = sk.colX(n.col); n.y = y; y += n.h + gap; n.oo = (n.h - n.vout * k) / 2; n.io = (n.h - n.vin * k) / 2; byId[n.id] = n })
        })
        var bySrc = links.slice().sort(function(a, b) { return (byId[a.t].y - byId[b.t].y) || (byId[a.s].y - byId[b.s].y) })
        bySrc.forEach(function(l) { var n = byId[l.s]; l.sy = n.y + Math.max(0, n.oo) + l.v * k / 2; n.oo += l.v * k })
        var byTgt = links.slice().sort(function(a, b) { return (byId[a.s].y - byId[b.s].y) || (byId[a.t].y - byId[b.t].y) })
        byTgt.forEach(function(l) { var n = byId[l.t]; l.ty = n.y + Math.max(0, n.io) + l.v * k / 2; n.io += l.v * k })
        return { nodes: N, links: links, chains: chains, byId: byId, k: k }
    }

    // ---- what the selection lights
    readonly property string selE: lay.byId[sel] ? sel : (apps.length ? "a-" + apps[0].id : "")
    readonly property var litChains: {
        var kind = selE.charAt(0), id = selE.substring(2)
        return lay.chains.filter(function(c) {
            return (kind === "a" || kind === "p") ? c.a === id : kind === "u" ? c.u === id : kind === "d" ? c.d === id : c.k === id
        })
    }
    function isLit(l) {
        return litChains.some(function(c) {
            return c.a === l.a && (l.u === null || c.u === l.u) && (l.d === null || c.d === l.d) && (l.k === null || c.k === l.k)
        })
    }
    readonly property var litNodes: {
        var s = {}
        s[selE] = true
        lay.links.forEach(function(l) { if (isLit(l)) { s[l.s] = true; s[l.t] = true } })
        return s
    }

    // ---- column names
    Repeater {
        model: sk.colGap >= 140
               ? [sk.models ? "AI model · may do" : "App", "Runs as · groups", sk.models ? "Model file · owner" : "Files path · owner",
                  sk.models ? "Runtime" : "Dependencies", "Kernel" + (sk.kernelVersion ? " · Linux " + sk.kernelVersion : "")]
               : [sk.models ? "AI model" : "App", "Runs as", sk.models ? "Model file" : "Files · owner",
                  sk.models ? "Runtime" : "Needs", "Kernel" + (sk.kernelVersion ? " " + sk.kernelVersion : "")]
        delegate: Text { textFormat: Text.PlainText;
            x: sk.colX(index); y: 2
            width: index < 4 ? sk.colGap - 6 : sk.width - x - 4
            elide: Text.ElideRight
            text: modelData.toUpperCase()
            font.family: app.th.font; font.pixelSize: app.fs(10); font.weight: Font.Bold; font.letterSpacing: 0.8
            color: app.th.muted
        }
    }

    Canvas {
        id: cv
        anchors.fill: parent
        property string key: sk.selE + "|" + sk.width + "x" + sk.height + "|" + app.themeName + "|" + sk.lay.links.length + "|" + sk.lay.nodes.length
        onKeyChanged: requestPaint()
        Component.onCompleted: requestPaint()
        onPaint: {
            var c = getContext("2d")
            c.reset()
            var L = sk.lay
            var lit = [], dim = []
            L.links.forEach(function(l) { (sk.isLit(l) ? lit : dim).push(l) })
            function draw(l, col, alpha) {
                var a = L.byId[l.s], b = L.byId[l.t]
                var x0 = a.x + sk.nw, x1 = b.x, xm = (x0 + x1) / 2
                var h = Math.max(1.5, l.v * L.k - 1) / 2
                c.globalAlpha = alpha
                c.fillStyle = col
                // a ribbon of even height: the top edge out, the bottom edge back (a thick stroke would bulge on steep bends)
                c.beginPath()
                c.moveTo(x0, l.sy - h); c.bezierCurveTo(xm, l.sy - h, xm, l.ty - h, x1, l.ty - h)
                c.lineTo(x1, l.ty + h); c.bezierCurveTo(xm, l.ty + h, xm, l.sy + h, x0, l.sy + h)
                c.closePath(); c.fill()
            }
            dim.forEach(function(l) { draw(l, sk.ring, app.th.dark ? 0.75 : 0.45) })
            lit.forEach(function(l) { draw(l, app.th.primary, 0.5) })
            c.globalAlpha = 1
        }
    }

    // ---- bars and names
    Repeater {
        model: sk.lay.nodes
        delegate: Item {
            id: nd
            readonly property bool on: !!sk.litNodes[modelData.id]
            readonly property bool picked: modelData.id === sk.selE
            readonly property bool showSub: modelData.sub !== "" && modelData.h >= 22
            x: modelData.x; y: modelData.y
            width: (modelData.col < 4 ? sk.colGap - 4 : sk.width - modelData.x - 2); height: modelData.h
            Rectangle {
                width: sk.nw; height: parent.height; radius: 2
                color: nd.picked ? app.th.amber : nd.on ? app.th.primary : app.th.muted
            }
            Column {
                x: sk.nw + 5; width: parent.width - sk.nw - 7
                anchors.verticalCenter: parent.verticalCenter
                Text { textFormat: Text.PlainText;
                    width: parent.width; elide: modelData.kind === "path" ? Text.ElideLeft : Text.ElideRight
                    text: modelData.label
                    font.family: modelData.kind === "path" ? app.th.mono : app.th.font
                    font.pixelSize: app.fs(11); font.weight: nd.picked ? Font.Bold : Font.Medium
                    color: nd.on ? app.th.text : app.th.muted
                    style: Text.Outline; styleColor: app.th.bg
                }
                Text { textFormat: Text.PlainText;
                    visible: nd.showSub
                    width: parent.width; elide: Text.ElideRight
                    text: modelData.sub
                    font.family: modelData.kind === "path" ? app.th.mono : app.th.font
                    font.pixelSize: app.fs(9.5); color: app.th.muted
                    style: Text.Outline; styleColor: app.th.bg
                }
            }
            MouseArea {
                id: nma
                x: -4; y: -3; width: parent.width + 4; height: parent.height + 6
                hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: sk.picked(modelData.id)
                ToolTip.visible: containsMouse; ToolTip.delay: 500; ToolTip.text: modelData.full
            }
        }
    }
}
