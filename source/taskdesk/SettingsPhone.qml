import QtQuick
import QtQuick.Layouts
import "esc.js" as Esc

// Settings, Phone (v0.5): pair a phone, the authenticator app (shared with Telegram), how it connects (same Wi-Fi,
// plain http), and what it can and can't do.
// GET /api/phone, POST /api/phone {enabled}, POST /api/phone/pair, POST /api/phone/unpair {id},
// POST /api/phone/rename {id, name}, POST /api/phone/clear_lock
ColumnLayout {
    id: ph
    spacing: 14
    property var d: ({})
    property var pair: null              // {code, qr_svg, url, expires} while pairing
    property bool pairing: false         // pairing another phone while one is paired
    property string pairErr: ""          // why no code came (phone reach is off, too many wrong tries)
    property string renaming: ""         // id of the paired phone being renamed
    property real now: Date.now() / 1000
    readonly property var p: {           // GET /api/phone, else the state's phone block
        var o = {}, k, a = app.st.phone || {}
        for (k in a) o[k] = a[k]
        for (k in d) o[k] = d[k]
        return o
    }
    readonly property var paired: p.paired || []
    readonly property bool known: p.available !== undefined
    function load() { app.api("GET", "/api/phone", null, function(o, code) { if (code === 200 && o) ph.d = o }) }
    function post(path, body, done) {
        app.api("POST", path, body, function(o, code) {
            if (code === 200) { if (done) done(o) } else if (code === 404) app.say("This needs a newer Svareon service.")
            ph.load(); app.refresh()
        })
    }
    function newCode() {
        app.api("POST", "/api/phone/pair", {}, function(o, code) {
            if (code === 200 && o) { ph.pair = o; ph.pairErr = "" }
            else { ph.pair = null; ph.pairErr = o && o.error ? o.error : "No pairing code right now." }
            if (code === 404) app.say("This needs a newer Svareon service.")
        })
    }
    function fmtCode(c) { c = String(c || ""); return c.length === 6 ? c.slice(0, 3) + " " + c.slice(3) : c }
    function ago(t) {
        if (!t) return ""
        var s = now - t
        if (s < 90) return "just now"
        if (s < 3600) return Math.round(s / 60) + " minutes ago"
        return app.hm(t)
    }
    onVisibleChanged: if (visible) { load(); if (!paired.length && !pair) newCode() }
    Timer { interval: 5000; running: ph.visible; repeat: true; onTriggered: { ph.now = Date.now() / 1000; ph.load()
                                                                             if (ph.pair && ph.pair.expires && ph.pair.expires < ph.now) ph.newCode() } }

    component Lab: Text { textFormat: Text.PlainText; font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.DemiBold; font.letterSpacing: app.th.caps ? 1.2 : 0.6; color: app.th.muted
                          text: "" }
    component Line: Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }

    // availability
    Rectangle {
        Layout.fillWidth: true; implicitHeight: avRow.implicitHeight + 20; radius: app.th.cardRadius
        readonly property bool ok: !ph.known || !!ph.p.available
        color: ok ? (app.th.dark ? "#13261a" : "#e6f4ea") : app.th.amberSoft
        border.width: 1; border.color: ok ? app.th.good : app.th.amber
        RowLayout {
            id: avRow; x: 14; y: 10; width: parent.width - 28; spacing: 12
            LineIcon { width: 20; height: 20; Layout.alignment: Qt.AlignTop; name: parent.parent.ok ? "shield" : "warn"; ink: parent.parent.ok ? app.th.good : app.th.amberText }
            Line {
                textFormat: Text.StyledText
                text: !ph.known ? "Checking whether phone reach is available…"
                    : ph.p.available ? "<b>Phone reach is ready.</b>"
                    : "<b>Phone reach is off for now.</b> " + Esc.esc(ph.p.why_not || "Svareon's safety check on outside text has to pass on this computer first.")
            }
        }
    }
    RowLayout {
        visible: ph.known && !!ph.p.available
        Layout.fillWidth: true; spacing: 12
        ColumnLayout { Layout.fillWidth: true; spacing: 0
            Line { text: "Let my phone reach this computer"; font.pixelSize: app.fs(14) }
            Line { text: ph.p.enabled ? "On. Only paired phones can connect." : "Off. Paired phones can't connect until you turn this on."; color: app.th.muted; font.pixelSize: app.fs(12) } }
        Switch2 { on: !!ph.p.enabled
                  onToggled: { var on = !ph.p.enabled
                      ph.post("/api/phone", { enabled: on }, function(o) {
                          if (o && o.ok === false && o.error) app.say(o.error)
                          else if (on && !ph.paired.length) ph.newCode() }) } }
    }

    RowLayout {
        visible: !!ph.p.pairing_locked || !!ph.p.codes_locked
        Layout.fillWidth: true; spacing: 10
        Line { text: ph.p.pairing_locked ? "Pairing is paused after too many wrong codes." : "Code checks on the phone or in Telegram are paused after too many wrong codes."
               color: app.th.amberText }
        Btn { small: true; text: "Clear lock"
              onClicked: ph.post("/api/phone/clear_lock", {}, function() { app.say("Lock cleared. Pairing and codes work again."); if (!ph.paired.length || ph.pairing) ph.newCode() }) }
    }
    GridLayout {
        Layout.fillWidth: true; columns: width > 760 ? 2 : 1; columnSpacing: 14; rowSpacing: 14
        opacity: ph.known && !ph.p.available ? 0.5 : 1
        // pairing, or the paired phone
        Panel {
            Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.alignment: Qt.AlignTop; stripe: app.th.c1
            ColumnLayout {
                width: parent.width; spacing: 6
                // paired
                Repeater {
                    model: ph.pairing ? [] : ph.paired
                    delegate: ColumnLayout {
                        Layout.fillWidth: true; spacing: 4
                        LineIcon { Layout.alignment: Qt.AlignHCenter; Layout.topMargin: 6; width: 34; height: 34; name: "phone"; ink: app.th.good }
                        Text { Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; text: "Your phone is paired"
                               font.family: app.th.font; font.pixelSize: app.fs(16); font.weight: Font.Bold; color: app.th.text }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                               text: [modelData.name || "Phone", modelData.paired ? "paired " + app.when(modelData.paired) : "", modelData.last_seen ? "last seen " + ph.ago(modelData.last_seen) : ""].filter(function(x) { return x }).join(" · ")
                               font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                        RowLayout { Layout.alignment: Qt.AlignHCenter; Layout.topMargin: 4; spacing: 8
                            Field { id: renF; visible: ph.renaming === modelData.id; Layout.preferredWidth: 160; placeholder: "Name, e.g. My Pixel" }
                            Btn { visible: ph.renaming === modelData.id; small: true; kind: "primary"; text: "Save"; enabled2: renF.value.trim() !== ""
                                  onClicked: ph.post("/api/phone/rename", { id: modelData.id, name: renF.value }, function() { ph.renaming = ""; renF.value = "" }) }
                            Btn { visible: ph.renaming !== modelData.id; small: true; kind: "ghost"; text: "Rename"; onClicked: ph.renaming = modelData.id }
                            Btn { small: true; text: "Unpair"; onClicked: ph.post("/api/phone/unpair", { id: modelData.id }) } }
                        Rectangle { visible: index < ph.paired.length - 1; Layout.fillWidth: true; Layout.preferredHeight: 1; Layout.topMargin: 8; color: app.th.line }
                    }
                }
                Btn { visible: ph.paired.length > 0 && !ph.pairing; Layout.alignment: Qt.AlignHCenter; Layout.topMargin: 6; kind: "ghost"; small: true
                      text: "Pair another phone"; onClicked: { ph.pairing = true; ph.newCode() } }
                // not paired: QR and code
                ColumnLayout {
                    visible: ph.paired.length === 0 || ph.pairing
                    Layout.fillWidth: true; spacing: 4
                    Text { Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; text: "Scan with your phone"
                           font.family: app.th.font; font.pixelSize: app.fs(16); font.weight: Font.Bold; color: app.th.text }
                    Text { Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                           text: "Use the phone's camera. Svareon opens in its browser, no app store needed."
                           font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                    QrView {
                        id: qr; Layout.alignment: Qt.AlignHCenter; Layout.topMargin: 8; Layout.preferredWidth: 164; Layout.preferredHeight: 164
                        visible: ok; svg: ph.pair ? (ph.pair.qr_svg || "") : ""; matrix: ph.pair ? (ph.pair.qr || null) : null
                    }
                    Text { textFormat: Text.PlainText; visible: !qr.ok; Layout.fillWidth: true; Layout.topMargin: 8; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                           text: ph.pair ? "No picture code this time. Type the code below."
                                 : ph.pairErr ? ph.pairErr + (ph.p.enabled ? "" : " Turn on phone reach above to get a code.") : "Getting a pairing code…"
                           font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                    Text { Layout.fillWidth: true; Layout.topMargin: 8; horizontalAlignment: Text.AlignHCenter; text: "Or type this code"
                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; text: ph.pair ? ph.fmtCode(ph.pair.code) : "··· ···"
                           font.family: app.th.mono; font.pixelSize: 30; font.weight: Font.DemiBold; font.letterSpacing: 2; color: app.th.text }
                    Text { visible: !!ph.p.lan_url; Layout.fillWidth: true; Layout.topMargin: 4; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                           text: "If the camera can't scan, open this address in the phone's browser and type the code:"
                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                    Text { textFormat: Text.PlainText; visible: !!ph.p.lan_url; Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WrapAnywhere
                           text: ph.p.lan_url || ""; font.family: app.th.mono; font.pixelSize: app.fs(15); font.weight: Font.DemiBold; color: app.th.text }
                    Text { textFormat: Text.PlainText; visible: text !== ""; Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                           text: !ph.pair || !ph.pair.expires || ph.pair.expires - ph.now > 3600 ? "" : (function() { var m = Math.max(1, Math.round((ph.pair.expires - ph.now) / 60)); return "The code changes in " + m + (m === 1 ? " minute." : " minutes.") })()
                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                    RowLayout {
                        Layout.alignment: Qt.AlignHCenter; Layout.topMargin: 4; spacing: 8
                        Btn { small: true; text: "New code"; enabled2: !!ph.p.enabled; onClicked: ph.newCode() }
                        Btn { visible: ph.pairing; small: true; kind: "ghost"; text: "Cancel"; onClicked: ph.pairing = false }
                    }
                }
            }
        }
        // how it connects, what the phone can and can't do
        Panel {
            Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.alignment: Qt.AlignTop; stripe: app.th.c4
            ColumnLayout {
                width: parent.width; spacing: 8
                Lab { text: app.th.up("Approvals need a code") }
                TotpSetup { Layout.fillWidth: true; isSet: !!ph.p.totp; since: (app.st.telegram || {}).totp_since || null; onChanged: ph.load() }
                Lab { Layout.topMargin: 6; text: app.th.up("How it connects") }
                Rectangle {
                    Layout.fillWidth: true; implicitHeight: wcol.implicitHeight + 18; radius: app.th.radius
                    color: "transparent"; border.width: 2; border.color: app.th.primary
                    ColumnLayout { id: wcol; x: 12; y: 9; width: parent.width - 24; spacing: 2
                        Line { text: "Same Wi-Fi only"; font.weight: Font.Bold }
                        Line { text: "The phone opens this computer's address on your home or office Wi-Fi. This is plain http, not https: people on the same Wi-Fi could read what passes. Use it only on a network you trust."
                               color: app.th.muted; font.pixelSize: app.fs(12) }
                        Line { text: "Because it is plain http, fingerprint and face checks (passkeys) can't work here, so each approval asks for your authenticator code."
                               color: app.th.muted; font.pixelSize: app.fs(12) } }
                }
                Rectangle {
                    Layout.fillWidth: true; implicitHeight: acol.implicitHeight + 18; radius: app.th.radius; opacity: 0.55
                    color: "transparent"; border.width: 1; border.color: app.th.line
                    ColumnLayout { id: acol; x: 12; y: 9; width: parent.width - 24; spacing: 2
                        Line { text: "Anywhere"; font.weight: Font.Bold }
                        Line { text: "Coming in a later version. Away from home, use Telegram."; color: app.th.muted; font.pixelSize: app.fs(12) } }
                }
                // plain positioning here: wrapped text in nested layouts makes Qt 6.4 loop
                Item {
                    id: canBox
                    Layout.fillWidth: true; Layout.topMargin: 6
                    implicitHeight: Math.max(canCol.height, cantCol.height)
                    Column {
                        id: canCol; width: (canBox.width - 14) / 2; spacing: 4
                        Lab { text: app.th.up("Your phone can") }
                        Repeater { model: ["Send a request or a voice note", "See answers and running tasks", "Approve mail, invite and setting cards, with your authenticator code", "Decline any card", "Press Stop"]
                                   delegate: Item { width: canCol.width; height: ct.height
                                       Text { text: "✓"; font.pixelSize: app.fs(13); font.weight: Font.Bold; color: app.th.good }
                                       Text { textFormat: Text.PlainText; id: ct; x: 18; width: parent.width - 18; wrapMode: Text.WordWrap; text: modelData; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text } } }
                    }
                    Column {
                        id: cantCol; x: canCol.width + 14; width: canCol.width; spacing: 4
                        Lab { text: app.th.up("Your phone can't") }
                        Repeater { model: ["Approve file, web or command cards: those wait for the computer", "Change permissions", "Turn off the guard or the sandbox", "Approve paying or deleting"]
                                   delegate: Item { width: cantCol.width; height: nt.height
                                       Text { text: "✕"; font.pixelSize: app.fs(13); font.weight: Font.Bold; color: app.th.danger }
                                       Text { textFormat: Text.PlainText; id: nt; x: 18; width: parent.width - 18; wrapMode: Text.WordWrap; text: modelData; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text } } }
                    }
                }
            }
        }
    }
}
