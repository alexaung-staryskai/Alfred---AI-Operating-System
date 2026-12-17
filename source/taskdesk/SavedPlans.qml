import QtQuick
import QtQuick.Layouts

// Settings › Storage › Memory › Saved plans (v0.8). Plans of tasks that went well, kept as hints for the next
// ask of the same kind: steps, when saved, how often used, Delete and Delete all. Plan before acting turns
// planning on or off. Only you can change any of this; the AI has no tool for saved plans.
// GET /api/think/plans, POST /api/think/plans/delete {id} | {all: true}, POST /api/settings {plan_first}.
// Licensed under the Apache License, Version 2.0.
Panel {
    id: sv
    property var d: ({})              // the Settings page's settings
    signal save(string key, var value)
    property var plans: []
    property bool askAll: false
    stripe: app.th.c2
    function load() { app.api("GET", "/api/think/plans", null, function(o, code) { if (code === 200 && o) sv.plans = o.plans || [] }) }
    function del(body) {
        app.api("POST", "/api/think/plans/delete", body, function(o, code) {
            if (code === 200 && o) { sv.plans = o.plans || []; sv.askAll = false } else app.say((o && o.error) || "Couldn't delete that")
        })
    }
    onVisibleChanged: if (visible) load()
    Component.onCompleted: if (visible) load()

    ColumnLayout {
        width: parent.width; spacing: 8
        SectionHead { text: "Saved plans"; block: app.th.c2 }
        RowLayout {
            Layout.fillWidth: true; spacing: 12
            ColumnLayout { Layout.fillWidth: true; spacing: 2
                Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: "Plan before acting"
                       font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text }
                Text { Layout.fillWidth: true; wrapMode: Text.WordWrap
                       text: "For asks with several steps, the AI first writes a short plan (at most five steps) and ticks it off as it goes. Simple asks skip it."
                       font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted } }
            Switch2 { Layout.alignment: Qt.AlignTop; on: sv.d.plan_first !== false; onToggled: sv.save("plan_first", !(sv.d.plan_first !== false)) }
        }
        Text { Layout.fillWidth: true; wrapMode: Text.WordWrap
               text: "Kept only from tasks you started (or your routines) that finished with nothing refused or blocked. A saved plan is a starting point: it allows nothing, and every step still asks you as usual."
               font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
        Text { visible: sv.plans.length === 0; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: "No saved plans yet."
               font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
        Repeater {
            model: sv.plans
            delegate: ColumnLayout {
                Layout.fillWidth: true; spacing: 3
                Rectangle { Layout.fillWidth: true; height: 1; color: app.th.line; visible: index > 0 }
                RowLayout {
                    Layout.fillWidth: true; spacing: 8
                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: modelData.title; elide: Text.ElideRight
                           font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
                    Btn { small: true; kind: "ghost"; text: "Delete"; onClicked: sv.del({ id: modelData.id }) }
                }
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap
                       text: modelData.steps.map(function(s, i) { return (i + 1) + ". " + s.label + ": " + s.text }).join("\n")
                       font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text }
                Text { textFormat: Text.PlainText; Layout.fillWidth: true
                       text: "Saved " + Qt.formatDate(new Date(modelData.created * 1000), "d MMM yyyy") + " · used "
                             + (modelData.used === 1 ? "once" : modelData.used + " times")
                       font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            }
        }
        RowLayout {
            Layout.fillWidth: true; spacing: 8; visible: sv.plans.length > 0
            Btn { small: true; kind: sv.askAll ? "danger" : "normal"; text: sv.askAll ? "Delete all " + sv.plans.length + " plans" : "Delete all…"
                  onClicked: if (sv.askAll) sv.del({ all: true }); else sv.askAll = true }
            Btn { small: true; kind: "ghost"; visible: sv.askAll; text: "Keep them"; onClicked: sv.askAll = false }
            Item { Layout.fillWidth: true }
        }
    }
}
