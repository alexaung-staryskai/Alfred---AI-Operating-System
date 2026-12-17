import QtQuick
import QtQuick.Layouts

// v0.8 "What the AI could use": the exact right-now note the service wrote for this task's last turn (five lines),
// what was left out of it and why, and about how many tokens it took. The model never writes this note.
// Licensed under the Apache License, Version 2.0.
ColumnLayout {
    id: rn
    property var t: ({})
    readonly property var note: (t.think || {}).rightnow || null
    readonly property var leftOut: (note && note.left_out) || []
    visible: !!note
    spacing: 6

    function why(w) { return ({ private: "private window", flagged: "the title read like an instruction", "titles off": "window titles are off" })[w] || w }

    Text { textFormat: Text.PlainText; text: app.th.up("What the AI could use"); font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.Bold
           font.letterSpacing: 0.8; color: app.th.muted }
    Rectangle {
        Layout.fillWidth: true; implicitHeight: ncol.implicitHeight + 18; radius: app.th.radius
        color: app.th.soft; border.width: 1; border.color: app.th.line
        Column {
            id: ncol; x: 10; y: 9; width: parent.width - 20; spacing: 4
            Text { text: "Right now"; font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: app.th.text }
            TextEdit { id: nt; width: parent.width; readOnly: true; selectByMouse: true; wrapMode: TextEdit.Wrap
                       text: rn.note ? rn.note.text : ""; font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.text
                       selectionColor: app.th.primary; selectedTextColor: app.th.inkAccent }
        }
    }
    Text { textFormat: Text.PlainText;
        Layout.fillWidth: true; wrapMode: Text.WordWrap; visible: rn.leftOut.length > 0
        text: "Only the app's name for: " + rn.leftOut.map(function(x) { return x.app + " (" + rn.why(x.why) + ")" }).join(", ") + "."
        font.family: app.th.font; font.pixelSize: app.fs(12); color: rn.leftOut.some(function(x) { return x.why === "flagged" }) ? app.th.amberText : app.th.muted
    }
    Text {
        Layout.fillWidth: true; wrapMode: Text.WordWrap
        text: "Written by Svareon when the task started, after the fixed part of the AI's instructions. About "
              + (rn.note ? rn.note.tokens_est : 0) + " tokens." + (rn.note && rn.note.titles === false ? " Window titles are off (Settings › Privacy)." : "")
        font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
    }
}
