// Licensed under the Apache License, Version 2.0.
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// v0.7: one page per connection (Google Workspace, Microsoft 365, Zoom), opened from Tools and connections.
// 1. Sign-in app: Svareon's own (built in, once it ships in /opt/aios/etc/oauth-apps.json) or, under Advanced, your own
//    client ID and secret. The secret goes to the private key file; the AI can't read it and it is never shown again.
// 2. Google: each service connects on its own and asks Google only for its own permissions. Gmail is not here: mail
//    comes through Thunderbird (the Mail page). Microsoft 365 and Zoom: one Connect for the account.
// 3. What the AI may do: read only to start; edits each ask; nothing is ever sent.
// GET /api/connectors; POST /api/connectors/<sid>/client|connect|disconnect, /api/connectors/google/<service>/connect|
// disconnect|cancel, /api/connectors/google/services, /api/connectors/microsoft/sending.
Item {
    id: cs
    property string sid: "google"
    property var row: null
    property bool ownOpen: false              // "Advanced: use my own sign-in app"
    property bool stepsOpen: false
    readonly property bool google: sid === "google"
    readonly property var own: row && row.own ? row.own : ({ client_id: "", has_secret: false })
    readonly property bool builtin: !!(row && row.builtin)
    readonly property bool hasApp: !!(row && row.has_client)
    readonly property bool showOwn: ownOpen || !builtin || own.client_id !== ""
    readonly property var services: row && row.services ? row.services : []
    readonly property var flow: row && row.flow ? row.flow : ({})
    readonly property bool waiting: google ? services.some(function(x) { return x.flow && (x.flow.state === "browser" || x.flow.state === "saving") })
                                           : (flow.state === "browser" || flow.state === "saving")
    readonly property string name: row ? row.name : ({ google: "Google Workspace", microsoft: "Microsoft 365", zoom: "Zoom" })[sid] || ""
    readonly property string brand: ({ google: "Google", microsoft: "Microsoft", zoom: "Zoom" })[sid] || name

    function load() {
        app.api("GET", "/api/connectors", null, function(o, code) {
            if (code !== 200 || !o) return
            cs.take(o.connectors)
        })
    }
    function take(list) {
        for (var i = 0; i < (list || []).length; i++) if (list[i].id === cs.sid) cs.row = list[i]
    }
    onSidChanged: { row = null; ownOpen = false; stepsOpen = false; cidBox.value = ""; secBox.value = ""; if (visible) load() }
    onVisibleChanged: if (visible) { ownOpen = false; stepsOpen = false; load() }
    Timer { interval: cs.waiting ? 1500 : 6000; running: cs.visible; repeat: true; onTriggered: cs.load() }

    function post(path, body, done) {
        app.api("POST", path, body || {}, function(o, code) {
            if (code !== 200) { app.say((o && o.error) || "That didn't work."); cs.load(); return }
            if (o && o.connectors) cs.take(o.connectors)
            if (done) done(o)
            cs.load()
        })
    }
    function saveApp() {
        var id = cidBox.value.trim() || own.client_id
        if (!id) { app.say("Paste the client ID first."); return }
        if (row.needs_secret && !secBox.value.trim() && !own.has_secret) { app.say("Paste the client ID and the secret."); return }
        post("/api/connectors/" + sid + "/client", { client_id: id, client_secret: secBox.value.trim() }, function() {
            cidBox.value = ""; secBox.value = ""
            app.say("Saved. The secret is in the private key file. Now connect " + (cs.google ? "the services you want, one at a time." : "your account."))
        })
    }
    function removeApp() {
        post("/api/connectors/" + sid + "/client", { client_id: "" }, function() {
            app.say("Removed. " + cs.name + " is disconnected until you add a sign-in app again.")
        })
    }
    function connectService(x) {
        post("/api/connectors/google/" + x.id + "/connect", {}, function() { app.say("Sign in on Google's page in Firefox. Google asks only for " + x.name + ".") })
    }
    function disconnectService(x) {
        post("/api/connectors/google/" + x.id + "/disconnect", {}, function(o) {
            app.say(x.name + " disconnected. Its key is deleted" + (o && o.revoked ? ", and Google took back its access." : " from this computer."))
        })
    }
    function levelWords(l) { return l === "edit" ? "Ask to edit" : l === "off" ? "Off" : "Read only" }

    component Note: Text { textFormat: Text.PlainText;
        Layout.fillWidth: true; wrapMode: Text.WordWrap
        font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
    }
    component Head: Text { textFormat: Text.PlainText;
        Layout.fillWidth: true; elide: Text.ElideRight
        font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.Bold; color: app.th.text
    }
    component Name: Text { textFormat: Text.PlainText;
        font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text
    }
    component Tag: Rectangle {
        property string text: ""
        property color ink: app.th.muted
        Layout.alignment: Qt.AlignVCenter | Qt.AlignRight
        implicitHeight: 20; implicitWidth: tgt.implicitWidth + 14; radius: app.th.helm ? 2 : 10
        color: Qt.rgba(ink.r, ink.g, ink.b, 0.14)
        Text { textFormat: Text.PlainText; id: tgt; anchors.centerIn: parent; text: app.th.up(parent.text); font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.Bold
               font.letterSpacing: app.th.caps ? 0.6 : 0; color: parent.ink }
    }
    component Sep: Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: app.th.line }

    ScrollView {
        anchors.fill: parent; anchors.margins: 18; clip: true
        contentWidth: availableWidth
        ColumnLayout {
            width: parent.width; spacing: 12
            RowLayout { Layout.fillWidth: true
                Btn { small: true; kind: "ghost"; text: "‹ Tools and connections"; onClicked: app.page = "tools" }
                Item { Layout.fillWidth: true } }
            PageTitle { title: cs.name; sub: "Sign-in app, account and what the AI may use, all on one page." }
            Note { visible: cs.row === null; text: "Reading the connection…" }

            // ---------------------------------------------------------------- 1. sign-in app
            Panel {
                visible: cs.row !== null
                Layout.fillWidth: true; pad: 14; stripe: app.th.c1
                ColumnLayout {
                    width: parent.width; spacing: 8
                    RowLayout { Layout.fillWidth: true; spacing: 8
                        Head { text: "1. Sign-in app" }
                        Tag { text: !cs.showOwn || (cs.builtin && cs.own.client_id === "") ? (cs.builtin ? "Built in" : "Not set up")
                                    : cs.own.client_id !== "" ? "Your own app" : "Not set up"
                              ink: cs.hasApp ? app.th.good : app.th.amberText } }
                    // Svareon's own sign-in app, when this copy ships one
                    Rectangle {
                        visible: cs.builtin
                        Layout.fillWidth: true; implicitHeight: bl.implicitHeight + 18; radius: app.th.radius
                        color: app.th.soft; border.width: 1; border.color: app.th.line
                        ColumnLayout { id: bl; x: 10; y: 9; width: parent.width - 20; spacing: 2
                            Name { text: "Svareon's own " + cs.brand + " sign-in app" }
                            Note { text: cs.brand + " shows Svareon as the app asking. Your data goes straight from " + cs.brand + " to this computer, never through a Svareon server." } }
                    }
                    Note { visible: !cs.builtin; color: app.th.amberText
                           text: cs.google ? (cs.row && cs.row.builtin_note ? cs.row.builtin_note : "")
                                           : "Svareon's own " + cs.brand + " sign-in app isn't ready yet. Until it is, connect with your own sign-in app below." }
                    RowLayout { visible: cs.builtin; spacing: 8
                        Switch2 { on: cs.showOwn; onToggled: cs.ownOpen = !cs.ownOpen }
                        Text { text: "Advanced: use my own sign-in app"; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text } }
                    ColumnLayout {
                        visible: cs.showOwn
                        Layout.fillWidth: true; spacing: 6
                        Name { visible: !cs.builtin; text: "Advanced: your own sign-in app" }
                        Note { text: cs.google ? "A client ID and secret from your own Google Cloud project, of type Desktop app."
                                     : cs.sid === "microsoft" ? "An app registration from Microsoft Entra, for personal and work accounts."
                                     : "An app from the Zoom App Marketplace, with user-level access." }
                        Text { textFormat: Text.PlainText; text: cs.sid === "microsoft" ? "Application (client) ID" : "Client ID"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text }
                        Field { id: cidBox; Layout.fillWidth: true
                                placeholder: cs.own.client_id !== "" ? cs.own.client_id : cs.google ? "1234567890-abc.apps.googleusercontent.com" : "Client ID" }
                        Text { visible: !!(cs.row && cs.row.needs_secret); text: "Client secret"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text }
                        Field { id: secBox; visible: !!(cs.row && cs.row.needs_secret); Layout.fillWidth: true; echoMode: TextInput.Password
                                placeholder: cs.own.has_secret ? "Saved (type to replace)" : "Client secret" }
                        Note { text: "Redirect address to register: " + (cs.row ? cs.row.redirect : ""); font.family: app.th.mono; color: app.th.text }
                        Note { visible: !!(cs.row && cs.row.needs_secret)
                               text: "The secret is kept in the private key file on this computer. The AI can't read it, and it is never shown again after you save." }
                        RowLayout { spacing: 8
                            Btn { small: true; kind: "primary"; text: cs.own.client_id !== "" ? "Save changes" : "Save"; onClicked: cs.saveApp() }
                            Btn { visible: cs.own.client_id !== ""; small: true; kind: "ghost"; text: "Remove"; onClicked: cs.removeApp() }
                            Btn { small: true; kind: "ghost"; text: cs.stepsOpen ? "Hide the steps" : "How to get these"; onClicked: cs.stepsOpen = !cs.stepsOpen } }
                        Repeater {
                            model: cs.stepsOpen && cs.row ? cs.row.how : []
                            delegate: Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: (index + 1) + ". " + modelData
                                             font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text }
                        }
                        Note { visible: cs.stepsOpen; text: "The full steps are in the Connectors guide (CONNECTORS.md in /opt/aios/docs)." }
                    }
                }
            }

            // ---------------------------------------------------------------- 2. Google: each service on its own
            Panel {
                visible: cs.row !== null && cs.google
                Layout.fillWidth: true; pad: 14; stripe: app.th.c2
                ColumnLayout {
                    width: parent.width; spacing: 8
                    Head { text: "2. Connect each service on its own" }
                    Note { text: "Each Connect opens Google's own page in Firefox and asks only for that service. Disconnect deletes that service's key on this computer." }
                    // Gmail: through Thunderbird now
                    Sep {}
                    RowLayout { Layout.fillWidth: true; spacing: 10
                        LineIcon { width: 20; height: 20; name: "mailbox"; ink: app.th.muted }
                        ColumnLayout { Layout.fillWidth: true; spacing: 1
                            Name { text: "Gmail" }
                            Note { text: "Comes through Thunderbird now, with your other mail accounts. The AI reads and drafts there; you press Send." } }
                        Btn { small: true; text: "Mail page"; onClicked: app.page = "mail" } }
                    Repeater {
                        model: cs.services
                        delegate: ColumnLayout {
                            id: sv
                            readonly property var g: modelData
                            readonly property string fs: g.flow && g.flow.state ? g.flow.state : ""
                            Layout.fillWidth: true; spacing: 4
                            Text { visible: index > 0 && !g.first && cs.services[index - 1].first; Layout.fillWidth: true; Layout.topMargin: 6
                                   text: "More Google services, connected the same way"; font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.Bold; color: app.th.muted }
                            Sep {}
                            RowLayout { Layout.fillWidth: true; spacing: 10
                                ColumnLayout { Layout.fillWidth: true; spacing: 1
                                    RowLayout { spacing: 8
                                        Name { text: sv.g.name }
                                        Tag { visible: sv.g.connected; text: cs.levelWords(sv.g.level); ink: sv.g.level === "edit" ? app.th.primary : app.th.good } }
                                    Note { text: sv.g.connected ? "Connected" + (sv.g.account ? " as " + sv.g.account : "") + ". " + sv.g.what + "."
                                                 : sv.fs === "browser" ? "Sign in on Google's page in Firefox, then press Allow."
                                                 : sv.fs === "saving" ? "Google sent the key back. Saving it…"
                                                 : sv.fs === "failed" ? (sv.g.flow.error || "The sign-in didn't finish.")
                                                 : sv.g.what + ". Google is asked only to: " + sv.g.scope.toLowerCase() + "."
                                           color: sv.fs === "failed" && !sv.g.connected ? app.th.amberText : app.th.muted } }
                                Btn { visible: sv.fs === "browser" && !sv.g.connected; small: true; kind: "ghost"; text: "Cancel"
                                      onClicked: cs.post("/api/connectors/google/" + sv.g.id + "/cancel", {}) }
                                Btn { visible: !sv.g.connected; small: true; kind: "primary"; enabled2: cs.hasApp
                                      text: sv.fs === "browser" ? "Open again" : "Connect"; onClicked: cs.connectService(sv.g) }
                                Btn { visible: sv.g.connected; small: true; text: "Disconnect"; onClicked: cs.disconnectService(sv.g) } }
                            // what the AI may do with it: read only, or ask to edit (each change asks)
                            RowLayout { visible: sv.g.connected && sv.g.levels.indexOf("edit") >= 0; Layout.fillWidth: true; spacing: 8
                                Note { text: "What the AI may do" }
                                SegPick { small: true; value: sv.g.level === "off" ? "read" : sv.g.level
                                          options: [["read", "Read only"], ["edit", "Ask to edit"]]
                                          tones: ({ read: app.th.good, edit: app.th.primary })
                                          onPicked: function(v) {
                                              var b = {}; b[sv.g.id] = v
                                              cs.post("/api/connectors/google/services", { services: b }, function() {
                                                  app.say(sv.g.name + ": " + cs.levelWords(v) + (v === "edit" ? ". Press Connect again so Google can ask you once; each change still asks you." : "."))
                                              })
                                          } } }
                            RowLayout { visible: sv.g.connected && sv.g.needs_connect; Layout.fillWidth: true; spacing: 8
                                Note { color: app.th.amberText; text: "Ask to edit is on, but Google hasn't allowed edits yet. Press Connect again so Google can ask you once." }
                                Btn { small: true; kind: "primary"; text: "Connect again"; onClicked: cs.connectService(sv.g) } }
                        }
                    }
                    Sep {}
                    Note { text: "Read only to start. With Ask to edit, every change shows you a card first. Nothing is ever sent: mail drafts open in Thunderbird." }
                }
            }

            // ---------------------------------------------------------------- 2. Microsoft 365 / Zoom: the account
            Panel {
                visible: cs.row !== null && !cs.google
                Layout.fillWidth: true; pad: 14; stripe: app.th.c2
                ColumnLayout {
                    width: parent.width; spacing: 8
                    RowLayout { Layout.fillWidth: true; spacing: 8
                        Head { text: "2. Connect your account" }
                        Tag { text: cs.row && cs.row.connected ? "Connected" : cs.flow.state === "browser" ? "Signing in" : "Not connected"
                              ink: cs.row && cs.row.connected ? app.th.good : app.th.muted } }
                    Note { text: cs.row && cs.row.connected ? "Connected as " + cs.row.account + ". The key renews itself and is kept in a private file on this computer."
                                 : cs.flow.state === "browser" ? "Sign in on " + cs.brand + "'s page in Firefox, then press Allow."
                                 : cs.flow.state === "failed" ? (cs.flow.error || "The sign-in didn't finish.")
                                 : cs.hasApp ? "Opens " + cs.brand + "'s own page in Firefox. Sign in there and press Allow. The key comes back to this computer by itself; Svareon never sees your password."
                                 : "Add a sign-in app above first." }
                    RowLayout { spacing: 8
                        Btn { visible: !(cs.row && cs.row.connected); small: true; kind: "primary"; enabled2: cs.hasApp
                              text: cs.flow.state === "browser" ? "Open the page again" : "Connect with " + cs.brand
                              onClicked: cs.post("/api/connectors/" + cs.sid + "/connect", {}, function() { app.say("Sign in on the page that opened in Firefox.") }) }
                        Btn { visible: !!(cs.row && cs.row.connected); small: true; text: "Disconnect"
                              onClicked: cs.post("/api/connectors/" + cs.sid + "/disconnect", {}, function(o) {
                                  app.say(o && o.revoked ? "Disconnected. The key is deleted and " + cs.brand + " took back its access." : "Disconnected. The key is deleted from this computer.") }) } }
                }
            }

            // ---------------------------------------------------------------- 3. what the AI may do (Microsoft 365 / Zoom)
            Panel {
                visible: cs.row !== null && !cs.google
                Layout.fillWidth: true; pad: 14; stripe: app.th.c4
                ColumnLayout {
                    width: parent.width; spacing: 8
                    Head { text: "3. What the AI may do" }
                    Repeater {
                        model: cs.row && cs.row.parts ? cs.row.parts : []
                        delegate: RowLayout { Layout.fillWidth: true; spacing: 10
                            ColumnLayout { Layout.fillWidth: true; spacing: 1
                                Name { text: modelData.name }
                                Note { text: modelData.what } }
                            Tag { text: modelData.level; ink: app.th.good } }
                    }
                    RowLayout { visible: cs.sid === "microsoft"; Layout.fillWidth: true; spacing: 10
                        Switch2 { on: !!(cs.row && cs.row.allow_calendar)
                                  onToggled: cs.post("/api/connectors/microsoft/sending", { allow_calendar: !cs.row.allow_calendar }, function(o) {
                                      app.say(cs.row.allow_calendar ? (cs.row.connected ? "Press Connect again so Microsoft can ask you to allow it." : "On. It takes effect when you connect.") : "Off.") }) }
                        ColumnLayout { Layout.fillWidth: true; spacing: 0
                            Name { text: "Allow answering invites" }
                            Note { text: cs.row && cs.row.allow_calendar && cs.row.connected && !cs.row.can_calendar ? "On, but Microsoft 365 was connected before. Press Connect again to allow it."
                                         : "Starts off. An answer goes only after you press it on the card."
                                   color: cs.row && cs.row.allow_calendar && cs.row.connected && !cs.row.can_calendar ? app.th.amberText : app.th.muted } } }
                    RowLayout { visible: cs.sid === "microsoft"; Layout.fillWidth: true; spacing: 10
                        ColumnLayout { Layout.fillWidth: true; spacing: 1
                            Name { text: "Outlook mail" }
                            Note { text: "Comes through Thunderbird now. Add your Microsoft account in Thunderbird; the AI never sends." } }
                        Btn { small: true; text: "Mail page"; onClicked: app.page = "mail" } }
                    Note { visible: cs.sid === "zoom"; text: "Zoom stays read only." }
                }
            }
            Note { visible: cs.row !== null
                   text: "Everything runs on this computer. With a cloud model switched on, what the AI reads here goes to that provider, unless your policies keep it on this computer. Only you can change this page: the AI can't connect, disconnect or change a connection." }
        }
    }
}
