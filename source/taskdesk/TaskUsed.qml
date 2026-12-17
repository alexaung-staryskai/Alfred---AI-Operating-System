import QtQuick
import QtQuick.Layouts

// v0.8: the task window's Skills, Apps and Tools tabs (Alex: "show skills, apps, and tools tab on every card").
// Read only: they show what the task used, from the service's own record (aiosd/taskuse.py). Nothing here can change a
// setting, take back a grant or run anything; each tab has one link to its page, which you change yourself.
//
// Licensed under the Apache License, Version 2.0.
ColumnLayout {
    id: tu
    property var t: ({})
    property string tab: ""
    readonly property var u: t.use || ({ skills: [], apps: [], tools: [], counts: { skills: 0, apps: 0, tools: 0 } })
    readonly property var c: u.counts || ({})
    // the three tabs, for TaskDetails' tab row: [id, words]
    readonly property var tabs: [["skills", "Skills · " + (c.skills || 0)], ["apps", "Apps · " + (c.apps || 0)], ["tools", "Tools · " + (c.tools || 0)]]
    visible: tab === "skills" || tab === "apps" || tab === "tools"
    spacing: 10

    function hm(ts) { return ts ? Qt.formatTime(new Date(ts * 1000), "hh:mm") : "" }
    function goPage(pg) {
        if (typeof app.goPage === "function") app.goPage(pg); else app.page = pg
        if (typeof app.showDesk === "function") app.showDesk()
    }
    component Cell: Text { textFormat: Text.PlainText;
        Layout.fillWidth: true; wrapMode: Text.WordWrap
        font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text
    }
    component Head: Text { textFormat: Text.PlainText;
        font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.DemiBold; font.letterSpacing: 0.6; color: app.th.muted
    }

    Text { textFormat: Text.PlainText;
        Layout.fillWidth: true; wrapMode: Text.WordWrap
        text: tu.tab === "skills" ? "The skill this task followed, and why it was picked. Read only."
            : tu.tab === "apps" ? "Apps this task opened, when, and whether you said OK. Read only."
            : "Tools this task called, in order, how many times and what came back. Read only."
        font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
    }

    // ---------------------------------------------------------------- Skills
    Text {
        visible: tu.tab === "skills" && (tu.u.skills || []).length === 0
        Layout.fillWidth: true; wrapMode: Text.WordWrap; text: "This task used no skill."
        font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text
    }
    Repeater {
        model: tu.tab === "skills" ? (tu.u.skills || []) : []
        delegate: Rectangle {
            Layout.fillWidth: true; implicitHeight: sc.implicitHeight + 20
            radius: app.th.radius; color: app.th.soft
            ColumnLayout {
                id: sc; x: 12; y: 10; width: parent.width - 24; spacing: 3
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap
                       text: (modelData.name || "") + "  ·  " + (modelData.source === "yours" ? "your own skill" : "built in")
                       font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap
                       text: (tu.t.understood ? "Understood as: " + tu.t.understood + ". " : "")
                             + ((modelData.words || []).length ? "Picked because your ask has the words " + modelData.words.map(function(w) { return "“" + w + "”" }).join(", ") + "."
                                                               : "Picked by the model from the skills that fit your ask.")
                             + " Used from " + tu.hm(modelData.t) + "."
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
            }
        }
    }

    // ---------------------------------------------------------------- Apps
    Text {
        visible: tu.tab === "apps" && (tu.u.apps || []).length === 0
        Layout.fillWidth: true; wrapMode: Text.WordWrap; text: "This task opened no app."
        font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text
    }
    ColumnLayout {
        visible: tu.tab === "apps" && (tu.u.apps || []).length > 0
        Layout.fillWidth: true; spacing: 6
        RowLayout {
            Layout.fillWidth: true; spacing: 14
            Head { Layout.preferredWidth: 44; text: "TIME" } Head { Layout.fillWidth: true; text: "APP" } Head { Layout.preferredWidth: 170; text: "YOUR OK" }
        }
        Repeater {
            model: tu.tab === "apps" ? (tu.u.apps || []) : []
            delegate: ColumnLayout {
                Layout.fillWidth: true; spacing: 6
                Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: app.th.line }
                RowLayout {
                    Layout.fillWidth: true; spacing: 14
                    Text { textFormat: Text.PlainText; Layout.preferredWidth: 44; text: tu.hm(modelData.t); font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.muted }
                    Cell { text: (modelData.app || "") + (modelData.site ? " · " + modelData.site : "") }
                    Text { textFormat: Text.PlainText; Layout.preferredWidth: 170; wrapMode: Text.WordWrap; text: modelData.ok || ""
                           font.family: app.th.font; font.pixelSize: app.fs(13)
                           color: modelData.ok === "you said no" || modelData.ok === "blocked" ? app.th.amberText : app.th.text }
                }
            }
        }
    }

    // ---------------------------------------------------------------- Tools
    Text {
        visible: tu.tab === "tools" && (tu.u.tools || []).length === 0
        Layout.fillWidth: true; wrapMode: Text.WordWrap; text: "This task called no tool."
        font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text
    }
    ColumnLayout {
        visible: tu.tab === "tools" && (tu.u.tools || []).length > 0
        Layout.fillWidth: true; spacing: 6
        RowLayout {
            Layout.fillWidth: true; spacing: 14
            Head { Layout.preferredWidth: 170; text: "TOOL" } Head { Layout.preferredWidth: 50; text: "TIMES" } Head { Layout.fillWidth: true; text: "RESULT" }
        }
        Repeater {
            model: tu.tab === "tools" ? (tu.u.tools || []) : []
            delegate: ColumnLayout {
                Layout.fillWidth: true; spacing: 6
                Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: app.th.line }
                RowLayout {
                    Layout.fillWidth: true; spacing: 14
                    Text { textFormat: Text.PlainText; Layout.preferredWidth: 170; elide: Text.ElideRight; text: modelData.name || ""
                           font.family: app.th.mono; font.pixelSize: app.fs(13); color: app.th.text }
                    Text { textFormat: Text.PlainText; Layout.preferredWidth: 50; text: String(modelData.times || 0)
                           font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                    Cell { text: (modelData.words || "") + (modelData.detail ? ": " + modelData.detail : "")
                           color: modelData.results && (modelData.results.failed || modelData.results.blocked || modelData.results.policy || modelData.results.no) ? app.th.amberText : app.th.text }
                }
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true; Layout.topMargin: 4; spacing: 8
        Btn { text: tu.tab === "skills" ? "Open Skills" : tu.tab === "apps" ? "Open Apps inventory" : "Open Tools and connections"
              onClicked: tu.goPage(tu.tab === "skills" ? "skills" : tu.tab === "apps" ? "apps" : "tools") }
        Item { Layout.fillWidth: true }
    }
}
