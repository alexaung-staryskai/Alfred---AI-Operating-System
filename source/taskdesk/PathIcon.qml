// Licensed under the Apache License, Version 2.0. See LICENSE.
// v0.8.2 Home: a line icon from a 24 px SVG path given right here (d), for the new Home and its bars.
import QtQuick

Canvas {
    id: pi
    property string d: ""
    property color ink: app.th.text
    property real line: 1.8
    property bool filled: false
    width: 20; height: 20
    Accessible.ignored: true
    onDChanged: requestPaint()
    onInkChanged: requestPaint()
    onWidthChanged: requestPaint()
    onPaint: {
        var c = getContext("2d")
        c.clearRect(0, 0, width, height)
        if (!d) return
        c.save(); c.scale(width / 24, height / 24)
        c.strokeStyle = ink; c.fillStyle = ink; c.lineWidth = line; c.lineCap = "round"; c.lineJoin = "round"
        c.beginPath(); c.path = d
        if (filled) c.fill(); else c.stroke()
        c.restore()
    }
}
