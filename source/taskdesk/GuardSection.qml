import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Safety > Injection guard (v0.7): always on, with no off switch. What it protects, how it works, and what it stopped.
// It shows the "guard" part of GET /api/safety (or GET /api/guard). Blocked attempts have no Allow button: if the person
// wants the change, they make it themselves in Settings, where saving asks for their password.
// Licensed under the Apache License, Version 2.0.
Rectangle {
    id: gs
    property var g: ({})                 // the guard view
    property var open: ({})              // attempts whose quote is open
    property bool showHow: true
    radius: app.th.cardRadius; color: app.th.card; border.width: app.th.hud ? 2 : 1; border.color: app.th.good
    implicitHeight: col.implicitHeight + 24
    readonly property var tries: g.tries || []
    function srcLabel(t) {
        return t.kind === "policy" ? "Policy" : t.kind === "protect" ? (t.source || "A tool call") : (t.source || "Untrusted text")
    }
    ColumnLayout {
        id: col; x: 14; y: 12; width: parent.width - 28; spacing: 8
        RowLayout { Layout.fillWidth: true; spacing: 10
            LineIcon { width: 22; height: 22; name: "shield"; ink: app.th.good }
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: app.th.up("Injection guard"); font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.Bold; color: app.th.text
                   font.letterSpacing: app.th.caps ? 1 : 0 }
            Rectangle { implicitWidth: on.implicitWidth + 16; implicitHeight: 22; radius: 11; color: app.th.soft; border.width: 1; border.color: app.th.good
                Text { id: on; anchors.centerIn: parent; text: "Always on"; font.family: app.th.font; font.pixelSize: app.fs(11.5); font.weight: Font.DemiBold; color: app.th.good } } }
        Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(12.5); color: app.th.text
               text: "Cleans hidden orders out of files, mail and web pages, and stops any agent from changing your settings, permissions, "
                     + "policies, system prompt or profile. It has no off switch, so nothing can turn it off for you." }
        Text { textFormat: Text.PlainText; Layout.fillWidth: true; font.family: app.th.font; font.pixelSize: app.fs(12.5); font.weight: Font.DemiBold
               color: (gs.g.today || 0) > 0 ? app.th.danger : app.th.muted
               text: (gs.g.today || 0) === 0 ? "Nothing blocked today." : (gs.g.today === 1 ? "1 blocked today" : gs.g.today + " blocked today") }

        // what it protects
        Rectangle {
            Layout.fillWidth: true; implicitHeight: 24; radius: app.th.radius; color: app.th.soft
            RowLayout { x: 10; width: parent.width - 20; anchors.verticalCenter: parent.verticalCenter; spacing: 8
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: app.th.up("Protected"); font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.Bold; color: app.th.muted }
                Text { textFormat: Text.PlainText; Layout.preferredWidth: 58; text: app.th.up("AI reads"); font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.Bold; color: app.th.muted }
                Text { textFormat: Text.PlainText; Layout.preferredWidth: 72; text: app.th.up("Who changes"); font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.Bold; color: app.th.muted } }
        }
        Repeater {
            model: gs.g.protected || []
            delegate: RowLayout {
                Layout.fillWidth: true; Layout.leftMargin: 10; Layout.rightMargin: 10; spacing: 8
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: modelData.name; elide: Text.ElideRight; font.family: app.th.font; font.pixelSize: app.fs(12.5); color: app.th.text }
                Text { textFormat: Text.PlainText; Layout.preferredWidth: 58; text: modelData.read; font.family: app.th.font; font.pixelSize: app.fs(12.5); font.weight: Font.DemiBold
                       color: modelData.read === "Never" ? app.th.danger : app.th.good }
                Text { Layout.preferredWidth: 72; text: "You only"; font.family: app.th.font; font.pixelSize: app.fs(12.5); color: app.th.text }
            }
        }

        // how it works
        RowLayout { Layout.fillWidth: true; Layout.topMargin: 4
            Text { Layout.fillWidth: true; text: "How it works"; font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.Bold; color: app.th.text }
            Text { textFormat: Text.PlainText; text: gs.showHow ? "Hide" : "Show"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.dark ? app.th.primary : app.th.accent
                   MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: gs.showHow = !gs.showHow } } }
        Repeater {
            model: gs.showHow ? (gs.g.how || []) : []
            delegate: RowLayout { Layout.fillWidth: true; spacing: 8
                Rectangle { Layout.alignment: Qt.AlignTop; implicitWidth: 20; implicitHeight: 20; radius: 10; color: app.th.soft; border.width: 1; border.color: app.th.line
                    Text { textFormat: Text.PlainText; anchors.centerIn: parent; text: index + 1; font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.Bold; color: app.th.text } }
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: modelData; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text } }
        }

        // blocked attempts
        Text { Layout.topMargin: 6; text: "Blocked attempts"; font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.Bold; color: app.th.text }
        Text { visible: !gs.tries.length; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: "None yet."
               font.family: app.th.font; font.pixelSize: app.fs(12.5); color: app.th.muted }
        Repeater {
            model: gs.tries.slice(0, 12)
            delegate: ColumnLayout {
                Layout.fillWidth: true; spacing: 3
                readonly property bool qOpen: !!gs.open[modelData.id] || (index === 0 && gs.open[modelData.id] === undefined)
                Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: app.th.line }
                RowLayout { Layout.fillWidth: true; Layout.topMargin: 4; spacing: 6
                    Rectangle { implicitWidth: bl.implicitWidth + 12; implicitHeight: 20; radius: 10; color: "transparent"; border.width: 1; border.color: app.th.danger
                        Text { textFormat: Text.PlainText; id: bl; anchors.centerIn: parent; text: modelData.kind === "policy" ? "Policy" : "Blocked"; font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.DemiBold; color: app.th.danger } }
                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: gs.srcLabel(modelData); font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                    Text { textFormat: Text.PlainText; text: (modelData.today ? "" : (modelData.day || "") + " ") + (modelData.time || ""); font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.muted } }
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: modelData.title || ""; font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.Bold; color: app.th.text }
                Rectangle {
                    visible: parent.qOpen && !!modelData.quote
                    Layout.fillWidth: true; implicitHeight: qc.implicitHeight + 14; radius: app.th.radius; color: app.th.codeBg; border.width: 1; border.color: app.th.line
                    ColumnLayout { id: qc; x: 8; y: 7; width: parent.width - 16; spacing: 2
                        Text { textFormat: Text.PlainText; text: app.th.up(modelData.kind === "protect" ? "What it tried to do (shown as data)" : "What it said (untrusted text, shown as data)"); font.family: app.th.font; font.pixelSize: app.fs(10.5); font.weight: Font.Bold; color: app.th.muted }
                        Text { Layout.fillWidth: true; wrapMode: Text.WrapAnywhere; text: modelData.quote || ""; textFormat: Text.PlainText
                               font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.text } } }
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: modelData.why || ""; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text }
                RowLayout { Layout.fillWidth: true; spacing: 14
                    Text { textFormat: Text.PlainText; visible: !!modelData.quote; text: parent.parent.qOpen ? "Hide what it said" : "Show what it said"
                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.dark ? app.th.primary : app.th.accent
                           MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                       onClicked: { var m = gs.open; m[modelData.id] = !parent.parent.parent.qOpen; gs.open = m; gs.openChanged() } } }
                    Text { visible: !!modelData.task_id; text: "Open the task"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.dark ? app.th.primary : app.th.accent
                           MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: app.openDetails(modelData.task_id) } } }
            }
        }
        Text { textFormat: Text.PlainText; Layout.fillWidth: true; Layout.topMargin: 4; wrapMode: Text.WordWrap; text: gs.g.note || ""
               font.family: app.th.font; font.pixelSize: app.fs(11.5); color: app.th.muted }
    }
}
