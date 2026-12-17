import QtQuick
import QtQuick.Layouts
import "esc.js" as Esc

// v0.8 "Understood as": the kind the ask was sorted into, in the service's fixed words (never the model's), with
// Change. Picking another kind restarts the task from that kind (POST /api/think/kind); the line then says you
// changed it. Shown on the task window, the first ask or approval card and desk rows. No task waits for this.
// Licensed under the Apache License, Version 2.0.
ColumnLayout {
    id: u
    property var t: ({})
    property bool compact: false          // one line, no Change (desk rows)
    property bool open: false
    readonly property var th: t.think || ({})
    readonly property var kinds: [["news", "News"], ["mail", "Mail"], ["site", "Site"], ["files", "Files"], ["system", "System"], ["write", "Writing"], ["calendar", "Calendar"], ["reminder", "Reminder"], ["maths", "Maths"], ["general", "General"]]
    visible: !!th.understood
    spacing: 6
    // tests only: a snapshot whose open hooks include think-change shows the list open
    Component.onCompleted: if (!compact && Qt.application.arguments.join(" ").indexOf("think-change") >= 0) open = true

    function pick(k) {
        u.open = false
        if (k === th.kind) return
        app.api("POST", "/api/think/kind", { task: t.id, kind: k }, function(o, code) {
            if (code !== 200) app.say((o && o.error) || "Couldn't change it")
            app.refresh()
        })
    }

    RowLayout {
        Layout.fillWidth: true; spacing: 8
        Rectangle { width: 6; height: 6; radius: app.th.helm ? 0 : 3; color: app.th.accent; Layout.alignment: Qt.AlignVCenter }
        Text {
            Layout.fillWidth: true; textFormat: Text.StyledText; wrapMode: u.compact ? Text.NoWrap : Text.WordWrap
            elide: Text.ElideRight; maximumLineCount: u.compact ? 1 : 2
            readonly property var parts: String(u.th.understood || "").replace(/^Understood as: /, "").split(" · ")
            text: "Understood as: <b>" + Esc.esc(parts[0] || "") + "</b>" + (parts[1] ? " · " + Esc.esc(parts[1]) : "")
                  + (u.th.kind_by === "you" ? "  <i>(you changed it)</i>"
                     : u.th.kind_by === "words" ? "  <i>(guessed from the words: the AI couldn't be asked)</i>" : "")
            font.family: app.th.font; font.pixelSize: app.fs(u.compact ? 12 : 13); color: app.th.muted
        }
        Btn { visible: !u.compact; small: true; kind: u.open ? "primary" : "ghost"; text: u.open ? "Close" : "Change"
              onClicked: u.open = !u.open }
    }
    ColumnLayout {
        Layout.fillWidth: true; visible: u.open && !u.compact; spacing: 6
        Flow {
            Layout.fillWidth: true; spacing: 6
            Repeater {
                model: u.kinds
                Btn { small: true; text: (u.th.kind === modelData[0] ? "✓ " : "") + modelData[1]
                      kind: u.th.kind === modelData[0] ? "primary" : "normal"; onClicked: u.pick(modelData[0]) }
            }
        }
        Text { Layout.fillWidth: true; wrapMode: Text.WordWrap
               text: "Pick what this ask is about. The task starts again from that kind, and the card notes that you changed it."
               font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
    }
}
