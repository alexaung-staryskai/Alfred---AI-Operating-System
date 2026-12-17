import QtQuick
import QtQuick.Layouts

// v0.8 plan before acting: the short plan at the top of the task window, ticked off as the task goes.
// plan: {steps: [{kind, label, text, state: todo|doing|done, route}], source: new|saved, from_date}
// A step that took another route than it named (plan B) says which.
// Licensed under the Apache License, Version 2.0.
Rectangle {
    id: ps
    property var plan: null
    readonly property var steps: (plan && plan.steps) || []
    visible: steps.length > 0
    implicitHeight: visible ? pcol.implicitHeight + 20 : 0
    radius: app.th.radius; color: app.th.soft
    border.width: app.th.helm ? 0 : 1; border.color: app.th.line

    function when(ts) { return ts ? Qt.formatDate(new Date(ts * 1000), "d MMM") : "" }

    ColumnLayout {
        id: pcol; x: 12; y: 10; width: parent.width - 24; spacing: 6
        RowLayout {
            Layout.fillWidth: true; spacing: 8
            Text { textFormat: Text.PlainText; text: app.th.up("Plan"); font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.Bold
                   font.letterSpacing: 0.8; color: app.th.muted }
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight
                   text: ps.plan && ps.plan.source === "saved" ? "Started from a saved plan" + (ps.plan.from_date ? " (" + ps.when(ps.plan.from_date) + ")" : "")
                                                               : "Planned before acting"
                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            Text { textFormat: Text.PlainText; text: ps.steps.filter(function(s) { return s.state === "done" }).length + " of " + ps.steps.length
                   font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.muted }
        }
        Repeater {
            model: ps.steps
            delegate: RowLayout {
                Layout.fillWidth: true; spacing: 8
                readonly property bool done: modelData.state === "done"
                readonly property bool doing: modelData.state === "doing"
                Rectangle {
                    Layout.alignment: Qt.AlignTop; Layout.topMargin: 2
                    width: 16; height: 16; radius: app.th.helm ? 2 : 8
                    color: done ? app.th.good : "transparent"
                    border.width: done ? 0 : 2; border.color: doing ? app.th.primary : app.th.line
                    Text { anchors.centerIn: parent; visible: done; text: "✓"; font.pixelSize: app.fs(11); font.weight: Font.Bold; color: app.th.inkAccent }
                    Rectangle { anchors.centerIn: parent; visible: doing; width: 6; height: 6; radius: 3; color: app.th.primary }
                }
                Text { textFormat: Text.PlainText; Layout.preferredWidth: 86; Layout.alignment: Qt.AlignTop; text: modelData.label; elide: Text.ElideRight
                       font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: app.th.text }
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap
                       text: modelData.text + (modelData.route ? "  ·  via " + modelData.route : "")
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: done ? app.th.muted : app.th.text }
            }
        }
    }
}
