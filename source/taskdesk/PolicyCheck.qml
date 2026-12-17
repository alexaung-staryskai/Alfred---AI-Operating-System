import QtQuick
import QtQuick.Layouts
import "esc.js" as Esc

// The Policy check step on a task card (v0.7): Policy check, Injection guard, Working, Done, with what your policies and
// the guard found. v0.8.1: the whole v0.8 route (Understand, Plan, Check answer too), and a task that didn't finish
// shows a red cross on the step where it stopped, with the steps after it left open, never green ticks to Done.
// When a policy says "Ask me", the task waits here for one of two buttons that only you can press (on the desk, or in the phone app as its owner); a routine waits too. The AI has no tool that answers them.
//   p: the task's "policy" object (aiosd secflow.public), req: the task's waiting request (kind policy.ask) or {}
// Licensed under the Apache License, Version 2.0.
ColumnLayout {
    id: pc
    property var p: ({})
    property var req: ({})
    property string taskId: ""
    property bool compact: false         // on a small card: the stepper and the newest note only
    readonly property bool asking: req.kind === "policy.ask"
    readonly property var steps: p.steps || ["Policy check", "Injection guard", "Understand", "Plan", "Working", "Check answer", "Done"]
    spacing: 6
    // v0.8.2: a step the service reports as skipped (Check answer when no answered check ran) is drawn as a dash
    function skip(i) { return (p.skipped || []).indexOf(i) >= 0 }
    function inkOf(i) {
        if (skip(i)) return app.th.muted
        if (i < p.stage || (i === p.stage && p.mark === "done")) return app.th.good
        if (i === p.stage) return p.mark === "stop" || p.mark === "fail" ? app.th.danger : p.mark === "wait" ? app.th.amberText : app.th.accent
        return app.th.muted
    }
    function markOf(i) {
        if (skip(i)) return "–"
        if (i < p.stage || (i === p.stage && p.mark === "done")) return "✓"
        if (i === p.stage) return p.mark === "fail" ? "✕" : p.mark === "stop" ? "■" : p.mark === "wait" ? "!" : "●"
        return "○"
    }
    // the stepper
    Flow {
        Layout.fillWidth: true; spacing: 4
        Repeater {
            model: pc.steps
            delegate: Row {
                spacing: 4
                Rectangle {
                    width: sl.implicitWidth + 26; height: 22; radius: 11
                    color: index === pc.p.stage ? app.th.soft : "transparent"; border.width: 1; border.color: pc.inkOf(index)
                    Row { anchors.centerIn: parent; spacing: 5
                        Text { textFormat: Text.PlainText; text: pc.markOf(index); font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.Bold; color: pc.inkOf(index) }
                        Text { textFormat: Text.PlainText; id: sl; text: modelData; font.family: app.th.font; font.pixelSize: app.fs(11.5)
                               font.weight: index === pc.p.stage ? Font.DemiBold : Font.Normal; color: index <= pc.p.stage && !pc.skip(index) ? app.th.text : app.th.muted } }
                }
                Rectangle { visible: index < pc.steps.length - 1; width: 10; height: 1; anchors.verticalCenter: parent.verticalCenter; color: app.th.line }
            }
        }
    }
    // what was found
    Repeater {
        model: pc.compact ? (pc.p.notes || []).slice(-1) : (pc.p.notes || [])
        delegate: Text {
            Layout.fillWidth: true; wrapMode: Text.WordWrap; textFormat: Text.StyledText
            maximumLineCount: pc.compact ? 2 : 6; elide: Text.ElideRight
            text: "<b>" + Esc.esc(modelData.who || "") + "</b> " + Esc.esc(modelData.text || "")
            font.family: app.th.font; font.pixelSize: app.fs(12)
            color: modelData.tone === "bad" ? app.th.danger : modelData.tone === "warn" ? app.th.amberText
                 : modelData.tone === "good" ? app.th.good : modelData.tone === "muted" ? app.th.muted : app.th.text
        }
    }
    // Ask me: only you can answer
    Rectangle {
        visible: pc.asking
        Layout.fillWidth: true; implicitHeight: ac.implicitHeight + 20; radius: app.th.radius
        color: app.th.amberSoft; border.width: 1; border.color: app.th.amber
        ColumnLayout {
            id: ac; x: 12; y: 10; width: parent.width - 24; spacing: 6
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: pc.req.reason || "Your policy asks you first."
                   font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
            RowLayout { Layout.fillWidth: true; spacing: 8
                Btn { text: "Don't run"; enabled2: !app.frozen; onClicked: app.decide(pc.taskId, pc.req.id, "deny") }
                Btn { kind: "primary"; text: "Allow this once"; enabled2: !app.frozen; onClicked: app.decide(pc.taskId, pc.req.id, "once") }
                Item { Layout.fillWidth: true } }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap
                   text: "For this task only. Policy buttons are for you only: the AI can't press them, and a routine waits until you answer."
                   font.family: app.th.font; font.pixelSize: app.fs(11.5); color: app.th.amberText }
        }
    }
}
