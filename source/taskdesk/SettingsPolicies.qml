import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Settings, Policies (v0.7): your own rules for prompts and data. Every task checks them before the AI reads the prompt.
// GET /api/policies, POST /api/policies/save {policy}, POST /api/policies/<id> {action: on|off|delete},
// POST /api/policies/try {policy, text}. Saving, turning one on or off and deleting all ask for your computer password.
// Licensed under the Apache License, Version 2.0.
ColumnLayout {
    id: pg
    spacing: 14
    property var d: ({ policies: [], whens: [], thens: [], scopes: [], on: 0 })
    property var ed: null              // the policy in the editor (a copy), or null
    property bool isNew: false
    property string busy: ""           // id of the policy whose password box is up
    property string msg: ""
    property bool msgBad: false
    property string tryText: ""
    property var tryRes: null
    function load() { app.api("GET", "/api/policies", null, function(o, code) { if (code === 200 && o) pg.d = o }) }
    onVisibleChanged: if (visible) load()
    Component.onCompleted: if (visible) load()
    function copy(x) { var o = {}, k; for (k in x) o[k] = x[k]; o.scope = (x.scope || ["all"]).slice(); return o }
    function open(x) { pg.ed = pg.copy(x); pg.isNew = false; pg.tryRes = null; pg.msg = "" }
    function newOne() { pg.ed = { name: "", when: "prompt", what: "", then: "block", scope: ["all"], on: true }; pg.isNew = true; pg.tryRes = null; pg.msg = "" }
    function setEd(k, v) { var o = pg.copy(pg.ed); o[k] = v; pg.ed = o; pg.tryRes = null }
    function toggleScope(s) {
        var sc = (pg.ed.scope || ["all"]).slice()
        if (s === "all") sc = ["all"]
        else {
            sc = sc.filter(function(x) { return x !== "all" })
            var i = sc.indexOf(s); if (i >= 0) sc.splice(i, 1); else sc.push(s)
            if (!sc.length) sc = ["all"]
        }
        pg.setEd("scope", sc)
    }
    function answer(o, code, ok) {
        pg.busy = ""
        if (code === 200 && o && o.policies) { pg.d = o; pg.msg = ok; pg.msgBad = false; return true }
        pg.msg = (o && o.error) || "Not saved."; pg.msgBad = true; return false
    }
    function save() {
        pg.busy = pg.ed.id || "new"; pg.msg = ""
        app.api("POST", "/api/policies/save", { policy: pg.ed }, function(o, code) { if (pg.answer(o, code, "Saved.")) pg.ed = null })
    }
    function act(x, a) {
        pg.busy = x.id; pg.msg = ""
        app.api("POST", "/api/policies/" + x.id, { action: a }, function(o, code) {
            if (pg.answer(o, code, a === "delete" ? "Deleted." : a === "on" ? "Turned on." : "Turned off.") && a === "delete") pg.ed = null
        })
    }
    function tryIt() {
        if (!pg.tryText) return
        app.api("POST", "/api/policies/try", { policy: pg.ed, text: pg.tryText }, function(o, code) {
            pg.tryRes = code === 200 ? o : { match: false, head: "Can't try it yet.", text: (o && o.error) || "" }
        })
    }
    // snapshot hooks: sec-pol-edit (the first policy in the editor, with a tried prompt), sec-pol-new, sec-pol-saving
    function hook(w) {
        if (w === "sec-pol-new") pg.newOne()
        if (w === "sec-pol-saving") { pg.busy = "x"; pg.msg = "" }
        if (w === "sec-pol-edit" || w === "sec-pol-try") {
            var t = Qt.createQmlObject("import QtQuick; Timer { interval: 600 }", pg)
            t.triggered.connect(function() {
                var ps = pg.d.policies || []
                var x = ps.filter(function(p) { return p.id === "starter-ids" })[0] || ps[0]
                if (x) { pg.open(x); pg.tryText = "Book the clinic for Tan Mei Ling, NRIC S8812345D, card 4111 1111 1111 1111"; pg.tryIt() }
            })
            t.start()
        }
    }

    component Sub: Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
    component Lab: Text { textFormat: Text.PlainText; font.family: app.th.font; font.pixelSize: app.fs(12.5); font.weight: Font.DemiBold; color: app.th.text; text: app.th.up(t); property string t: "" }
    component Pill: Rectangle {
        property string t: ""; property color ink: app.th.muted
        implicitWidth: pl.implicitWidth + 16; implicitHeight: 22; radius: 11; color: app.th.soft; border.width: 1; border.color: ink
        Text { textFormat: Text.PlainText; id: pl; anchors.centerIn: parent; text: parent.t; font.family: app.th.font; font.pixelSize: app.fs(11.5); font.weight: Font.DemiBold; color: parent.ink }
    }
    function tone(then) { return then === "block" ? app.th.danger : then === "ask" ? app.th.amberText : then === "local" ? app.th.good : app.th.accent }

    // ---- top line
    Rectangle {
        Layout.fillWidth: true; implicitHeight: tr.implicitHeight + 20; radius: app.th.cardRadius
        color: pg.busy ? app.th.amberSoft : app.th.card; border.width: 1; border.color: pg.busy ? app.th.amber : app.th.line
        RowLayout {
            id: tr; x: 14; y: 10; width: parent.width - 28; spacing: 10
            LineIcon { width: 18; height: 18; name: "lock"; ink: pg.busy ? app.th.amberText : app.th.good }
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13)
                   color: pg.busy ? app.th.text : pg.msgBad ? app.th.danger : app.th.text
                   text: pg.busy ? "Waiting for the system password box. Type your computer password there; the AI can't see it or press its buttons."
                         : pg.msg !== "" ? pg.msg
                         : "Locked to you. Saving, turning a policy on or off and deleting ask for your password.  " + (pg.d.on || 0) + " on." }
            Btn { kind: "primary"; text: "New policy"; enabled2: !pg.busy; onClicked: pg.newOne() }
        }
    }

    RowLayout {
        Layout.fillWidth: true; spacing: 14
        // ---- the list
        ColumnLayout {
            Layout.fillWidth: true; Layout.preferredWidth: 10; Layout.alignment: Qt.AlignTop; spacing: 10
            Repeater {
                model: pg.d.policies || []
                delegate: Panel {
                    Layout.fillWidth: true; pad: 14; stripe: pg.tone(modelData.then)
                    border.color: pg.ed && pg.ed.id === modelData.id ? app.th.accent : (app.th.helm ? app.th.line : app.th.cardLine)
                    border.width: pg.ed && pg.ed.id === modelData.id ? 2 : 1
                    RowLayout {
                        width: parent.width; spacing: 12
                        Switch2 { on: !!modelData.on; enabled2: !pg.busy; Layout.alignment: Qt.AlignTop
                                  onToggled: pg.act(modelData, modelData.on ? "off" : "on") }
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: 3
                            RowLayout { spacing: 8; Layout.fillWidth: true
                                Text { textFormat: Text.PlainText; text: modelData.name; font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold
                                       color: modelData.on ? app.th.text : app.th.muted; elide: Text.ElideRight; Layout.maximumWidth: 330 }
                                Pill { t: modelData.then_short; ink: modelData.on ? pg.tone(modelData.then) : app.th.muted } }
                            Sub { text: modelData.summary + (modelData.scope_words && modelData.scope_words !== "Everything" ? " · " + modelData.scope_words : "") }
                            Sub { text: modelData.hits + (modelData.starter ? " · Starter policy" : "") }
                        }
                        Btn { small: true; kind: "ghost"; text: "Edit"; enabled2: !pg.busy; onClicked: pg.open(modelData) }
                    }
                }
            }
            Sub { visible: !(pg.d.policies || []).length; text: "No policies yet." }
            Sub { text: pg.d.note || "" }
        }

        // ---- the editor
        Panel {
            visible: pg.ed !== null
            Layout.fillWidth: true; Layout.preferredWidth: 10; Layout.alignment: Qt.AlignTop; stripe: app.th.c4
            ColumnLayout {
                width: parent.width; spacing: 10
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: pg.isNew ? "New policy" : "Edit policy"; font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.Bold; color: app.th.text }
                Sub { visible: !!pg.ed && !pg.isNew && !!pg.ed.starter; text: "A starter policy. You can change it, turn it off or delete it." }
                Lab { t: "Name" }
                Field { Layout.fillWidth: true; text: pg.ed ? pg.ed.name : ""; maximumLength: 80; placeholder: "For example: Falcon stays secret"
                        onTextEdited: pg.setEd("name", text) }
                Lab { t: "When" }
                Flow { Layout.fillWidth: true; spacing: 6
                    Repeater { model: pg.d.whens || []
                        delegate: Rectangle {
                            readonly property bool on: !!pg.ed && pg.ed.when === modelData.id
                            width: wl.implicitWidth + 20; height: 30; radius: app.th.radius
                            color: on ? app.th.primary : app.th.button; border.width: 1; border.color: on ? app.th.primary : app.th.line
                            Text { textFormat: Text.PlainText; id: wl; anchors.centerIn: parent; text: modelData.label; font.family: app.th.font; font.pixelSize: app.fs(12.5)
                                   color: parent.on ? app.th.inkAccent : app.th.text }
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: pg.setEd("when", modelData.id) } } } }
                Field { Layout.fillWidth: true; text: pg.ed ? pg.ed.what : ""; maximumLength: 300
                        placeholder: !pg.ed ? "" : pg.ed.when === "files" ? "A folder, like Documents/Finance" : pg.ed.when === "send" ? "web search, cloud connections, the phone app, or a host like example.com"
                                     : pg.ed.when === "data" ? "A kind of data, like card numbers, ID numbers, email addresses" : "Words or names, separated by commas"
                        onTextEdited: pg.setEd("what", text) }
                Lab { t: "Then" }
                GridLayout { Layout.fillWidth: true; columns: 2; columnSpacing: 6; rowSpacing: 6
                    Repeater { model: pg.d.thens || []
                        delegate: Rectangle {
                            readonly property bool on: !!pg.ed && pg.ed.then === modelData.id
                            Layout.fillWidth: true; implicitHeight: tc.implicitHeight + 14; radius: app.th.radius
                            color: on ? app.th.soft : app.th.card; border.width: on ? 2 : 1; border.color: on ? pg.tone(modelData.id) : app.th.line
                            ColumnLayout { id: tc; x: 10; y: 7; width: parent.width - 20; spacing: 1
                                Text { textFormat: Text.PlainText; text: modelData.label; font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
                                Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: modelData.about; font.family: app.th.font; font.pixelSize: app.fs(11.5); color: app.th.muted } }
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: pg.setEd("then", modelData.id) } } } }
                Lab { t: "Applies to" }
                Flow { Layout.fillWidth: true; spacing: 6
                    Repeater { model: pg.d.scopes || []
                        delegate: Rectangle {
                            readonly property bool on: !!pg.ed && (pg.ed.scope || ["all"]).indexOf(modelData.id) >= 0
                            width: sl2.implicitWidth + 20; height: 28; radius: 14
                            color: on ? app.th.primary : app.th.button; border.width: 1; border.color: on ? app.th.primary : app.th.line
                            Text { textFormat: Text.PlainText; id: sl2; anchors.centerIn: parent; text: modelData.label; font.family: app.th.font; font.pixelSize: app.fs(12)
                                   color: parent.on ? app.th.inkAccent : app.th.text }
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: pg.toggleScope(modelData.id) } } } }
                Lab { t: "Try a prompt" }
                RowLayout { Layout.fillWidth: true; spacing: 6
                    Field { Layout.fillWidth: true; text: pg.tryText; placeholder: "Type a prompt to see what this policy would do"
                            onAccepted: pg.tryIt()
                            onTextEdited: { pg.tryText = text; pg.tryRes = null } }
                    Btn { text: "Try"; small: true; enabled2: pg.tryText !== ""; onClicked: pg.tryIt() } }
                Rectangle {
                    visible: pg.tryRes !== null
                    Layout.fillWidth: true; implicitHeight: trc.implicitHeight + 16; radius: app.th.radius
                    color: app.th.codeBg; border.width: 1; border.color: pg.tryRes && pg.tryRes.match ? pg.tone(pg.ed ? pg.ed.then : "") : app.th.line
                    ColumnLayout { id: trc; x: 10; y: 8; width: parent.width - 20; spacing: 3
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: pg.tryRes ? pg.tryRes.head : ""; font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold
                               color: pg.tryRes && pg.tryRes.match ? pg.tone(pg.ed ? pg.ed.then : "") : app.th.text }
                        Sub { text: pg.tryRes ? pg.tryRes.text : ""; color: app.th.text }
                        Sub { visible: !!(pg.tryRes && pg.tryRes.masked); text: pg.tryRes && pg.tryRes.masked ? "The AI would read: " + pg.tryRes.masked : "" }
                        Sub { visible: !!(pg.tryRes && pg.tryRes.found && pg.tryRes.found.length); text: pg.tryRes && pg.tryRes.found ? "Found: " + pg.tryRes.found.join(", ") : "" } } }
                Sub { visible: pg.msgBad && pg.msg !== ""; text: pg.msg; color: app.th.danger }
                RowLayout { Layout.fillWidth: true; spacing: 8
                    Btn { visible: !pg.isNew; kind: "danger"; small: true; text: "Delete"; enabled2: !pg.busy; onClicked: pg.act(pg.ed, "delete") }
                    Item { Layout.fillWidth: true }
                    Btn { kind: "ghost"; text: "Cancel"; enabled2: !pg.busy; onClicked: { pg.ed = null; pg.msg = "" } }
                    Btn { kind: "primary"; text: "Save with password"; enabled2: !pg.busy && !!pg.ed && pg.ed.name !== "" && pg.ed.what !== ""; onClicked: pg.save() } }
            }
        }
    }
}
