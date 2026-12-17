import QtQuick
import QtQuick.Layouts
import "mdsafe.js" as MdSafe
import "esc.js" as Esc

// One task: what you asked, its steps, the streamed answer, and any OK it waits for.
Panel {
    id: tc
    property var t: ({})
    property bool expanded: false
    readonly property bool active: ["queued", "thinking", "running", "needs_you"].indexOf(t.status) >= 0
    edge: t.status === "needs_you" ? app.th.amber : app.th.cardLine
    stripe: t.status === "needs_you" ? app.th.amber : t.status === "done" ? app.th.c4
          : (t.status === "stopped" || t.status === "failed") ? app.th.c3 : app.th.c2
    glow: active

    // The answer is Markdown, drawn through the shared filter (mdsafe.js): pictures become links and raw HTML is
    // shown as text, so an answer can't make Svareon fetch anything from the network.

    function statusText(s) {
        return ({queued: "Queued", thinking: "Thinking", running: "Working", needs_you: "Needs you",
                 done: "Done", failed: "Didn't finish", stopped: "Stopped"})[s] || s
    }
    function statusColor(s) {
        if (s === "needs_you") return app.th.amber
        if (s === "done") return app.th.good
        if (s === "failed" || s === "stopped") return app.th.muted
        return app.th.accent
    }

    ColumnLayout {
        id: col
        width: parent.width
        spacing: 10
        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            Text { textFormat: Text.PlainText;
                Layout.fillWidth: true
                text: tc.t.title || ""
                font.family: app.th.font; font.pixelSize: app.fs(16); font.weight: Font.DemiBold
                color: app.th.text; wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight
            }
            Rectangle {
                radius: app.th.helm ? 2 : 10; height: 22; width: st.implicitWidth + 18
                color: Qt.rgba(tc.statusColor(tc.t.status).r, tc.statusColor(tc.t.status).g, tc.statusColor(tc.t.status).b, 0.16)
                border.width: app.th.hud ? 1 : 0
                border.color: tc.statusColor(tc.t.status)
                Text { textFormat: Text.PlainText;
                    id: st; anchors.centerIn: parent
                    text: app.th.up(tc.statusText(tc.t.status))
                    font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold
                    color: tc.statusColor(tc.t.status)
                }
            }
        }
        // v0.8: when it closes by itself (Settings > Home > Close finished tasks after)
        Text { textFormat: Text.PlainText; visible: !!tc.t.closes_words && !tc.t.closed; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: tc.t.closes_words || ""
               font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
        // v0.7: the Policy check step (and, when a policy says Ask me, the AccessCard below shows its buttons)
        PolicyCheck {
            Layout.fillWidth: true
            visible: !!tc.t.policy && !(tc.t.request && tc.t.request.kind === "policy.ask")
            p: tc.t.policy || ({}); taskId: tc.t.id || ""; compact: true
        }
        // Steps (newest four). One Text, so the layout always knows its height.
        Text { textFormat: Text.PlainText;
            Layout.fillWidth: true
            visible: (tc.t.steps || []).length > 0
            text: (tc.t.steps || []).slice(-4).map(function(s) { return "• " + s.text }).join("\n")
            font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
            lineHeight: 1.15; wrapMode: Text.NoWrap; elide: Text.ElideRight; maximumLineCount: 4
        }
        BrowserStrip { Layout.fillWidth: true; t: tc.t }      // v0.7: the AI's tab in Firefox
        AccessCard {
            Layout.fillWidth: true
            visible: !!tc.t.request
            req: tc.t.request || ({})
            taskId: tc.t.id || ""
        }
        // The answer
        Rectangle {
            Layout.fillWidth: true
            visible: (tc.t.output || "").length > 0
            color: "transparent"
            Layout.preferredHeight: Math.min(out.contentHeight, tc.expanded ? 100000 : 190)
            clip: true
            TextEdit {
                id: out
                width: col.width      // the column's width, not the box's: avoids a layout loop
                readOnly: true; selectByMouse: true
                textFormat: app.st.style === "plain" ? TextEdit.PlainText : TextEdit.MarkdownText
                text: app.st.style === "plain" ? MdSafe.inert((tc.t.output || "").trim())
                                                  : MdSafe.safe((tc.t.output || "").trim(), String(app.th.dark ? app.th.primary : app.th.accent))
                wrapMode: Text.Wrap
                font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text
                selectionColor: app.th.accent; selectedTextColor: app.th.inkAccent
            }
        }
        // Charts, drawn here from the numbers in the answer
        Repeater {
            model: tc.t.charts || []
            delegate: ChartView { c: modelData }
        }
        // Web pages the AI's own reader opened for this task
        Text { textFormat: Text.PlainText;
            Layout.fillWidth: true
            visible: (tc.t.pages || []).length > 0
            text: "Pages read: " + (tc.t.pages || []).map(function(p) { return p.title }).join(" · ")
            font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted; elide: Text.ElideRight
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Text { textFormat: Text.PlainText;
                Layout.fillWidth: true
                text: {
                    var parts = []
                    if (tc.t.model) parts.push("Model: " + tc.t.model)
                    if ((tc.t.folders || []).length) parts.push("Folders: " + tc.t.folders.map(function(f) { return f.replace(app.home, "~") }).join(", "))
                    if (tc.t.tps) parts.push("about " + app.wordsPerSec(tc.t.tps) + " words/s")
                    if (tc.t.draft) parts.push(tc.t.draft)
                    return parts.join("   ·   ")
                }
                font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted; elide: Text.ElideRight
            }
            Btn { small: true; kind: "ghost"; visible: out.contentHeight > 190; text: tc.expanded ? "Show less" : "Show all"; onClicked: tc.expanded = !tc.expanded }
            Btn { small: true; visible: tc.active; text: "Stop"; onClicked: app.api("POST", "/api/tasks/" + tc.t.id + "/stop", {}) }
            Btn { small: true; kind: "ghost"; visible: !tc.active; text: "Dismiss"; onClicked: app.api("POST", "/api/tasks/" + tc.t.id + "/dismiss", {}) }
        }
    }
}
