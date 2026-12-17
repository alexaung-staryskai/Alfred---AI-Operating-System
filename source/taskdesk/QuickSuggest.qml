import QtQuick
import QtQuick.Layouts

// v0.6: what the request box offers while you type (POST /api/quick/suggest, aiosd/writer.py suggest()).
// An app name opens at once without the AI model; "draft a proposal in Writer" shows the plan first; "summarize the
// document in Writer" reads the window in front; anything else goes to the AI. Enter runs the highlighted row,
// Ctrl+Enter and Tab run the rows that show those keys, the arrow keys move, Esc hides the list until you type again.
// The box that owns it calls key(event) from Keys.onPressed and enter() from onAccepted.
Rectangle {
    id: qs
    property var field: null            // the TextField this list belongs to
    property bool on: true              // only on the Deck (and its Clean layout)
    property bool below: false          // the Clean layout's box sits near the top, so its list opens below it
    property var rows: []
    property int sel: 0
    property string asked: ""           // the text these rows are for
    property bool shut: false
    property string demo: ""            // snapshot hook: show the rows for this text without typing
    readonly property string txt: demo || (field ? field.text : "")
    readonly property bool showing: on && !shut && rows.length > 0 && txt.trim().length > 0 && asked === txt.trim()
                                    && (demo !== "" || (field && field.activeFocus))
    visible: showing
    width: field ? Math.max(360, Math.min(680, (field.parent ? field.parent.width : 560) + 40)) : 560
    height: col.implicitHeight + 20
    radius: app.th.cardRadius; color: app.th.card; border.width: 1; border.color: app.th.line
    z: 50

    function iconFor(r) {
        if (r.kind === "draft") return "pen"
        if (r.kind === "summary") return "doc"
        if (r.kind === "ask") return "spark"
        var m = { writer: "doc", calc: "sheet", impress: "slides", firefox: "fox", files: "folder", terminal: "term",
                  thunderbird: "mail", editor: "edit", monitor: "pulse", gimp: "pic", vlc: "play", keepassxc: "key",
                  settings: "gear", memory: "memory", skills: "skill", models: "model", history: "history", calendar: "cal" }
        return m[r.app] || "apps"
    }
    function fetch() {
        var q = txt.trim()
        if (!q || !on) { rows = []; asked = ""; return }
        app.api("POST", "/api/quick/suggest", { text: q }, function(o, code) {
            if (txt.trim() !== q) return
            rows = code === 200 && o ? (o.rows || []) : []
            asked = q; sel = 0
        })
    }
    Timer { id: deb; interval: 160; onTriggered: qs.fetch() }
    onTxtChanged: { shut = false; deb.restart() }
    onOnChanged: if (on) deb.restart()
    Component.onCompleted: if (demo) fetch()

    function runRow(i) {
        if (i < 0 || i >= rows.length) return false
        var t = txt.trim()
        app.quickRun(rows[i], t)
        if (field) field.text = ""
        rows = []; asked = ""
        return true
    }
    function byKey(k) { for (var i = 0; i < rows.length; i++) if (rows[i].key === k) return i; return -1 }
    // From the box's Keys.onPressed: true when the list used the key.
    function key(e) {
        if (!showing) return false
        if (e.key === Qt.Key_Down) { sel = (sel + 1) % rows.length; return true }
        if (e.key === Qt.Key_Up) { sel = (sel + rows.length - 1) % rows.length; return true }
        if (e.key === Qt.Key_Escape) { shut = true; return true }
        if (e.key === Qt.Key_Tab) return runRow(byKey("Tab"))
        if ((e.key === Qt.Key_Return || e.key === Qt.Key_Enter) && (e.modifiers & Qt.ControlModifier))
            return runRow(byKey("Ctrl+Enter"))
        return false
    }
    // From the box's onAccepted: true when the list ran a row (the box then does nothing more).
    function enter() {
        if (!showing) return false
        return runRow(sel)
    }

    ColumnLayout {
        id: col
        x: 10; y: 10; width: parent.width - 20; spacing: 4
        Text { textFormat: Text.PlainText;
            Layout.fillWidth: true; Layout.leftMargin: 8; Layout.bottomMargin: 2
            text: app.th.up(qs.rows.length && qs.rows[0].kind === "open" ? "Opens without the AI model"
                            : qs.rows.length && (qs.rows[0].kind === "draft" || qs.rows[0].kind === "summary") ? "Writer"
                            : "Goes to the AI")
            font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.DemiBold
            font.letterSpacing: app.th.caps ? 1.2 : 0.4; color: app.th.muted
        }
        Repeater {
            model: qs.rows
            delegate: Rectangle {
                id: rw
                readonly property var r: modelData
                readonly property bool cur: index === qs.sel
                Layout.fillWidth: true
                implicitHeight: rl.implicitHeight + 18
                radius: app.th.radius
                color: cur ? app.th.soft : rma.containsMouse ? app.th.hover : "transparent"
                border.width: cur ? 1 : 0; border.color: app.th.line
                Rectangle { visible: rw.cur; width: 3; radius: 2; color: app.th.primary; x: 0; y: 8; height: parent.height - 16 }
                RowLayout {
                    id: rl
                    x: 12; y: 9; width: parent.width - 24; spacing: 12
                    Rectangle {
                        Layout.alignment: Qt.AlignTop; Layout.preferredWidth: 34; Layout.preferredHeight: 34
                        radius: app.th.hud ? 2 : app.th.helm ? 4 : 9
                        color: rw.r.kind === "ask" ? app.th.hover : app.th.soft; border.width: 1; border.color: app.th.line
                        LineIcon { anchors.centerIn: parent; width: 18; height: 18; name: qs.iconFor(rw.r)
                                   ink: rw.r.kind === "ask" ? app.th.muted : app.th.primary }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 3
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: rw.r.title; elide: Text.ElideRight
                               font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: rw.r.note; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                               font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                        Flow {
                            Layout.fillWidth: true; Layout.topMargin: 3; spacing: 6
                            visible: rw.cur && (rw.r.steps || []).length > 0
                            Repeater {
                                model: rw.r.steps || []
                                delegate: Rectangle {
                                    height: 22; width: stx.implicitWidth + 16
                                    radius: app.th.hud ? 2 : app.th.helm ? 3 : 11
                                    color: "transparent"; border.width: 1; border.color: app.th.line
                                    Text { textFormat: Text.PlainText; id: stx; anchors.centerIn: parent; text: (index + 1) + "  " + modelData
                                           font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.text }
                                }
                            }
                        }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; visible: rw.cur && !!rw.r.file; text: "Saves as " + (rw.r.file || "") + " in Documents"
                               font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted; elide: Text.ElideRight }
                    }
                    Rectangle {
                        Layout.alignment: Qt.AlignTop; visible: rw.r.key !== ""
                        Layout.preferredHeight: 22; Layout.preferredWidth: kt.implicitWidth + 14
                        radius: app.th.hud ? 2 : 4; color: rw.cur ? app.th.primary : app.th.hover
                        Text { textFormat: Text.PlainText; id: kt; anchors.centerIn: parent; text: rw.r.key; font.family: app.th.font; font.pixelSize: app.fs(11)
                               font.weight: Font.DemiBold; color: rw.cur ? app.th.inkAccent : app.th.text }
                    }
                }
                MouseArea { id: rma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: qs.runRow(index) }
            }
        }
        Text {
            Layout.fillWidth: true; Layout.leftMargin: 8; Layout.topMargin: 2
            text: "Up and down to choose · Esc hides this"
            font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted
        }
    }
}
