import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Connect with Google (v0.6): one button opens Google's own sign-in page in Firefox and the key comes back by itself.
// Each Google service has a level: Read only (Gmail: read and draft), Ask to edit (each change asks), or Off.
// Sending an email always asks, one OK per email. GET /api/connectors (the google row);
// POST /api/connectors/google/services {services: {id: level}}, /connect, /cancel, /disconnect.
Item {
    id: gg
    property var row: null
    property bool picking: false              // step 1: pick what the AI can use, before the browser opens
    property var pick: ({})                   // service -> level while picking
    readonly property var flow: row && row.flow ? row.flow : ({})
    readonly property bool connected: !!(row && row.connected)
    readonly property bool hasClient: !!(row && row.has_client)
    readonly property var services: row && row.services ? row.services : []
    readonly property int step: picking ? 1 : (flow.state === "browser" || flow.state === "saving" || flow.state === "failed") ? 2 : connected ? 3 : 0

    function load() {
        app.api("GET", "/api/connectors", null, function(o, code) {
            if (code !== 200 || !o) return
            var was = gg.flow.state
            for (var i = 0; i < o.connectors.length; i++) if (o.connectors[i].id === "google") gg.row = o.connectors[i]
            if (was !== "done" && gg.flow.state === "done") app.say("Google connected. The AI can read, and write email drafts.")
        })
    }
    Timer { interval: (gg.flow.state === "browser" || gg.flow.state === "saving") ? 1500 : 6000; running: gg.visible; repeat: true; triggeredOnStart: true; onTriggered: gg.load() }
    onVisibleChanged: if (visible) { picking = false; load() }

    function levelWords(sv, l) { return l === "read" ? (sv.id === "gmail" ? "Read, draft" : "Read only") : l === "look" ? "Read only" : l === "edit" ? "Ask to edit" : "Off" }
    function levelOf(sv) { return picking && pick[sv.id] !== undefined ? pick[sv.id] : sv.level }
    function setLevel(sv, l) {
        if (picking) { var p = Object.assign({}, pick); p[sv.id] = l; pick = p; return }
        var b = {}; b[sv.id] = l
        app.api("POST", "/api/connectors/google/services", { services: b }, function(o, code) {
            if (code !== 200) { app.say((o && o.error) || "That didn't work."); return }
            for (var i = 0; i < o.connectors.length; i++) if (o.connectors[i].id === "google") gg.row = o.connectors[i]
            app.say(sv.name + ": " + gg.levelWords(sv, l) + (gg.row.missing && gg.row.missing.indexOf(sv.id) >= 0 ? ". Press Connect again so Google can ask you." : "."))
        })
    }
    function startPick() {
        var p = {}; for (var i = 0; i < services.length; i++) p[services[i].id] = services[i].level
        pick = p; picking = true
    }
    function goBrowser() {
        app.api("POST", "/api/connectors/google/services", { services: pick }, function(o, code) {
            if (code !== 200) { app.say((o && o.error) || "Pick at least one service."); return }
            app.api("POST", "/api/connectors/google/connect", {}, function(o2, code2) {
                if (code2 !== 200) { app.say((o2 && o2.error) || "Couldn't start the sign-in."); return }
                gg.picking = false; gg.load()
            })
        })
    }
    readonly property int pickCount: { var n = 0; for (var k in pick) if (pick[k] !== "off") n++; return n }

    ScrollView {
        anchors.fill: parent; anchors.margins: 18; clip: true
        contentWidth: availableWidth
        ColumnLayout {
            width: parent.width; spacing: 12
            RowLayout { Layout.fillWidth: true
                Btn { small: true; kind: "ghost"; text: "‹ Tools and connections"; onClicked: app.page = "tools" }
                Item { Layout.fillWidth: true } }
            PageTitle { title: "Google Workspace"
                        sub: "Gmail, Calendar, Drive, Docs, Sheets, Slides and Contacts. The AI starts read only, plus email drafts. Sending an email asks you every time." }

            // ---- the hero
            Panel {
                Layout.fillWidth: true; pad: 16; stripe: gg.connected ? app.th.good : app.th.c1
                ColumnLayout {
                    width: parent.width; spacing: 8
                    RowLayout { Layout.fillWidth: true; spacing: 10
                        LineIcon { width: 26; height: 26; name: "mail"; ink: app.th.primary }
                        Text { text: "Google Workspace"; font.family: app.th.font; font.pixelSize: app.fs(17); font.weight: Font.Bold; color: app.th.text }
                        Rectangle { implicitHeight: 20; implicitWidth: gpill.implicitWidth + 14; radius: app.th.helm ? 2 : 10
                            color: gg.connected ? Qt.rgba(app.th.good.r, app.th.good.g, app.th.good.b, 0.15) : app.th.soft
                            Text { id: gpill; anchors.centerIn: parent; font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.Bold
                                   text: gg.connected ? "Connected" : gg.step === 2 ? "Signing in" : "Not connected"; color: gg.connected ? app.th.good : app.th.muted } }
                        Item { Layout.fillWidth: true } }
                    Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted
                           text: gg.connected ? "Signed in as " + gg.row.account + ". The key is kept in a private file on this computer that only you can read (not encrypted), and it renews itself."
                               : "Press Connect with Google. Firefox opens Google's own page; sign in there and press Allow. The key comes back to this computer by itself. Agent-OS never sees your password." }
                    Text { visible: !gg.hasClient && gg.row !== null; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.amberText
                           text: "This copy of Agent-OS has no Google sign-in app yet. Until it does, add your own client ID under Settings > Privacy and connectors. The steps are in the Connectors guide." }
                    RowLayout { spacing: 8
                        Btn { visible: !gg.connected && !gg.picking && gg.step !== 2; kind: "primary"; text: "Connect with Google"; enabled2: gg.hasClient; onClicked: gg.startPick() }
                        Btn { visible: !gg.hasClient && gg.row !== null && !gg.connected; small: true; text: "Add a client ID…"; onClicked: app.openSettings("privacy") }
                        Btn { visible: gg.connected && gg.row.missing && gg.row.missing.length > 0; kind: "primary"; small: true; text: "Connect again"
                              onClicked: app.api("POST", "/api/connectors/google/connect", {}, function(o, code) { app.say(code === 200 ? "Sign in on the page that opened in Firefox." : ((o && o.error) || "Couldn't start.")); gg.load() }) }
                    }
                }
            }

            // ---- the three steps (while connecting)
            Panel {
                visible: gg.step === 1 || gg.step === 2 || (!gg.connected && gg.row !== null)
                Layout.fillWidth: true; pad: 14; stripe: app.th.c2
                RowLayout {
                    width: parent.width; spacing: 14
                    Repeater {
                        model: [["1", "Pick what the AI can use", "Switch off anything you want to keep to yourself."],
                                ["2", "Sign in with Google", "Firefox opens Google's own page. Sign in, then press Allow. Google's page says email can be sent, but here every send asks you first."],
                                ["3", "Done", "The key comes back by itself. The AI starts read only, plus email drafts."]]
                        delegate: RowLayout {
                            readonly property bool now: gg.step === index + 1
                            readonly property bool past: gg.step > index + 1
                            Layout.fillWidth: true; Layout.preferredWidth: 10; spacing: 8
                            Rectangle { Layout.alignment: Qt.AlignTop; implicitWidth: 24; implicitHeight: 24; radius: 12
                                color: parent.past ? app.th.good : parent.now ? app.th.primary : app.th.soft
                                Text { anchors.centerIn: parent; text: parent.parent.past ? "✓" : modelData[0]; font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.Bold
                                       color: parent.parent.past || parent.parent.now ? app.th.inkAccent : app.th.muted } }
                            ColumnLayout { Layout.fillWidth: true; spacing: 1
                                Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: modelData[1]; font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
                                Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: modelData[2]; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted } }
                        }
                    }
                }
            }
            // step 2: waiting for the browser
            Panel {
                visible: gg.step === 2
                Layout.fillWidth: true; pad: 14; stripe: gg.flow.state === "failed" ? app.th.amber : app.th.primary
                ColumnLayout {
                    width: parent.width; spacing: 8
                    Text { text: "Step 2 of 3 · Sign in with Google"; font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.Bold; color: app.th.text }
                    Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13)
                           color: gg.flow.state === "failed" ? app.th.amberText : app.th.muted
                           text: gg.flow.state === "failed" ? (gg.flow.error || "The sign-in didn't finish.")
                               : gg.flow.state === "saving" ? "Google sent the key back. Saving it…"
                               : "Firefox opened Google's sign-in page. Sign in there, then press Allow. Agent-OS never sees your password." }
                    Repeater {
                        model: [["Sign in to your Google account", "browser"], ["Press Allow for Agent-OS", "browser"],
                                ["Google sends the key back to this computer", "saving"], ["Key saved", "done"]]
                        delegate: RowLayout { spacing: 8
                            readonly property int at: ["browser", "saving", "done"].indexOf(gg.flow.state)
                            readonly property int mine: ["browser", "saving", "done"].indexOf(modelData[1])
                            Text { text: parent.at > parent.mine ? "✓" : parent.at === parent.mine ? "•" : "○"; font.family: app.th.font; font.pixelSize: app.fs(13)
                                   color: parent.at > parent.mine ? app.th.good : parent.at === parent.mine ? app.th.primary : app.th.muted }
                            Text { text: modelData[0]; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text } }
                    }
                    RowLayout { spacing: 8
                        Btn { small: true; text: "Open the page again"; onClicked: app.api("POST", "/api/connectors/google/connect", {}, function(o, code) { if (code !== 200) app.say((o && o.error) || "Couldn't start."); gg.load() }) }
                        Btn { small: true; kind: "ghost"; text: "Cancel"; onClicked: app.api("POST", "/api/connectors/google/cancel", {}, function() { gg.load() }) } }
                }
            }

            // ---- what the AI can reach
            Panel {
                visible: gg.row !== null
                Layout.fillWidth: true; pad: 14; stripe: app.th.c4
                ColumnLayout {
                    width: parent.width; spacing: 8
                    Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.Bold; color: app.th.text
                           text: gg.picking ? "Step 1 of 3 · Pick what the AI can use" : "What the AI can use" }
                    Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
                           text: gg.picking ? "Google asks only for these, so you can switch off anything you'd rather keep to yourself."
                                            : "Ask to edit means every change shows you a card first. Gmail and Calendar invites never send by themselves. With a cloud model switched on, what the AI reads here is sent to that provider; the local model keeps it on this computer." }
                    Repeater {
                        model: gg.services
                        delegate: ColumnLayout {
                            Layout.fillWidth: true; spacing: 3
                            Rectangle { Layout.fillWidth: true; height: 1; color: app.th.line; visible: index > 0 }
                            RowLayout { Layout.fillWidth: true; spacing: 10
                                ColumnLayout { Layout.fillWidth: true; spacing: 1
                                    Text { text: modelData.name; font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
                                    Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: modelData.what; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted } }
                                SegPick { small: true; value: gg.levelOf(modelData)
                                          options: modelData.levels.map(function(l) { return [l, gg.levelWords(modelData, l)] })
                                          tones: ({ read: app.th.good, edit: app.th.primary, off: app.th.muted })
                                          onPicked: function(v) { gg.setLevel(modelData, v) } }
                            }
                            Text { visible: !gg.picking && gg.connected && modelData.needs_connect && modelData.level !== "off"; Layout.fillWidth: true; wrapMode: Text.WordWrap
                                   text: "Press Connect again so Google can ask you to allow this."; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.amberText }
                        }
                    }
                    Text { visible: gg.picking; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text
                           text: "To start, the AI can only read, and write email drafts. Sending an email asks you every time. You can let it edit a service later." }
                    RowLayout { visible: gg.picking; Layout.fillWidth: true; spacing: 8
                        Text { Layout.fillWidth: true; text: gg.pickCount + " of " + gg.services.length + " services"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                        Btn { small: true; kind: "ghost"; text: "Cancel"; onClicked: gg.picking = false }
                        Btn { small: true; kind: "primary"; text: "Continue in browser"; enabled2: gg.pickCount > 0; onClicked: gg.goBrowser() } }
                    Rectangle { visible: gg.connected && !gg.picking; Layout.fillWidth: true; height: 1; color: app.th.line }
                    RowLayout { visible: gg.connected && !gg.picking; spacing: 8
                        Btn { small: true; text: "What it did"; onClicked: app.page = "actions" }
                        Btn { small: true; kind: "ghost"; text: "Disconnect"
                              onClicked: app.api("POST", "/api/connectors/google/disconnect", {}, function(o, code) {
                                  app.say(code === 200 ? (o && o.revoked ? "Disconnected. The key is deleted and Google took back its access." : "Disconnected. The key is deleted from this computer.") : ((o && o.error) || "That didn't work."))
                                  gg.load() }) } }
                }
            }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
                   text: "Everything runs on this computer. Mail and files go straight from Google to here; nothing goes through an Agent-OS server." }
        }
    }
}
