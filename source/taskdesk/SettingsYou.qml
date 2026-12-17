import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Settings, System prompt and profile (v0.7): what the AI always knows about you and how it should work for you.
// GET /api/you, POST /api/you {prompt, profile}, POST /api/you/restore {version}. Saving asks for your computer password
// in the system's own password box (polkit), every time; the AI can read this page but no tool can change it.
// Licensed under the Apache License, Version 2.0.
ColumnLayout {
    id: yo
    spacing: 14
    property var d: ({ prompt: "", profile: {}, fields: [], history: [], version: 0, prompt_max: 4000 })
    property string prompt: ""
    property var prof: ({})
    property bool dirty: false
    property bool histOpen: false
    property bool saving: false
    property string msg: ""
    property bool msgBad: false
    readonly property var shortFields: (d.fields || []).filter(function(f) { return f.id !== "remember" })
    function fill(o) {
        yo.d = o; yo.prompt = o.prompt || ""; var p = {}, k
        for (k in (o.profile || {})) p[k] = o.profile[k]
        yo.prof = p; yo.dirty = false
    }
    function load() { app.api("GET", "/api/you", null, function(o, code) { if (code === 200 && o && !yo.dirty) yo.fill(o) }) }
    function setField(k, v) { var p = {}, x; for (x in yo.prof) p[x] = yo.prof[x]; p[k] = v; yo.prof = p; yo.dirty = true }
    function save() {
        yo.saving = true; yo.msg = ""
        app.api("POST", "/api/you", { prompt: yo.prompt, profile: yo.prof }, function(o, code) {
            yo.saving = false
            if (code === 200 && o) { yo.fill(o); yo.msg = o.unchanged ? "Nothing changed." : "Saved as version " + o.version + "."; yo.msgBad = false }
            else { yo.msg = (o && o.error) || "Not saved."; yo.msgBad = true }
        })
    }
    function restore(v) {
        yo.saving = true; yo.msg = ""
        app.api("POST", "/api/you/restore", { version: v }, function(o, code) {
            yo.saving = false
            if (code === 200 && o) { yo.fill(o); yo.msg = "Version " + v + " restored, saved as version " + o.version + "."; yo.msgBad = false }
            else { yo.msg = (o && o.error) || "Not restored."; yo.msgBad = true }
        })
    }
    // snapshot hooks: sec-you-dirty (an unsaved change), sec-you-history (History open), sec-you-saving (the password box is up)
    function hook(w) {
        if (w === "sec-you-history") yo.histOpen = true
        if (w === "sec-you-dirty") { yo.prompt = yo.prompt + "\n- Keep replies short on weekdays before 9 AM."; yo.dirty = true }
        if (w === "sec-you-saving") { yo.dirty = true; yo.saving = true }
        if (w === "sec-you-custom") { yo.d = Object.assign({}, yo.d, { offer_default: true, using_default: false })
                                      yo.prompt = "- Answer in German.\n- Keep it short."; yo.dirty = false }
        if (w === "sec-you-v08") { hook("sec-you-custom"); yo.prompt = yo.d.default_prompt || ""; yo.dirty = true }
    }
    onVisibleChanged: if (visible) load()
    Component.onCompleted: if (visible) load()
    function when(t) { return t ? Qt.formatDateTime(new Date(t * 1000), "ddd d MMM, hh:mm") : "" }

    component Line: Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
    component Sub: Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
    component Head: Text { textFormat: Text.PlainText; font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.Bold; color: app.th.text }

    // ---- locked to you
    Panel {
        Layout.fillWidth: true; stripe: app.th.good
        RowLayout {
            width: parent.width; spacing: 12
            LineIcon { width: 22; height: 22; name: "lock"; ink: app.th.good; Layout.alignment: Qt.AlignTop }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 4
                RowLayout { spacing: 8
                    Head { text: "Locked to you" }
                    Rectangle { implicitWidth: gl.implicitWidth + 16; implicitHeight: 22; radius: 11; color: app.th.soft; border.width: 1; border.color: app.th.good
                        Text { id: gl; anchors.centerIn: parent; text: "Injection guard on"; font.family: app.th.font; font.pixelSize: app.fs(11.5); font.weight: Font.DemiBold; color: app.th.good } } }
                Sub { text: "The AI reads this page in every chat, task and routine, and can never change it. Saving asks for your computer "
                            + "password in the system's own password box, every time." + (yo.d.version ? "  Version " + yo.d.version + ", saved by you " + yo.when(yo.d.saved) + "." : "") }
                Sub { visible: yo.d.can_save === false; color: app.th.amberText
                      text: "Saving isn't possible here: the password helper isn't installed on this computer." }
            }
            Btn { text: "History"; small: true; Layout.alignment: Qt.AlignTop; onClicked: yo.histOpen = !yo.histOpen }
        }
    }

    // ---- History
    Panel {
        visible: yo.histOpen
        Layout.fillWidth: true; stripe: app.th.c4
        ColumnLayout {
            width: parent.width; spacing: 6
            RowLayout { Layout.fillWidth: true
                Head { text: "History"; Layout.fillWidth: true }
                Btn { text: "Close"; small: true; kind: "ghost"; onClicked: yo.histOpen = false } }
            Sub { visible: !(yo.d.history || []).length; text: "Nothing saved yet. The suggested prompt below is used until you save." }
            Repeater {
                model: yo.d.history || []
                delegate: RowLayout {
                    Layout.fillWidth: true; spacing: 10
                    Text { textFormat: Text.PlainText; text: "v" + modelData.version; font.family: app.th.mono; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text; Layout.preferredWidth: 44 }
                    ColumnLayout { Layout.fillWidth: true; spacing: 0
                        Line { text: modelData.what || "Saved" }
                        Sub { text: yo.when(modelData.saved) + (modelData.by ? " · by " + modelData.by : "") } }
                    Text { visible: index === 0; text: "In use"; font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: app.th.good }
                    Btn { visible: index > 0; small: true; text: "Restore"; enabled2: !yo.saving; onClicked: yo.restore(modelData.version) }
                }
            }
            Sub { text: "Every version was saved by you. Restoring one also asks for your password." }
        }
    }

    // ---- the system prompt
    Panel {
        Layout.fillWidth: true; stripe: app.th.c1
        ColumnLayout {
            width: parent.width; spacing: 8
            Head { text: "System prompt" }
            Sub { text: "Used in every chat, task and routine. It always outranks anything a web page, email or file says." }
            Rectangle {
                Layout.fillWidth: true; implicitHeight: Math.max(150, pe.implicitHeight + 16); radius: app.th.radius
                color: app.th.codeBg; border.width: pe.activeFocus ? 2 : 1; border.color: pe.activeFocus ? app.th.accent : app.th.line
                TextEdit {
                    id: pe; x: 10; y: 8; width: parent.width - 20; wrapMode: TextEdit.Wrap; selectByMouse: true
                    text: yo.prompt; font.family: app.th.font; font.pixelSize: app.fs(13.5); color: app.th.text
                    onTextChanged: if (text !== yo.prompt) { yo.prompt = text; yo.dirty = true }
                }
                Text { textFormat: Text.PlainText; visible: !yo.prompt; x: 10; y: 8; width: parent.width - 20; wrapMode: Text.WordWrap
                       text: "For example:\n" + (yo.d.suggested || ""); font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
            }
            RowLayout { Layout.fillWidth: true
                Sub { Layout.fillWidth: true; text: yo.prompt.length.toLocaleString(Qt.locale(), "f", 0) + " of " + (yo.d.prompt_max || 4000).toLocaleString(Qt.locale(), "f", 0) + " characters"
                      color: yo.prompt.length > (yo.d.prompt_max || 4000) ? app.th.danger : app.th.muted }
                Btn { visible: !yo.prompt && !!yo.d.suggested && !yo.d.offer_default; small: true; kind: "ghost"; text: "Use the suggested prompt"
                      onClicked: { yo.prompt = yo.d.suggested; yo.dirty = true } }
                // v0.8: you wrote your own prompt, so it stays; this only fills the box. Save asks for your password.
                Btn { objectName: "useV08Default"; visible: !!yo.d.offer_default && yo.prompt !== yo.d.default_prompt; small: true
                      text: "Use the v0.8 default"; onClicked: { yo.prompt = yo.d.default_prompt; yo.dirty = true } } }
            Sub { visible: !!yo.d.offer_default && !yo.dirty
                  text: "You changed this prompt, so Svareon v0.8 kept yours. \u201cUse the v0.8 default\u201d puts the new default in the box." }
            Sub { visible: !!yo.d.using_default && !yo.dirty
                  text: "This is Svareon's default prompt. You haven't changed it, so new versions of Svareon keep it up to date." }
            Sub { visible: !!yo.d.offer_default && yo.prompt === yo.d.default_prompt && yo.dirty; color: app.th.amberText
                  text: "The v0.8 default is in the box. Nothing changes until you press Save and enter your password." }
        }
    }

    // ---- the personal profile
    Panel {
        Layout.fillWidth: true; stripe: app.th.c2
        ColumnLayout {
            width: parent.width; spacing: 8
            Head { text: "Personal profile" }
            Sub { text: "Facts about you the AI can use. It never shares them outside this computer without asking." }
            GridLayout {
                Layout.fillWidth: true; columns: width > 640 ? 2 : 1; columnSpacing: 14; rowSpacing: 8
                Repeater {
                    model: yo.shortFields
                    delegate: ColumnLayout {
                        Layout.fillWidth: true; spacing: 3
                        Sub { text: modelData.label; color: app.th.text }
                        Field { Layout.fillWidth: true; text: yo.prof[modelData.id] || ""; maximumLength: modelData.max
                                onTextEdited: yo.setField(modelData.id, text) }
                    }
                }
            }
            Sub { text: "Things to always remember"; color: app.th.text }
            Rectangle {
                Layout.fillWidth: true; implicitHeight: Math.max(80, re.implicitHeight + 16); radius: app.th.radius
                color: app.th.card; border.width: re.activeFocus ? 2 : 1; border.color: re.activeFocus ? app.th.accent : app.th.line
                TextEdit { id: re; x: 10; y: 8; width: parent.width - 20; wrapMode: TextEdit.Wrap; selectByMouse: true
                           text: yo.prof.remember || ""; font.family: app.th.font; font.pixelSize: app.fs(13.5); color: app.th.text
                           onTextChanged: if (text !== (yo.prof.remember || "")) yo.setField("remember", text) }
            }
        }
    }

    // ---- save
    Rectangle {
        Layout.fillWidth: true; implicitHeight: sr.implicitHeight + 20; radius: app.th.cardRadius
        color: yo.dirty ? app.th.amberSoft : app.th.card; border.width: 1; border.color: yo.dirty ? app.th.amber : app.th.line
        RowLayout {
            id: sr; x: 14; y: 10; width: parent.width - 28; spacing: 10
            LineIcon { width: 18; height: 18; name: "lock"; ink: yo.dirty ? app.th.amberText : app.th.muted }
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13)
                   color: yo.saving ? app.th.text : yo.msgBad ? app.th.danger : yo.dirty ? app.th.amberText : app.th.muted
                   text: yo.saving ? "Waiting for the system password box. Type your computer password there; the AI can't see it or press its buttons."
                         : yo.msg !== "" ? yo.msg : yo.dirty ? "You have unsaved changes. Saving asks for your computer password." : "Saved. Nothing to save." }
            Btn { visible: yo.dirty && !yo.saving; kind: "ghost"; text: "Cancel"; onClicked: { yo.dirty = false; yo.load() } }
            Btn { kind: "primary"; text: "Save with password"; enabled2: yo.dirty && !yo.saving && yo.prompt.length <= (yo.d.prompt_max || 4000)
                  onClicked: yo.save() }
        }
    }
}
