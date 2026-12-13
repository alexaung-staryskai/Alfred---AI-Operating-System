import QtQuick
import QtQuick.Layouts

// First run: no model yet.
Panel {
    id: w
    property var cat: []
    glow: true
    function load() { app.api("GET", "/api/models", null, function(o) { if (o) w.cat = o.catalogue }) }
    Timer { interval: 1000; running: w.visible; repeat: true; triggeredOnStart: true; onTriggered: w.load() }
    pad: 26
    ColumnLayout {
        width: parent.width; spacing: 14
        Text { text: "Welcome to Agent-OS"; font.family: app.th.font; font.pixelSize: app.fs(26); font.weight: Font.Bold; color: app.th.text }
        Text { Layout.fillWidth: true; wrapMode: Text.WordWrap
               text: "The assistant runs on this computer, with no cloud. It needs a model first. Qwen3.5 4B is the default: about 3 GB to download, and it runs on 8 GB of memory."
               font.family: app.th.font; font.pixelSize: app.fs(15); color: app.th.text }
        Repeater {
            model: w.cat.filter(function(m) { return m.id !== "qwen3.5-9b" })
            delegate: ModelOffer { Layout.fillWidth: true; m: modelData; onChanged: w.load() }
        }
        Text { Layout.fillWidth: true; wrapMode: Text.WordWrap
               text: "No internet? Copy .gguf files to a USB drive named AIOS-MODELS and plug it in." + (app.st.live ? " To keep models after a restart, install to a disk or set up a data disk in Settings." : "")
               font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
        Btn { text: "Look around first"; kind: "ghost"; onClicked: app.welcomeDismissed = true }
    }
}
