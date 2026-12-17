import QtQuick
import QtQuick.Layouts

// v0.6: the Deck's panel for a Writer draft or summary (aiosd/writer.py). A draft shows its 4 steps as they happen,
// the words typed so far, Stop (Super+Esc) and Let me type while it types, Resume when a key you pressed paused it, and
// Undo the draft and Pin to dashboard once it's saved. A summary shows its points with Insert, Copy and Save to Memory;
// nothing in your document changes unless you press Insert.
Rectangle {
    id: wp
    property string taskId: app.writerTask || demoId
    readonly property string demoId: {
        if (!app.writerDemo) return ""
        var all = app.st.tasks || []
        for (var i = 0; i < all.length; i++) if (all[i].writer && all[i].writer.kind === app.writerDemo) return all[i].id
        return ""
    }
    readonly property var t: {
        var all = app.st.tasks || []
        for (var i = 0; i < all.length; i++) if (all[i].id === taskId) return all[i]
        return null
    }
    readonly property var w: t && t.writer ? t.writer : null
    readonly property bool draft: !!w && w.kind === "writer_draft"
    readonly property bool live: !!t && (t.status === "running" || t.status === "thinking" || t.status === "queued")
    readonly property var sum: w && w.summary ? w.summary : null
    property bool copied: false
    property bool compact: false        // small screens: no step notes, no "You asked" line, no footnote
    visible: !!w
    width: 360
    height: col.implicitHeight + 32
    radius: app.th.cardRadius; color: app.th.card; border.width: 1; border.color: app.th.line
    z: 40

    function post(path, body, done) {
        app.api("POST", path, body, function(o, code) {
            if (code !== 200) app.say((o && o.error) || "That didn't work.")
            else if (done) done(o)
            app.refresh()
        })
    }
    function stepNote(label) {
        var ss = (t && t.steps) || []
        for (var i = ss.length - 1; i >= 0; i--) {
            var x = typeof ss[i] === "string" ? ss[i] : (ss[i].text || "")
            if (x.indexOf(label + ": ") === 0) return x.substring(label.length + 2)
        }
        return ""
    }
    readonly property string statusText: {
        if (!t || !w) return ""
        if (t.status === "queued" || t.waiting) return "Waiting for its turn: another task is using the AI model"
        if (draft) {
            if (w.typed_pause) return "Paused: you typed in the document"
            if (live) return w.step <= 2 ? "Opening Writer" : "AI is typing in Writer · " + w.words + " words"
            if (t.status === "stopped") return "Stopped. What was typed is still in Writer, not saved."
            if (t.status === "failed") return app.firstLine(t.output || "It didn't work.")
            if (w.undone) return "Undone. The file is in Trash."
            return "Saved as " + w.saved + " · " + w.sections + " sections, " + w.words + " words"
        }
        if (live) return "Reading the document in front"
        if (t.status === "failed") return app.firstLine(t.output || "It didn't work.")
        if (!sum) return app.firstLine(t.output || "")
        return w.inserted ? "Inserted at the top of " + sum.name : "Only read. Your document hasn't changed."
    }
    readonly property var steps: [["Open Writer", 1], ["New document", 2], ["Write a first draft", 3], ["Save in Documents", 4]]

    Keys.onEscapePressed: app.writerTask = ""

    ColumnLayout {
        id: col
        x: 16; y: 16; width: parent.width - 32; spacing: 10
        RowLayout {
            Layout.fillWidth: true; spacing: 10
            Rectangle {
                Layout.preferredWidth: 30; Layout.preferredHeight: 30; radius: app.th.hud ? 2 : app.th.helm ? 4 : 8
                color: app.th.soft; border.width: 1; border.color: app.th.line
                LineIcon { anchors.centerIn: parent; width: 17; height: 17; name: wp.draft ? "pen" : "doc"; ink: app.th.primary }
            }
            Text { textFormat: Text.PlainText;
                Layout.fillWidth: true; elide: Text.ElideRight
                text: wp.draft ? (wp.w && wp.w.file ? wp.w.file.replace(/\.odt$/, "") : "Draft in Writer")
                               : "Summary" + (wp.sum ? " of " + wp.sum.name : "")
                font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.DemiBold; color: app.th.text
            }
            Text {
                text: "×"; font.pixelSize: app.fs(20); color: app.th.muted
                Accessible.role: Accessible.Button; Accessible.name: "Hide this panel"
                MouseArea { anchors.fill: parent; anchors.margins: -6; cursorShape: Qt.PointingHandCursor; onClicked: app.writerTask = "" }
            }
        }
        RowLayout {
            Layout.fillWidth: true; spacing: 8
            Rectangle {
                width: 8; height: 8; radius: 4
                color: wp.live && !(wp.w && wp.w.typed_pause) ? app.th.primary : wp.t && wp.t.status === "failed" ? app.th.danger : app.th.muted
                SequentialAnimation on opacity { running: wp.live && app.motion; loops: Animation.Infinite
                    NumberAnimation { to: 0.3; duration: 600 } NumberAnimation { to: 1; duration: 600 } }
            }
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: wp.statusText; wrapMode: Text.Wrap
                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
        }
        Text { textFormat: Text.PlainText;
            Layout.fillWidth: true; visible: !!wp.t && !wp.compact; elide: Text.ElideRight
            text: "You asked: “" + (wp.t ? wp.t.prompt : "") + "”"
            font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
        }

        // ---- a draft: the plan, step by step
        Repeater {
            model: wp.draft ? wp.steps : []
            delegate: RowLayout {
                readonly property int n: modelData[1]
                readonly property bool isDone: wp.w && (wp.w.step > n || (n === 4 && !!wp.w.saved))
                readonly property bool isNow: wp.w && wp.live && wp.w.step === n
                Layout.fillWidth: true; spacing: 10
                Rectangle {
                    Layout.alignment: Qt.AlignTop; width: 20; height: 20; radius: 10
                    color: isDone ? app.th.primary : "transparent"; border.width: isDone ? 0 : 1.5
                    border.color: isNow ? app.th.primary : app.th.line
                    Text { textFormat: Text.PlainText; anchors.centerIn: parent; text: isDone ? "✓" : n; font.pixelSize: app.fs(11); font.weight: Font.Bold
                           color: isDone ? app.th.inkAccent : isNow ? app.th.primary : app.th.muted }
                }
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 1
                    Text { textFormat: Text.PlainText; text: modelData[0]; font.family: app.th.font; font.pixelSize: app.fs(13)
                           font.weight: isNow ? Font.DemiBold : Font.Normal; color: isDone || isNow ? app.th.text : app.th.muted }
                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; visible: text !== "" && (!wp.compact || n === 3); wrapMode: Text.Wrap
                           text: n === 3 && wp.w && wp.w.words ? wp.w.words + " words so far" + (wp.w.sections ? ", " + wp.w.sections + " sections" : "")
                                 : wp.stepNote(modelData[0])
                           font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                }
            }
        }
        Text { textFormat: Text.PlainText;
            Layout.fillWidth: true; visible: wp.draft && wp.w && wp.w.memory && wp.w.memory.length > 0; wrapMode: Text.Wrap
            text: "Used from Memory: " + (wp.w && wp.w.memory ? wp.w.memory.join(", ") : "") + "."
            font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
        }
        Flow {
            Layout.fillWidth: true; spacing: 8; visible: wp.draft
            Btn { visible: wp.live && wp.w && wp.w.typed_pause; small: true; kind: "primary"; text: "Resume"
                  onClicked: wp.post("/api/writer/resume", { task: wp.taskId }) }
            Btn { visible: wp.live; small: true; kind: "danger"; text: "Stop  (Super+Esc)"
                  onClicked: wp.post("/api/tasks/" + wp.taskId + "/stop", {}) }
            Btn { visible: wp.live; small: true; text: "Let me type"
                  onClicked: wp.post("/api/writer/handover", { task: wp.taskId }, function() { app.say("The AI stopped typing. It saves what's there, and the document is yours.") }) }
            Btn { visible: !wp.live && wp.w && !!wp.w.saved && !wp.w.undone; small: true; text: "Undo the draft"
                  onClicked: wp.post("/api/writer/undo", { task: wp.taskId }, function() { app.say("Moved " + wp.w.saved + " to Trash.") }) }
            Btn { visible: !wp.live && wp.w && !!wp.w.saved && !wp.w.undone; small: true
                  text: wp.t && wp.t.pinned ? "Pinned" : "Pin to dashboard"; enabled2: !(wp.t && wp.t.pinned)
                  onClicked: wp.post("/api/tasks/" + wp.taskId + "/settings", { pinned: true }, function() { app.say("Pinned to My dashboard.") }) }
        }
        Text { textFormat: Text.PlainText;
            Layout.fillWidth: true; visible: wp.draft && !wp.compact; wrapMode: Text.Wrap
            text: wp.live ? (wp.w && wp.w.typed_pause ? "Resume types the rest at the end of the document. Let me type keeps what's there and saves it."
                                                     : "Typing a key in the document pauses the AI.")
                          : wp.w && wp.w.saved && !wp.w.undone ? "Keep typing in Writer, it's your document now. Undo the draft moves the file to Trash."
                          : ""
            font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted
        }

        // ---- a summary: read from, the points, and your three choices
        Text { textFormat: Text.PlainText;
            Layout.fillWidth: true; visible: !!wp.sum && !wp.compact; wrapMode: Text.Wrap
            text: wp.sum ? "Read from: Writer, " + wp.sum.name + " (window in front)" : ""
            font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
        }
        Text { textFormat: Text.PlainText;
            Layout.fillWidth: true; visible: !!wp.sum && wp.sum.others && wp.sum.others.length > 0; wrapMode: Text.Wrap
            text: wp.sum && wp.sum.others ? (wp.sum.others.length === 1 ? "Another Writer window is open (" + wp.sum.others[0] + ")."
                                             : wp.sum.others.length + " other Writer windows are open.")
                                             + " Bring it to the front and ask again to summarize that one." : ""
            font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text
        }
        Rectangle {
            Layout.fillWidth: true; visible: !!wp.sum
            implicitHeight: bl.implicitHeight + 20
            radius: app.th.radius; color: app.th.soft; border.width: 1; border.color: app.th.line
            ColumnLayout {
                id: bl; x: 12; y: 10; width: parent.width - 24; spacing: 6
                Repeater {
                    model: wp.sum ? wp.sum.lines : []
                    delegate: RowLayout {
                        Layout.fillWidth: true; spacing: 8
                        Text { Layout.alignment: Qt.AlignTop; text: "•"; font.pixelSize: app.fs(13); color: app.th.primary }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: modelData; wrapMode: Text.Wrap
                               font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                    }
                }
            }
        }
        Flow {
            Layout.fillWidth: true; spacing: 8; visible: !!wp.sum
            Btn { small: true; kind: "primary"; text: wp.w && wp.w.inserted ? "Inserted" : "Insert at the top"
                  enabled2: !(wp.w && wp.w.inserted)
                  onClicked: wp.post("/api/writer/insert", { task: wp.taskId }, function() { app.say("Inserted. Ctrl+Z in Writer takes it out again.") }) }
            Btn { small: true; text: wp.copied ? "Copied" : "Copy"
                  onClicked: { clip.text = (wp.sum ? wp.sum.lines : []).map(function(x) { return "• " + x }).join("\n")
                               clip.selectAll(); clip.copy(); clip.text = ""; wp.copied = true } }
            Btn { small: true; text: wp.w && wp.w.remembered ? "Saved to Memory" : "Save to Memory"
                  enabled2: !(wp.w && wp.w.remembered)
                  onClicked: wp.post("/api/writer/remember", { task: wp.taskId }) }
        }
        Text {
            Layout.fillWidth: true; visible: !!wp.sum; wrapMode: Text.Wrap
            text: "The AI only read the document. Nothing in it changes unless you press Insert, and Ctrl+Z in Writer takes it out again."
            font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted
        }
    }
    TextEdit { id: clip; visible: false }
    onTaskIdChanged: copied = false
}
