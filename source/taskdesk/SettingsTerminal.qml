import QtQuick
import QtQuick.Layouts

// Settings, Terminal (v0.8): what Svareon sees in your terminal windows and when it offers help (aiosd/termai.py).
// GET /api/term/settings, POST /api/term/settings {watch_new} | {on_fail}, POST /api/term/always {command, remove: true}.
// Only you can change these: anything that lets Svareon see or send more asks for your computer password in the system's
// own password box; seeing or sending less never does. Hiding secrets has no off switch.
// Licensed under the Apache License, Version 2.0.
ColumnLayout {
    id: ts
    spacing: 14
    property var d: ({ watch_new: true, on_fail: "offer", exact: [], hidden_kinds: [], keep_lines: 200, can_save: true })
    property string busy: ""            // what waits for the password box
    property string msg: ""
    readonly property var failPicks: [["offer", "Offer help, wait for F1", "A dim line says the command failed. Nothing goes to the AI until you press F1 or type ai fix."],
                                      ["auto", "Explain it straight away", "The failed command and its output (secrets hidden) go to the AI at once, and the help card opens."],
                                      ["nothing", "Say nothing", "No line and no card. F1 and ai fix still work when you want them."]]
    function load() { app.api("GET", "/api/term/settings", null, function(o, code) { if (code === 200 && o && o.on_fail) ts.d = o }) }
    function post(path, body, what, done) {
        ts.busy = what; ts.msg = ""
        app.api("POST", path, body, function(o, code) {
            ts.busy = ""
            if (code === 200 && o && o.on_fail) { ts.d = o; if (done) app.say(done) }
            else { ts.msg = (o && o.password) ? "Not saved: the password box was closed." : ((o && o.error) || "That wasn't saved."); ts.load() }
        })
    }
    onVisibleChanged: if (visible) load()
    Component.onCompleted: if (visible) load()

    component Line: Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text }
    component Sub: Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(12.5); color: app.th.muted }

    // ---- who can change this
    Panel {
        Layout.fillWidth: true; stripe: app.th.c2
        RowLayout {
            width: parent.width; spacing: 12
            LineIcon { name: "lock"; width: 18; height: 18; ink: app.th.text; Layout.alignment: Qt.AlignTop }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 4
                Line { text: "Only you can change these. Letting Svareon see or send more asks for your computer password; seeing or sending less never does. The AI can't change them, and an ask to change them from the terminal or a task is refused and logged." }
                Sub { text: "In a terminal, type ? and what you want in plain words, or press F1 after a command fails. Each command Svareon proposes runs only after your key, as you, in that terminal. There is no run all." }
                Sub { visible: ts.busy !== "" || ts.msg !== ""; color: ts.msg !== "" ? app.th.amberText : app.th.text
                      text: ts.busy !== "" ? "Waiting for the system password box. Type your computer password there; the AI can't see it or press its buttons." : ts.msg }
                Sub { visible: !ts.d.can_save; color: app.th.amberText; text: "Saving isn't possible here: the password helper isn't installed on this computer." }
            }
        }
    }

    // ---- watching new terminals
    Panel {
        Layout.fillWidth: true; stripe: app.th.c3
        ColumnLayout {
            width: parent.width; spacing: 10
            SectionHead { text: "Terminal windows"; block: app.th.c3 }
            RowLayout {
                Layout.fillWidth: true; spacing: 12
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 2
                    Line { text: "Let Svareon see new terminals" }
                    Sub { text: "The window title then says ● Svareon sees this terminal. Ctrl+Shift+P pauses one window, and again resumes it. Svareon only reads a terminal when you ask (start the line with ? or press Ctrl+Shift+A), press F1 or type ai fix." }
                }
                Switch2 { on: !!ts.d.watch_new; enabled2: ts.busy === "" && ts.d.can_save; Layout.alignment: Qt.AlignTop
                          onToggled: ts.post("/api/term/settings", { watch_new: !ts.d.watch_new }, "watch",
                                             !ts.d.watch_new ? "New terminals: Svareon sees them" : "New terminals: Svareon doesn't see them") }
            }
        }
    }

    // ---- when a command fails
    Panel {
        Layout.fillWidth: true; stripe: app.th.c4
        ColumnLayout {
            width: parent.width; spacing: 8
            SectionHead { text: "When a command fails"; block: app.th.c4 }
            Repeater {
                model: ts.failPicks
                delegate: Rectangle {
                    readonly property bool cur: ts.d.on_fail === modelData[0]
                    Layout.fillWidth: true; implicitHeight: fcol.implicitHeight + 20; radius: app.th.radius
                    color: cur ? app.th.soft : (fma.containsMouse ? app.th.hover : "transparent")
                    border.width: 1; border.color: cur ? app.th.primary : app.th.line
                    Rectangle { x: 12; y: 13; width: 16; height: 16; radius: 8; color: "transparent"; border.width: 2
                                border.color: parent.cur ? app.th.primary : app.th.muted
                                Rectangle { anchors.centerIn: parent; width: 8; height: 8; radius: 4; visible: parent.parent.cur; color: app.th.primary } }
                    ColumnLayout {
                        id: fcol; x: 40; y: 10; width: parent.width - 52; spacing: 2
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: modelData[1] + (modelData[0] === "offer" ? "  (default)" : "")
                               font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: parent.parent.cur ? Font.DemiBold : Font.Normal; color: app.th.text }
                        Sub { text: modelData[2] }
                    }
                    MouseArea { id: fma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: if (!parent.cur && ts.busy === "" && ts.d.can_save)
                                               ts.post("/api/term/settings", { on_fail: modelData[0] }, "fail", "When a command fails: " + modelData[1]) }
                }
            }
            Sub { text: "Explain it straight away sends more, so it asks for your password. The other two never do." }
        }
    }

    // ---- Always allow: exact lines
    Panel {
        Layout.fillWidth: true; stripe: app.th.c1
        ColumnLayout {
            width: parent.width; spacing: 8
            SectionHead { text: "Always allowed in the terminal"; block: app.th.c1 }
            Sub { text: "Each line runs without its Run key when Svareon proposes exactly that line. A line that differs at all still asks. Lines with sudo, su, pkexec or doas can never be added. You add a line in the terminal with the a key; it asks for your password." }
            Line { visible: !(ts.d.exact || []).length; color: app.th.muted; text: "Nothing yet." }
            Repeater {
                model: ts.d.exact || []
                delegate: RowLayout {
                    Layout.fillWidth: true; spacing: 10
                    Rectangle {
                        Layout.fillWidth: true; implicitHeight: cmdText.implicitHeight + 14; radius: app.th.radius; color: app.th.codeBg
                        border.width: 1; border.color: app.th.line
                        Text { textFormat: Text.PlainText; id: cmdText; x: 10; y: 7; width: parent.width - 20; wrapMode: Text.WrapAnywhere; text: modelData
                               font.family: app.th.mono; font.pixelSize: app.fs(13); color: app.th.text }
                    }
                    Btn { small: true; kind: "ghost"; text: "Remove"; enabled2: ts.busy === ""
                          onClicked: ts.post("/api/term/always", { command: modelData, remove: true }, "", "Always allow taken away: " + modelData) }
                }
            }
        }
    }

    // ---- what Svareon keeps and hides
    Panel {
        Layout.fillWidth: true; stripe: app.th.c5
        ColumnLayout {
            width: parent.width; spacing: 8
            SectionHead { text: "What is kept, and what is hidden"; block: app.th.c5 }
            RowLayout {
                Layout.fillWidth: true; spacing: 12
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 2
                    Line { text: "Kept: the last " + (ts.d.keep_lines || 200) + " lines of each window, in memory only" }
                    Sub { text: "Nothing is written to disk, and closing the window forgets it. Typing at a password prompt is never kept. The action log notes how many lines the AI read, never the text." }
                }
            }
            RowLayout {
                Layout.fillWidth: true; spacing: 12
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 2
                    Line { text: "Secrets are hidden before the AI reads anything" }
                    Sub { text: "There is no off switch. Hidden: " + (ts.d.hidden_kinds || []).join(", ") + "." }
                }
                Rectangle { Layout.alignment: Qt.AlignTop; implicitWidth: alw.implicitWidth + 16; implicitHeight: alw.implicitHeight + 8; radius: app.th.radius
                            color: app.th.soft; border.width: 1; border.color: app.th.line
                            Text { id: alw; anchors.centerIn: parent; text: "Always on"; font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: app.th.text } }
            }
        }
    }
}
