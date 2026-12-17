import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import "askwords.js" as AskWords

// Access: everything that can use your files or run commands now, and the log.
Item {
    id: acp
    property var d: ({ grants: [], activity: [], protected: [] })
    function load() { app.api("GET", "/api/access", null, function(o) { if (o) acp.d = o }) }
    onVisibleChanged: if (visible) load()
    Timer { interval: 1500; running: acp.visible; repeat: true; onTriggered: acp.load() }
    readonly property var nowGrants: (d.grants || []).filter(function(g) { return !g.standing })
    // A repeating task's "for this task" OKs last between its runs: one group per task.
    readonly property var standing: {
        var out = [], at = {}
        ;(d.grants || []).forEach(function(g) {
            if (!g.standing) return
            if (at[g.task_id] === undefined) { at[g.task_id] = out.length; out.push({ id: g.task_id, title: g.task_title || "a repeating task", grants: [] }) }
            out[at[g.task_id]].grants.push(g)
        })
        return out
    }
    function scopeText(g) {
        var sc = String(g.scope || "").replace(app.home, "~")
        if (g.kind === "calendar.read") return "Look at your calendar"
        if (g.kind === "web.search" || g.kind === "weather.read") return AskWords.grantWords(g.kind)
        if (g.kind === "cloud.send") return "Send to the cloud model (" + sc + ")"
        // One file, not a folder: "Read ~/Documents/invoices.csv", not "Read files in ...".
        var oneFile = /\.[A-Za-z0-9]{1,6}$/.test(sc.split("/").pop() || "")
        if (oneFile && g.kind === "file.read") return "Read " + sc
        if (oneFile && g.kind === "file.write") return "Change " + sc
        if (g.kind === "mail.send") return "Send one mail (" + sc + ")"
        return AskWords.grantWords(g.kind) + " " + sc
    }
    function revoke(id) { app.api("POST", "/api/access/revoke", { id: id }, function() { acp.load(); app.refresh() }) }
    component GrantRow: RowLayout {
        id: gr
        property var g: ({})
        property bool showTask: true
        Layout.fillWidth: true; spacing: 8
        ColumnLayout {
            Layout.fillWidth: true; spacing: 1
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideMiddle; text: acp.scopeText(gr.g)
                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight
                   text: (gr.g.standing ? "Every run, until you take it back" : gr.g.level === "always" ? "Always" : gr.g.level === "once" ? "Once" : "For this task") +
                         (gr.showTask && gr.g.task_title ? " · " + gr.g.task_title : "") + (gr.g.model ? " · " + gr.g.model : "") +
                         (gr.g.open_task && ["thinking", "running", "needs_you", "queued"].indexOf(gr.g.task_status) < 0
                          ? " · task finished; works again only if you reply to it" : "")
                   font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
        }
        Btn { small: true; text: "Take back"; onClicked: acp.revoke(gr.g.id) }
    }
    ColumnLayout {
        anchors.fill: parent; anchors.margins: 18; spacing: 14
        PageTitle { title: "Access"; sub: "The AI can only use what you allowed. Taking access back stops the task that was using it." }
        RowLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; spacing: 14
            ScrollView {
                id: leftSv
                Layout.preferredWidth: 420; Layout.maximumWidth: 420; Layout.fillHeight: true
                clip: true; contentWidth: availableWidth
            ColumnLayout {
                width: leftSv.availableWidth; spacing: 14
                Panel {
                    Layout.fillWidth: true
                    ColumnLayout {
                        width: parent.width; spacing: 8
                        Label2 { label: "Allowed now (" + acp.nowGrants.length + ")" }
                        Text { visible: acp.nowGrants.length === 0; text: "Nothing is allowed right now."; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                        Repeater {
                            model: acp.nowGrants
                            delegate: GrantRow { g: modelData }
                        }
                    }
                }
                Repeater {
                    model: acp.standing
                    delegate: Panel {
                        id: sp
                        required property var modelData
                        Layout.fillWidth: true
                        ColumnLayout {
                            width: parent.width; spacing: 8
                            Label2 { Layout.fillWidth: true; elide: Text.ElideRight; label: "Standing for " + sp.modelData.title }
                            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap
                                   text: "This task repeats. What you allowed “for this task” stays allowed between its runs."
                                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                            Repeater {
                                model: sp.modelData.grants
                                delegate: GrantRow { g: modelData; showTask: false }
                            }
                        }
                    }
                }
                Panel {
                    Layout.fillWidth: true
                    ColumnLayout {
                        width: parent.width; spacing: 6
                        Label2 { label: "Never offered to the AI" }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap
                               text: acp.d.protected.join(", ")
                               font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.muted }
                    }
                }
            }
            }
            Panel {
                id: actPanel
                Layout.fillWidth: true; Layout.fillHeight: true
                ColumnLayout {
                    width: parent.width; height: actPanel.height - actPanel.pad * 2; spacing: 6
                    Label2 { label: "Activity" }
                    ListView {
                        Layout.fillWidth: true; Layout.fillHeight: true
                        clip: true; spacing: 4
                        boundsBehavior: Flickable.StopAtBounds
                        model: acp.d.activity
                        ScrollBar.vertical: ScrollBar {}
                        delegate: RowLayout {
                            width: ListView.view.width - 12; spacing: 10
                            Text { textFormat: Text.PlainText; text: Qt.formatTime(new Date(modelData.ts * 1000), "hh:mm:ss"); font.family: app.th.mono; font.pixelSize: app.fs(11); color: app.th.muted }
                            Text { textFormat: Text.PlainText; Layout.preferredWidth: 150; elide: Text.ElideRight; text: AskWords.activity(modelData.kind); font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: app.th.text }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideMiddle; maximumLineCount: 1
                                   text: String(modelData.detail || "").split(app.home + "/").join("~/").replace(/\s*\n\s*/g, " ")
                                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text }
                            Text { textFormat: Text.PlainText; text: modelData.outcome; font.family: app.th.font; font.pixelSize: app.fs(11)
                                   color: modelData.outcome.indexOf("denied") >= 0 || modelData.outcome.indexOf("blocked") >= 0 ? app.th.danger : app.th.muted }
                        }
                    }
                }
            }
        }
    }
}
