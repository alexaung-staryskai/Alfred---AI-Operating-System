import QtQuick

// The last 60 seconds of one number (0 to 100), drawn as a filled line.
Rectangle {
    id: sp
    property var values: []
    property color tint: app.th.accent
    radius: app.th.radius; color: app.th.soft
    onValuesChanged: cv.requestPaint()
    onTintChanged: cv.requestPaint()
    Canvas {
        id: cv
        anchors.fill: parent
        onWidthChanged: requestPaint()
        onPaint: {
            var c = getContext("2d"), v = sp.values || [], n = 60
            c.clearRect(0, 0, width, height)
            if (v.length < 2) return
            var step = width / (n - 1), x0 = width - (v.length - 1) * step
            function y(p) { return height - 2 - (height - 4) * Math.min(100, Math.max(0, p || 0)) / 100 }
            c.beginPath(); c.moveTo(x0, height)
            for (var i = 0; i < v.length; i++) c.lineTo(x0 + i * step, y(v[i]))
            c.lineTo(width, height); c.closePath()
            c.fillStyle = Qt.rgba(sp.tint.r, sp.tint.g, sp.tint.b, 0.18); c.fill()
            c.beginPath()
            for (var j = 0; j < v.length; j++) { if (j === 0) c.moveTo(x0, y(v[0])); else c.lineTo(x0 + j * step, y(v[j])) }
            c.strokeStyle = sp.tint; c.lineWidth = 1.6; c.stroke()
        }
    }
}
