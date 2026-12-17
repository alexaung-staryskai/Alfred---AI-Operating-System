import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import "esc.js" as Esc

// Skills: a searchable list (built in and yours) with open, edit and delete for your own,
// and the "New skill…" wizard. Used on the Skills page and in Settings > AI and models.
Panel {
    id: sk
    stripe: app.th.c5
    property var items: []
    property string q: ""
    property string src: "all"          // all | OS | yours
    property bool loaded: false
    readonly property var shown: items.filter(function(s) { return src === "all" || s.source === src })
    function load() {
        app.api("GET", "/api/skills?q=" + encodeURIComponent(q.trim()), null, function(o, code) {
            if (code === 200 && o) { sk.items = o.skills || []; sk.loaded = true }
        })
    }
    function openWizard(n) { wizard.start(); if (n !== undefined && !isNaN(n)) wizard.demo(n) }
    onVisibleChanged: if (visible) load()
    Component.onCompleted: load()
    Timer { id: typing; interval: 250; onTriggered: sk.load() }

    component Pill: Rectangle {
        id: pl
        property string text: ""
        property bool on: false
        signal clicked()
        implicitHeight: 26; implicitWidth: plt.implicitWidth + 20
        radius: app.th.hud ? 2 : app.th.helm ? 4 : 13
        color: on ? app.th.soft : (pma.containsMouse ? app.th.hover : "transparent")
        border.width: 1; border.color: on ? app.th.accent : app.th.line
        Text { textFormat: Text.PlainText; id: plt; anchors.centerIn: parent; text: app.th.up(pl.text); font.family: app.th.font; font.pixelSize: app.fs(12)
               font.letterSpacing: app.th.caps ? 0.8 : 0; font.weight: pl.on ? Font.DemiBold : Font.Normal; color: app.th.text }
        MouseArea { id: pma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: pl.clicked() }
    }
    component Note: Text {
        textFormat: Text.PlainText      // v0.8.2: names and outside text show as written
        Layout.fillWidth: true; wrapMode: Text.WordWrap
        font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
    }

    ColumnLayout {
        width: parent.width; spacing: 8
        RowLayout {
            Layout.fillWidth: true; spacing: 8
            SectionHead { Layout.fillWidth: true; text: "Skills (" + (sk.q.trim() || sk.src !== "all" ? sk.shown.length + " of " : "") + (sk.loaded ? sk.allCount : "…") + ")"; block: app.th.c5 }
            Btn { small: true; kind: "ghost"; text: "Reload"
                  onClicked: app.api("POST", "/api/skills/reload", {}, function() { sk.load(); app.say("Skills read again from their folders") }) }
            Btn { small: true; kind: "primary"; text: "New skill…"; onClicked: wizard.start() }
        }
        Note { text: "The AI sees only each skill's name and one line, then opens the one that fits your request. A skill only guides the AI: every tool it uses still asks you first." }
        // search box
        Rectangle {
            Layout.fillWidth: true; implicitHeight: 38; radius: app.th.radius
            color: app.th.card; border.width: 2; border.color: qf.activeFocus ? app.th.accent : app.th.line
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 6; spacing: 8
                Canvas {
                    width: 16; height: 16
                    property color ink: app.th.muted
                    onInkChanged: requestPaint()
                    onPaint: { var c = getContext("2d"); c.clearRect(0, 0, 16, 16); c.strokeStyle = ink; c.lineWidth = 2; c.lineCap = "round"
                               c.beginPath(); c.arc(7, 7, 5, 0, Math.PI * 2); c.stroke(); c.beginPath(); c.moveTo(11, 11); c.lineTo(15, 15); c.stroke() }
                }
                TextField {
                    id: qf
                    Layout.fillWidth: true
                    placeholderText: "Search skills by name, what they do or trigger words"
                    placeholderTextColor: app.th.muted; color: app.th.text
                    font.family: app.th.font; font.pixelSize: app.fs(14)
                    background: Item {}
                    selectByMouse: true
                    onTextEdited: { sk.q = text; typing.restart() }
                }
                Btn { visible: qf.text !== ""; small: true; kind: "ghost"; text: "Clear"; onClicked: { qf.text = ""; sk.q = ""; sk.load() } }
            }
        }
        Flow {
            Layout.fillWidth: true; spacing: 6
            Pill { text: "All"; on: sk.src === "all" && !sk.q.trim(); onClicked: { sk.src = "all"; qf.text = ""; sk.q = ""; sk.load() } }
            Pill { text: "Built in"; on: sk.src === "OS"; onClicked: sk.src = (sk.src === "OS" ? "all" : "OS") }
            Pill { text: "Yours"; on: sk.src === "yours"; onClicked: sk.src = (sk.src === "yours" ? "all" : "yours") }
            Repeater {
                model: ["report", "disk", "code", "email"]
                Pill { text: modelData; on: sk.q.trim().toLowerCase() === modelData; onClicked: { qf.text = modelData; sk.q = modelData; sk.load() } }
            }
        }
        Note {
            text: !sk.loaded ? "Reading the skills…"
                : sk.shown.length === 0 ? (sk.q.trim() ? "No skill matches “" + sk.q.trim() + "”. Try other words, or make a new skill." : sk.src === "yours" ? "You have no skills of your own yet. Press New skill to make one." : "No skills found.")
                : sk.q.trim() ? sk.shown.length + (sk.shown.length === 1 ? " skill matches" : " skills match") + " “" + sk.q.trim() + "”, best match first"
                : sk.shown.length + (sk.shown.length === 1 ? " skill" : " skills") + (sk.src === "OS" ? " built in" : sk.src === "yours" ? " of yours" : "")
        }
        Repeater {
            model: sk.shown
            delegate: ColumnLayout {
                id: row
                readonly property var s: modelData
                readonly property bool mine: s.source === "yours"
                property bool open: false
                property bool editing: false
                property bool askDelete: false
                property string text: ""
                property string msg: ""
                Layout.fillWidth: true; spacing: 3
                Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: app.th.line }
                RowLayout {
                    Layout.fillWidth: true; Layout.topMargin: 4; spacing: 6
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 1
                        Text {
                            Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.StyledText
                            text: Esc.esc(row.s.name) + "  <font color='" + app.th.muted + "'>· " + Esc.esc(sk.madeBy(row.s)) + "</font>"
                            font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text
                        }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: row.s.description || ""
                               font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; visible: (row.s.keywords || []).length > 0
                               text: "Used for: " + (row.s.keywords || []).slice(0, 8).join(", ")
                               font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight
                               text: "May use: " + (row.s.permissions && row.s.permissions !== "none" ? row.s.permissions : "no tools")
                               font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; visible: !!row.s.flags || !!row.s.blocked || row.s.signature === "changed"
                               text: (row.s.blocked ? "Switched off: " : "") + (row.s.flags || (row.s.signature === "changed" ? "Changed since it was installed, so it is no longer signed." : ""))
                               font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.amberText }
                    }
                    Btn { small: true; kind: "ghost"; visible: !row.editing; text: row.open ? "Close" : "Open"
                          onClicked: {
                              if (row.open) { row.open = false; return }
                              app.api("GET", "/api/skills/" + row.s.id, null, function(o, code) { if (code === 200 && o) { row.text = o.text; row.open = true } })
                          } }
                    Btn { small: true; kind: "ghost"; visible: row.mine && !row.editing; text: "Edit"
                          onClicked: app.api("GET", "/api/skills/" + row.s.id, null, function(o, code) {
                              if (code === 200 && o) { row.text = o.text; edText.text = o.text; row.msg = ""; row.open = false; row.editing = true } }) }
                    Btn { small: true; kind: "ghost"; visible: row.mine && !row.editing; text: "Delete"; onClicked: row.askDelete = true }
                }
                // delete: ask first
                Rectangle {
                    visible: row.askDelete
                    Layout.fillWidth: true; implicitHeight: dr.implicitHeight + 16; radius: app.th.radius
                    color: app.th.amberSoft; border.width: 1; border.color: app.th.amber
                    RowLayout {
                        id: dr; x: 10; y: 8; width: parent.width - 20; spacing: 8
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: "Delete the skill “" + row.s.name + "”? Its file is removed from your skills folder."
                               font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.amberText }
                        Btn { small: true; kind: "danger"; text: "Delete"
                              onClicked: app.api("DELETE", "/api/skills/" + row.s.id, null, function(o, code) {
                                  row.askDelete = false
                                  if (code === 200) app.say("Deleted the skill " + row.s.name)
                                  sk.load() }) }
                        Btn { small: true; text: "Keep it"; onClicked: row.askDelete = false }
                    }
                }
                // open: the skill's file, read only
                Rectangle {
                    visible: row.open
                    Layout.fillWidth: true; Layout.preferredHeight: Math.min(260, viewText.implicitHeight + 16); radius: app.th.radius
                    color: app.th.codeBg; border.width: 1; border.color: app.th.line
                    ScrollView {
                        anchors.fill: parent; anchors.margins: 8; clip: true
                        contentWidth: availableWidth
                        Text { textFormat: Text.PlainText; id: viewText; width: parent.width; wrapMode: Text.Wrap; text: row.text
                               font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.text }
                    }
                }
                // edit: your own skills only
                Rectangle {
                    visible: row.editing
                    Layout.fillWidth: true; Layout.preferredHeight: 240; radius: app.th.radius
                    color: app.th.card; border.width: 1; border.color: app.th.line
                    ScrollView { anchors.fill: parent; anchors.margins: 4
                        TextArea { id: edText; wrapMode: TextArea.Wrap; font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.text
                                   selectByMouse: true; background: null } }
                }
                RowLayout {
                    visible: row.editing; spacing: 6
                    Btn { small: true; kind: "primary"; text: "Save"
                          onClicked: app.api("POST", "/api/skills/" + row.s.id, { text: edText.text }, function(o, code) {
                              if (code !== 200) { row.msg = (o && o.error) || "Couldn't save it"; return }
                              row.editing = false
                              app.say((o.warnings || []).length ? "Saved. " + o.warnings.join(" ") : "Saved")
                              sk.load() }) }
                    Btn { small: true; kind: "ghost"; text: "Cancel"; onClicked: row.editing = false }
                    Text { textFormat: Text.PlainText; text: row.msg; color: app.th.amberText; font.family: app.th.font; font.pixelSize: app.fs(12) }
                }
                Item { implicitHeight: 2 }
            }
        }
    }
    property int allCount: 0
    onItemsChanged: if (!q.trim()) allCount = items.length
    function madeBy(s) {
        if (s.source === "yours") return "yours"
        if (s.signature === "signed") return "built in, signed" + (s.signer ? " by " + s.signer : "")
        if (s.signature === "changed") return "built in, changed"
        return "built in"
    }

    SkillWizard { id: wizard; onSaved: sk.load() }
}
