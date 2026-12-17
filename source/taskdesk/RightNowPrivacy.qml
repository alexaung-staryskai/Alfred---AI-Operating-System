import QtQuick
import QtQuick.Layouts

// Settings › Privacy › The right-now note (v0.8). Each task starts with five short lines about this computer:
// the window in front, other open windows, free memory, the network and the battery. The switch leaves window
// titles out (app names only). Turning titles back on asks for your computer password; the AI can't change it.
// GET /api/think/rightnow shows the note as it would be written now.
// Licensed under the Apache License, Version 2.0.
Panel {
    id: rp
    property var d: ({})
    signal save(string key, var value)
    property var note: null
    stripe: app.th.c1
    function load() { app.api("GET", "/api/think/rightnow", null, function(o, code) { if (code === 200 && o) rp.note = o }) }
    onVisibleChanged: if (visible) load()
    Component.onCompleted: if (visible) load()
    onDChanged: if (visible) load()

    ColumnLayout {
        width: parent.width; spacing: 8
        SectionHead { text: "The right-now note"; block: app.th.c1 }
        Text { Layout.fillWidth: true; wrapMode: Text.WordWrap
               text: "Each task starts with five short lines about this computer, so the AI knows what you have open. Svareon writes them, never the AI."
               font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
        RowLayout {
            Layout.fillWidth: true; spacing: 12
            ColumnLayout { Layout.fillWidth: true; spacing: 2
                Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: "🔒 Window titles in the right-now note"
                       font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text }
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap
                       text: rp.d.rightnow_titles === false ? "Off: the note names apps only. Turning titles back on asks for your password."
                             : "On: page and file names in window titles are read as page text, never as instructions. Private windows, password managers and the password box only ever show the app's name."
                       font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted } }
            Switch2 { Layout.alignment: Qt.AlignTop; on: rp.d.rightnow_titles !== false
                      onToggled: rp.save("rightnow_titles", !(rp.d.rightnow_titles !== false)) }
        }
        Text { text: "As it would be written now"; font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: app.th.text
               visible: !!rp.note }
        Rectangle {
            Layout.fillWidth: true; visible: !!rp.note; implicitHeight: pt.implicitHeight + 16; radius: app.th.radius
            color: app.th.soft; border.width: 1; border.color: app.th.line
            Text { textFormat: Text.PlainText; id: pt; x: 10; y: 8; width: parent.width - 20; wrapMode: Text.Wrap; text: rp.note ? rp.note.text : ""
                   font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.text }
        }
        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; visible: !!rp.note
               text: rp.note ? "About " + rp.note.tokens_est + " tokens for each task." : ""
               font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
    }
}
