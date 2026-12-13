import QtQuick

// A line icon drawn from one of the design's 24 px SVG paths (app.iconPaths).
Canvas {
    id: li
    property string name: "spark"
    property color ink: app.th.text
    width: 18; height: 18
    onInkChanged: requestPaint()
    onNameChanged: requestPaint()
    onWidthChanged: requestPaint()
    onPaint: { var c = getContext("2d"); c.clearRect(0, 0, width, height); app.paintIcon(c, li.name, width, li.ink) }
}
