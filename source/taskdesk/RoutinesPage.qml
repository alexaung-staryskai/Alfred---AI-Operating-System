import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import "esc.js" as Esc

// Routines (v0.6): jobs the AI runs by itself on a schedule or when something happens.
// Left: the list with an On or paused switch. Right: the picked routine, its last runs, Change it, Run now, Pause, Delete.
// GET /api/routines, POST /api/routines/<id> {action: pause|resume|delete}, POST /api/tasks/<id>/run,
// POST /api/tasks/<id>/reply (Change it: the AI suggests the change on a card, nothing changes before you OK it).
Item {
    id: rp
    property var rows: []
    property string sel: ""
    property string q: ""
    property bool askDelete: false
    property string note: ""
    function load() {
        app.api("GET", "/api/routines", null, function(o, code) {
            if (code !== 200 || !o) return
            rp.rows = o.routines || []
            if (rp.sel === "" || !rp.rows.some(function(r) { return r.id === rp.sel })) rp.sel = rp.rows.length ? rp.rows[0].id : ""
        })
    }
    Timer { interval: 4000; running: rp.visible; repeat: true; triggeredOnStart: true; onTriggered: rp.load() }
    readonly property var shown: rows.filter(function(r) {
        var w = q.trim().toLowerCase()
        return !w || (r.title + " " + r.when + " " + r.what).toLowerCase().indexOf(w) >= 0 })
    readonly property var cur: { for (var i = 0; i < rows.length; i++) if (rows[i].id === sel) return rows[i]; return null }
    readonly property bool busy: !!cur && ["thinking", "running", "needs_you", "queued"].indexOf(cur.status) >= 0
    function nextWords(ts) {
        if (!ts) return "—"
        var d = new Date(ts * 1000), n = new Date()
        var same = d.toDateString() === n.toDateString()
        var tm = new Date(n.getTime() + 86400000).toDateString() === d.toDateString()
        return (same ? "Today " : tm ? "Tomorrow " : Qt.formatDate(d, "ddd d MMM ")) + Qt.formatTime(d, "HH:mm")
    }
    function act(id, a) {
        app.api("POST", "/api/routines/" + id, { action: a }, function(o, code) {
            if (code !== 200) app.say((o && o.error) || "That didn't work.")
            rp.askDelete = false; rp.load(); app.refresh()
        })
    }

    ColumnLayout {
        anchors.fill: parent; anchors.margins: 22; spacing: 14
        RowLayout {
            Layout.fillWidth: true; spacing: 12
            PageTitle { Layout.fillWidth: true; title: "Routines"
                        sub: "Jobs the AI runs by itself on a schedule or when something happens. To make one, ask in words, for example “every Friday at 5, list what I finished this week”." }
            Field { Layout.preferredWidth: 220; placeholder: "Find a routine"; onTextChanged: rp.q = text }
        }
        RowLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; spacing: 14
            // ------------------------------------------------ the list
            Panel {
                Layout.fillWidth: true; Layout.fillHeight: true
                ColumnLayout {
                    width: parent.width; spacing: 0
                    RowLayout { Layout.fillWidth: true; spacing: 8; Layout.bottomMargin: 6
                        Repeater { model: [["Routine", 3], ["When", 2], ["Next", 2], ["On or paused", 1.4]]
                            delegate: Text { textFormat: Text.PlainText; Layout.fillWidth: true; Layout.preferredWidth: modelData[1]; text: app.th.up(modelData[0])
                                             font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.DemiBold; color: app.th.muted } } }
                    Text { visible: rp.rows.length === 0; Layout.fillWidth: true; Layout.topMargin: 10; wrapMode: Text.Wrap
                           text: "No routines yet. Ask for one in the request box, like “every weekday at 8, summarize my new mail”. It is saved only after you press Save routine on its card."
                           font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                    // Ideas for an empty page: each one starts a task that proposes the routine; nothing is saved until you press Save routine.
                    Flow { visible: rp.rows.length === 0; Layout.fillWidth: true; Layout.topMargin: 8; spacing: 8
                        Repeater { model: ["Every weekday at 8, summarize my new mail",
                                           "Every Friday at 5, list what I finished this week",
                                           "On the 1st of each month, tidy my Downloads folder"]
                            delegate: Btn { small: true; kind: "ghost"; text: modelData; onClicked: app.ask(modelData) } } }
                    Text { visible: rp.rows.length > 0 && rp.shown.length === 0; Layout.topMargin: 10; text: "No routine matches."
                           font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                    Repeater {
                        model: rp.shown
                        delegate: Rectangle {
                            Layout.fillWidth: true; implicitHeight: rrow.implicitHeight + 14; radius: app.th.radius
                            color: modelData.id === rp.sel ? app.th.soft : (rma.containsMouse ? app.th.hover : "transparent")
                            MouseArea { id: rma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                        onClicked: { rp.sel = modelData.id; rp.askDelete = false } }
                            RowLayout {
                                id: rrow; x: 6; width: parent.width - 12; anchors.verticalCenter: parent.verticalCenter; spacing: 8
                                ColumnLayout { Layout.fillWidth: true; Layout.preferredWidth: 3; spacing: 1
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: modelData.title
                                           font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight
                                           text: modelData.runs ? "Ran " + modelData.runs + (modelData.runs === 1 ? " time" : " times") : "Not run yet"
                                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted } }
                                Text { textFormat: Text.PlainText; Layout.fillWidth: true; Layout.preferredWidth: 2; elide: Text.ElideRight; text: modelData.when
                                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                                Text { textFormat: Text.PlainText; Layout.fillWidth: true; Layout.preferredWidth: 2; elide: Text.ElideRight
                                       text: modelData.paused ? "—" : modelData.trigger ? "When it happens" : rp.nextWords(modelData.next_run)
                                       font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.text }
                                RowLayout { Layout.fillWidth: true; Layout.preferredWidth: 1.4; spacing: 6
                                    Switch2 { on: !modelData.paused; onToggled: rp.act(modelData.id, modelData.paused ? "resume" : "pause") }
                                    Text { textFormat: Text.PlainText; text: modelData.paused ? "Paused" : "On"; font.family: app.th.font; font.pixelSize: app.fs(12)
                                           color: modelData.paused ? app.th.muted : app.th.good } }
                            }
                        }
                    }
                    Item { Layout.fillHeight: true; implicitHeight: 10 }
                    Text { Layout.fillWidth: true; wrapMode: Text.Wrap
                           text: "Routines run with the same rules as any task: anything that sends, deletes or pays still asks you first, even at night."
                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                }
            }
            // ------------------------------------------------ the picked routine
            Panel {
                visible: !!rp.cur
                Layout.preferredWidth: Math.min(380, rp.width * 0.42); Layout.fillHeight: true; stripe: app.th.c2
                ColumnLayout {
                    width: parent.width; spacing: 10
                    RowLayout { Layout.fillWidth: true; spacing: 8
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap; text: rp.cur ? rp.cur.title : ""
                               font.family: app.th.font; font.pixelSize: app.fs(16); font.weight: Font.Bold; color: app.th.text }
                        Text { textFormat: Text.PlainText; text: !rp.cur ? "" : rp.busy ? "Running" : rp.cur.paused ? "Paused" : "On"
                               font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold
                               color: rp.cur && rp.cur.paused ? app.th.muted : app.th.good } }
                    GridLayout { Layout.fillWidth: true; columns: 2; columnSpacing: 10; rowSpacing: 6
                        Repeater {
                            model: !rp.cur ? [] : [["When", rp.cur.when], ["It does", rp.cur.what],
                                                   ["Made", Qt.formatDate(new Date(rp.cur.created * 1000), "d MMM yyyy") + (rp.cur.made_by ? ", from “" + rp.cur.made_by + "”" : "")]]
                            delegate: Item { Layout.columnSpan: 2; Layout.fillWidth: true; implicitHeight: gr.implicitHeight
                                RowLayout { id: gr; width: parent.width; spacing: 10
                                    Text { textFormat: Text.PlainText; Layout.preferredWidth: 64; Layout.alignment: Qt.AlignTop; text: app.th.up(modelData[0])
                                           font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.DemiBold; color: app.th.muted }
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap; maximumLineCount: 6; elide: Text.ElideRight; text: modelData[1]
                                           font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text } } } } }
                    Text { textFormat: Text.PlainText; text: app.th.up("Last runs"); font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.DemiBold; color: app.th.muted }
                    Text { visible: !!rp.cur && rp.cur.last_runs.length === 0; text: "It hasn't run yet."
                           font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                    Repeater {
                        model: rp.cur ? rp.cur.last_runs : []
                        delegate: RowLayout { Layout.fillWidth: true; spacing: 8
                            Text { textFormat: Text.PlainText; text: Qt.formatDateTime(new Date(modelData.t * 1000), "ddd d MMM, HH:mm")
                                   font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.text }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: (modelData.label || "").replace(/^Run \d+ · /, "")
                                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted } } }
                    Text { textFormat: Text.PlainText; text: app.th.up("Change it"); Layout.topMargin: 4
                           font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.DemiBold; color: app.th.muted }
                    RowLayout { Layout.fillWidth: true; spacing: 8
                        Field { id: chg; Layout.fillWidth: true; placeholder: "e.g. make it 7:30, or skip public holidays"
                                onAccepted: chgBtn.go() }
                        Btn { id: chgBtn; text: "Ask"; enabled2: chg.text.trim() !== "" && !rp.busy
                              function go() {
                                  if (!rp.cur || chg.text.trim() === "" || rp.busy) return
                                  app.api("POST", "/api/tasks/" + rp.cur.id + "/reply", { text: "Change this routine: " + chg.text.trim() }, function(o, code) {
                                      if (code === 200) { chg.text = ""; rp.note = "The AI will show the change on a card. Nothing changes until you OK it." }
                                      else app.say((o && o.error) || "That didn't work.")
                                      rp.load() }) }
                              onClicked: go() } }
                    Text { textFormat: Text.PlainText; visible: rp.note !== ""; Layout.fillWidth: true; wrapMode: Text.Wrap; text: rp.note
                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                    Item { Layout.fillHeight: true; implicitHeight: 4 }
                    Rectangle {
                        visible: rp.askDelete
                        Layout.fillWidth: true; implicitHeight: dcol.implicitHeight + 20; radius: app.th.radius
                        color: app.th.amberSoft; border.width: 1; border.color: app.th.amber
                        ColumnLayout { id: dcol; x: 10; y: 10; width: parent.width - 20; spacing: 8
                            Text { Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.StyledText
                                   text: "<b>Delete " + Esc.esc(rp.cur ? rp.cur.title : "") + "?</b> It stops for good. Its past results stay in History."
                                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.amberText }
                            RowLayout { spacing: 8
                                Btn { small: true; text: "Keep it"; onClicked: rp.askDelete = false }
                                Btn { small: true; kind: "danger"; text: "Delete"; onClicked: rp.act(rp.cur.id, "delete") } } }
                    }
                    RowLayout { Layout.fillWidth: true; spacing: 8
                        Btn { Layout.fillWidth: true; kind: "primary"; text: "Run now"; enabled2: !!rp.cur && !rp.busy && !app.frozen
                              onClicked: app.api("POST", "/api/tasks/" + rp.cur.id + "/run", {}, function(o, code) {
                                  if (code !== 200) app.say((o && o.error) || "That didn't work."); rp.load(); app.refresh() }) }
                        Btn { Layout.fillWidth: true; text: rp.cur && rp.cur.paused ? "Turn on" : "Pause"
                              onClicked: rp.act(rp.cur.id, rp.cur.paused ? "resume" : "pause") }
                        Btn { Layout.fillWidth: true; text: "Delete"; onClicked: rp.askDelete = true } }
                }
            }
        }
    }
}
