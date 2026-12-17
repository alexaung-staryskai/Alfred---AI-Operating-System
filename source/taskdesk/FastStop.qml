import QtQuick

// v0.8.2: Stop that never waits for the AI service's web side. The desk writes a stop request into the folder that
// holds the service's key for this boot (only this user can open it); the service watches for it, stops everything
// and writes what it stopped to aios-stop-done, which is read back here. The usual POST /api/safety/stop still goes
// out too (main.qml stopAll), so an older service, or a desk started without a key file, stops as before.
// The desk's launcher sets QML_XHR_ALLOW_FILE_WRITE=1 for this one write.
// Licensed under the Apache License, Version 2.0.
Item {
    id: fs
    property string keyFile: ""         // the service's key file (--token-file); the request goes next to it
    readonly property string runDir: keyFile.indexOf("/") >= 0 ? keyFile.substring(0, keyFile.lastIndexOf("/")) : ""
    property real sentAt: 0
    property bool confirmed: false      // the service said it stopped (the done file is newer than the request)
    property int tries: 0
    signal stopped(string summary)

    function send() {
        if (!runDir) return false
        sentAt = Date.now() / 1000
        confirmed = false
        tries = 0
        var x = new XMLHttpRequest()
        x.open("PUT", "file://" + runDir + "/aios-stop-request")
        try { x.send("you") } catch (e) { return false }
        poll.restart()
        return true
    }
    Timer {
        id: poll
        interval: 200; repeat: true
        onTriggered: {
            fs.tries++
            var r = new XMLHttpRequest()
            try { r.open("GET", "file://" + fs.runDir + "/aios-stop-done", false); r.send(null) } catch (e) { return }
            var d = null
            try { d = JSON.parse(String(r.responseText || "")) } catch (e2) { d = null }
            if (d && Number(d.ts) >= fs.sentAt - 0.5) {
                poll.stop(); fs.confirmed = true; fs.stopped(String(d.summary || ""))
            } else if (fs.tries >= 25) poll.stop()
        }
    }
}
