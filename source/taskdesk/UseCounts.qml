import QtQuick

// v0.8: a task card's Used line as three small counts ("1 skill · 1 app · 5 tools"); each opens the task's window at
// that tab. Read only, like the tabs themselves (TaskUsed.qml).
//
// Licensed under the Apache License, Version 2.0.
Row {
    id: uc
    property var t: ({})
    readonly property var c: (t.use || {}).counts || ({})
    visible: !!t.id && ((c.skills || 0) + (c.apps || 0) + (c.tools || 0)) > 0
    spacing: 4
    Repeater {
        model: [["skills", c.skills || 0, "skill"], ["apps", c.apps || 0, "app"], ["tools", c.tools || 0, "tool"]]
        delegate: Row {
            spacing: 4
            Text { visible: index > 0; text: "·"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            Text { textFormat: Text.PlainText;
                text: modelData[1] + " " + modelData[2] + (modelData[1] === 1 ? "" : "s")
                font.family: app.th.font; font.pixelSize: app.fs(12); font.underline: cma.containsMouse; color: app.th.muted
                MouseArea { id: cma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: app.openDetails(uc.t.id, modelData[0]) }
            }
        }
    }
}
