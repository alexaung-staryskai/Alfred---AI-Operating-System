import QtQuick
import QtQuick.Layouts

// Settings › On-device AI › Speed check (v0.8.2, X8): one read-only line that says which speed-up the first-start speed
// check kept on this computer (none, the helper draft model, or multi-token prediction) and how fast it was, a short
// second line on what wasn't kept and why, and "Run speed check again". Only you can run it: the button is the desk's
// own call (POST /api/models/speedcheck is desk-only) and the AI has no tool for it.
// `info` is the speed_check part of GET /api/settings; `done()` asks the page to load its settings again.
// Licensed under the Apache License, Version 2.0.
ColumnLayout {
    id: sc
    property var info: ({})
    property bool asked: false
    property string msg: ""
    readonly property bool running: !!(info && info.running) || asked
    signal done()
    Layout.fillWidth: true; spacing: 4

    function run() {
        sc.msg = ""
        sc.asked = true
        app.api("POST", "/api/models/speedcheck", {}, function(o, code) {
            if (code !== 200) { sc.asked = false; sc.msg = (o && o.error) || "The speed check didn't start." }
            sc.done()
        })
    }
    // While it runs: look again every two seconds (the engine is stopped and started for each way it is timed)
    Timer {
        interval: 2000; repeat: true; running: sc.running && sc.visible
        onTriggered: app.api("GET", "/api/models/speedcheck", null, function(o, code) {
            if (code === 200 && o && !o.running) { sc.asked = false; sc.done() }
            else if (code === 200 && o) sc.info = Object.assign({}, sc.info, { running: true, line: o.line })
        })
    }

    RowLayout {
        Layout.fillWidth: true; spacing: 8
        Text { Layout.fillWidth: true; text: "Speed check"; font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text }
        Btn { small: true; text: sc.running ? "Checking…" : "Run speed check again"
              enabled: !sc.running && !!(sc.info && sc.info.can_run)
              onClicked: sc.run() }
    }
    Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap
           text: (sc.info && sc.info.line) || "Not checked yet."
           font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
    Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap
           visible: text !== ""
           text: sc.msg || (sc.info && sc.info.more) || ""
           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
    Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap
           text: "It times the installed model with no speed-up, with the helper draft model (12 GB or more) and with " +
                 "multi-token prediction when the model file has it, and keeps the fastest that fits in memory. It takes " +
                 "a few minutes; tasks wait meanwhile. Nothing is downloaded."
           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
}
