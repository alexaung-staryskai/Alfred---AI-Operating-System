import QtQuick
import QtQuick.Layouts

// A chart the AI asked for with one "::chart" line. Svareon draws it; the AI only
// sends labels and numbers, which aiosd checked against what the AI read.
Rectangle {
    id: cv
    property var c: ({ kind: "bar", title: "", labels: [], values: [], src: "" })
    Layout.fillWidth: true
    implicitHeight: 250
    radius: app.th.radius
    color: app.th.codeBg
    border.width: 1; border.color: app.th.line
    onCChanged: cnv.requestPaint()

    function fmt(v) {
        if (Math.abs(v) >= 1000) return Math.round(v).toLocaleString(Qt.locale(), "f", 0)
        return (Math.round(v * 100) / 100).toString()
    }

    Text { textFormat: Text.PlainText;
        id: ttl
        x: 12; y: 10; width: parent.width - 24
        text: app.th.up(cv.c.title || "")
        font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.Bold
        font.letterSpacing: app.th.caps ? 1 : 0
        color: app.th.text; elide: Text.ElideRight
    }
    Canvas {
        id: cnv
        x: 12; y: ttl.y + ttl.height + 8
        width: parent.width - 24; height: parent.height - y - 30
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        Connections { target: app; function onThemeNameChanged() { cnv.requestPaint() } }
        onPaint: {
            var g = getContext("2d")
            g.reset()
            var labels = cv.c.labels || [], vals = cv.c.values || [], n = vals.length
            if (!n) return
            var col = app.th.series
            g.font = "11px '" + app.th.font + "'"
            g.textBaseline = "middle"
            if (cv.c.kind === "pie") {
                var tot = 0
                for (var i = 0; i < n; i++) tot += Math.max(0, vals[i])
                var r = Math.min(height, width * 0.45) / 2 - 4, cx = r + 4, cy = height / 2, a = -Math.PI / 2
                for (i = 0; i < n; i++) {
                    var da = tot > 0 ? Math.max(0, vals[i]) / tot * Math.PI * 2 : 0
                    g.beginPath(); g.moveTo(cx, cy); g.arc(cx, cy, r, a, a + da); g.closePath()
                    g.fillStyle = col[i % col.length]; g.fill()
                    g.strokeStyle = app.th.codeBg; g.lineWidth = 2; g.stroke()
                    a += da
                }
                var lx = cx + r + 24
                for (i = 0; i < n; i++) {
                    var ly = 10 + i * 18
                    if (ly > height - 6) break
                    g.fillStyle = col[i % col.length]; g.fillRect(lx, ly - 5, 10, 10)
                    g.fillStyle = app.th.text
                    g.fillText(labels[i] + "  " + cv.fmt(vals[i]) + (tot > 0 ? "  (" + Math.round(vals[i] / tot * 100) + "%)" : ""), lx + 16, ly)
                }
                return
            }
            var mx = 0, mn = 0
            for (i = 0; i < n; i++) { mx = Math.max(mx, vals[i]); mn = Math.min(mn, vals[i]) }
            if (mx === mn) mx = mn + 1
            var left = 54, bottom = height - 22, top = 6, w = width - left - 6
            var y = function(v) { return bottom - (v - mn) / (mx - mn) * (bottom - top) }
            // grid and axis numbers
            g.strokeStyle = app.th.line; g.lineWidth = 1; g.fillStyle = app.th.muted; g.textAlign = "right"
            for (var k = 0; k <= 4; k++) {
                var v = mn + (mx - mn) * k / 4, yy = Math.round(y(v)) + 0.5
                g.beginPath(); g.moveTo(left, yy); g.lineTo(left + w, yy); g.stroke()
                g.fillText(cv.fmt(v), left - 6, yy)
            }
            g.textAlign = "center"
            var step = w / n
            for (i = 0; i < n; i++) {
                if (n <= 12 || i % Math.ceil(n / 12) === 0)
                    g.fillText(String(labels[i]).substring(0, 10), left + step * (i + 0.5), bottom + 12)
            }
            if (cv.c.kind === "line") {
                g.strokeStyle = col[0]; g.lineWidth = 2.5; g.beginPath()
                for (i = 0; i < n; i++) {
                    var px = left + step * (i + 0.5)
                    if (i === 0) g.moveTo(px, y(vals[i])); else g.lineTo(px, y(vals[i]))
                }
                g.stroke()
                g.fillStyle = col[0]
                for (i = 0; i < n; i++) { g.beginPath(); g.arc(left + step * (i + 0.5), y(vals[i]), 3.5, 0, Math.PI * 2); g.fill() }
            } else {
                var bw = Math.max(4, step * 0.62)
                for (i = 0; i < n; i++) {
                    var y0 = y(Math.max(0, mn)), y1 = y(vals[i])
                    g.fillStyle = col[0]
                    g.fillRect(left + step * (i + 0.5) - bw / 2, Math.min(y0, y1), bw, Math.max(1, Math.abs(y1 - y0)))
                }
            }
        }
    }
    Text { textFormat: Text.PlainText;
        x: 12; anchors.bottom: parent.bottom; anchors.bottomMargin: 7; width: parent.width - 24
        text: "From " + (cv.c.src || "what the AI read") + " · drawn on this computer"
        font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted; elide: Text.ElideRight
    }
}
