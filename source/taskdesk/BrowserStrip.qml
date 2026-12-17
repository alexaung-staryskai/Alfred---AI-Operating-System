// Licensed under the Apache License, Version 2.0.
import QtQuick
import QtQuick.Layouts

// v0.7: the AI's tab in Firefox, on a task: "Working in Firefox" with Take over, Hand back, Stop and Show tab.
// The same buttons are on the striped bar inside the tab itself. Signing in, paying and agreeing to terms stay yours:
// the AI hands the tab over and waits. POST /api/tasks/<id>/browser {action: take | back | stop | show}.
Rectangle {
    id: bs
    property var t: ({})
    readonly property var b: t && t.browser ? t.browser : null
    readonly property string state2: b ? (b.state || "") : ""
    readonly property bool live: ["queued", "thinking", "running", "needs_you"].indexOf(t.status) >= 0
    visible: b !== null && (live || state2 === "done" || state2 === "stopped")
    implicitHeight: bl.implicitHeight + 16; radius: app.th.radius
    color: state2 === "take" || state2 === "needs_you" ? app.th.amberSoft : app.th.soft
    border.width: 1; border.color: state2 === "take" || state2 === "needs_you" ? app.th.amber : app.th.line

    function send(what) {
        app.api("POST", "/api/tasks/" + bs.t.id + "/browser", { action: what }, function(o, code) {
            if (code !== 200) { app.say("That tab is closed."); return }
            if (what === "take") app.say("The tab is yours. The AI waits until you press Hand back.")
            if (what === "stop") app.say("Stopped.")
            app.refresh()
        })
    }
    readonly property string headLine: state2 === "take" ? "You have the tab in Firefox"
                                     : state2 === "needs_you" ? "Your turn in Firefox"
                                     : state2 === "done" ? "Done in Firefox"
                                     : state2 === "stopped" ? "Stopped in Firefox"
                                     : "Working in Firefox"
    readonly property string line: state2 === "take" ? "The AI waits. Press Hand back when you're done."
                                 : state2 === "needs_you" ? (b && b.why ? b.why : "The AI handed you the tab.")
                                 : state2 === "done" || state2 === "stopped" ? "Firefox was minimized; the tab stays open."
                                 : (b && (b.title || b.host) ? (b.title || b.host) : "A tab of its own, with its own cookies")

    ColumnLayout {
        id: bl; x: 10; y: 8; width: parent.width - 20; spacing: 6
        RowLayout { Layout.fillWidth: true; spacing: 8
            LineIcon { width: 18; height: 18; name: "fox"; ink: bs.state2 === "take" || bs.state2 === "needs_you" ? app.th.amberText : app.th.primary }
            ColumnLayout { Layout.fillWidth: true; spacing: 0
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: bs.headLine + (bs.b && bs.b.host ? " · " + bs.b.host : "")
                       font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: bs.line
                       font.family: app.th.font; font.pixelSize: app.fs(12)
                       color: bs.state2 === "take" || bs.state2 === "needs_you" ? app.th.amberText : app.th.muted } } }
        Flow { Layout.fillWidth: true; spacing: 6
            Btn { visible: bs.live && bs.state2 === "working"; small: true; text: "Take over"; onClicked: bs.send("take") }
            Btn { visible: bs.live && (bs.state2 === "take" || bs.state2 === "needs_you"); small: true; kind: "primary"; text: "Hand back"; onClicked: bs.send("back") }
            Btn { small: true; kind: "ghost"; text: "Show tab"; onClicked: bs.send("show") }
            Btn { visible: bs.live; small: true; kind: "ghost"; text: "Stop"; onClicked: bs.send("stop") } }
    }
}
