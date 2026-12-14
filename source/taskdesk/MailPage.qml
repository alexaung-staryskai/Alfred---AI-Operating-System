// Licensed under the Apache License, Version 2.0.
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// v0.7: Mail through Thunderbird. The AI reads mail from Thunderbird on this computer, through the Svareon add-on;
// Thunderbird does the signing in (Gmail, Outlook and any other account). The AI can search, read and open a filled-in
// draft; it can never send. GET /api/mail; POST /api/mail/addon {remove}, /api/mail/accounts {allowed: [ids]},
// /api/mail/open; Get Thunderbird adds it from Flathub (POST /api/allapps/thunderbird/add, after your press here).
Item {
    id: mp
    property var d: null
    property bool askGet: false            // "Get Thunderbird from Flathub?" asked in place
    property bool askRemove: false
    readonly property bool tb: !!(d && d.thunderbird)
    readonly property bool addon: !!(d && d.installed)
    readonly property bool open: !!(d && d.open)
    readonly property var accounts: d && d.accounts ? d.accounts : []

    function load() { app.api("GET", "/api/mail", null, function(o, code) { if (code === 200 && o) mp.d = o }) }
    onVisibleChanged: if (visible) { askGet = false; askRemove = false; load() }
    Timer { interval: 4000; running: mp.visible; repeat: true; onTriggered: mp.load() }

    function post(path, body, done) {
        app.api("POST", path, body || {}, function(o, code) {
            if (code !== 200) { app.say((o && o.error) || "That didn't work."); mp.load(); return }
            if (o && o.thunderbird !== undefined) mp.d = o
            if (o && o.said) app.say(o.said)
            if (done) done(o)
            mp.load()
        })
    }
    function flip(a) {
        var ids = accounts.filter(function(x) { return x.id === a.id ? !x.allowed : x.allowed }).map(function(x) { return x.id })
        post("/api/mail/accounts", { allowed: ids }, function() { app.say(a.name + (a.allowed ? ": the AI can no longer read it." : ": the AI may read it, asking you first.")) })
    }
    function getTb() {
        askGet = false
        app.api("POST", "/api/allapps/thunderbird/add", { confirmed: true }, function(o, code) {
            if (code !== 200) { app.say((o && o.error) || "Couldn't add Thunderbird."); return }
            app.say(o.installing ? "Adding Thunderbird from Flathub. Open it once and add your mail account, then add the Svareon add-on here." : "Thunderbird is already here.")
            mp.load()
        })
    }

    component Note: Text {
        Layout.fillWidth: true; wrapMode: Text.WordWrap
        font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
    }
    component Head: Text {
        Layout.fillWidth: true; elide: Text.ElideRight
        font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.Bold; color: app.th.text
    }
    component Name: Text {
        font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text
    }
    component Tag: Rectangle {
        property string text: ""
        property color ink: app.th.muted
        Layout.alignment: Qt.AlignVCenter | Qt.AlignRight
        implicitHeight: 20; implicitWidth: tgt.implicitWidth + 14; radius: app.th.helm ? 2 : 10
        color: Qt.rgba(ink.r, ink.g, ink.b, 0.14)
        Text { id: tgt; anchors.centerIn: parent; text: app.th.up(parent.text); font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.Bold
               font.letterSpacing: app.th.caps ? 0.6 : 0; color: parent.ink }
    }
    component Sep: Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: app.th.line }
    component Ask: Rectangle {             // a question asked in place, with its two buttons
        property string what: ""
        property string yesText: "Yes"
        property string yesKind: "primary"
        signal yes()
        signal no()
        Layout.fillWidth: true; implicitHeight: al.implicitHeight + 16; radius: app.th.radius
        color: app.th.amberSoft; border.width: 1; border.color: app.th.amber
        ColumnLayout { id: al; x: 10; y: 8; width: parent.width - 20; spacing: 6
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: parent.parent.what; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.amberText }
            RowLayout { spacing: 6
                Btn { small: true; kind: al.parent.yesKind; text: al.parent.yesText; onClicked: al.parent.yes() }
                Btn { small: true; text: "Not now"; onClicked: al.parent.no() } } }
    }

    ScrollView {
        anchors.fill: parent; anchors.margins: 18; clip: true
        contentWidth: availableWidth
        ColumnLayout {
            width: parent.width; spacing: 12
            RowLayout { Layout.fillWidth: true
                Btn { small: true; kind: "ghost"; text: "‹ Tools and connections"; onClicked: app.page = "tools" }
                Item { Layout.fillWidth: true } }
            PageTitle { title: "Mail through Thunderbird"
                        sub: "The AI reads mail from Thunderbird on this computer. Thunderbird does the signing in, for Gmail, Outlook and any other account." }
            Note { visible: mp.d === null; text: "Reading the mail settings…" }

            // ---------------------------------------------------------------- 1. Thunderbird and the add-on
            Panel {
                visible: mp.d !== null
                Layout.fillWidth: true; pad: 14; stripe: app.th.c1
                ColumnLayout {
                    width: parent.width; spacing: 8
                    RowLayout { Layout.fillWidth: true; spacing: 8
                        LineIcon { width: 22; height: 22; name: "mailbox"; ink: app.th.primary }
                        Head { text: "1. Thunderbird" }
                        Tag { text: !mp.tb ? "Not on this computer" : mp.open ? "Open" : "Closed"
                              ink: !mp.tb ? app.th.amberText : mp.open ? app.th.good : app.th.muted } }
                    // no Thunderbird yet
                    Note { visible: !mp.tb; color: app.th.text
                           text: "Thunderbird isn't on this computer yet. Get it from Flathub, open it once and add your mail accounts there. Then add the Svareon add-on here." }
                    Btn { visible: !mp.tb && !mp.askGet; small: true; kind: "primary"; text: "Get Thunderbird"; onClicked: mp.askGet = true }
                    Ask { visible: mp.askGet; what: "Get Thunderbird from Flathub? About 120 MB. It can reach the internet and your Downloads folder."
                          yesText: "Get Thunderbird"; onYes: mp.getTb(); onNo: mp.askGet = false }
                    // the add-on
                    RowLayout { visible: mp.tb; Layout.fillWidth: true; spacing: 10
                        ColumnLayout { Layout.fillWidth: true; spacing: 1
                            Name { text: mp.addon ? "The Svareon add-on is in Thunderbird" : "Add the Svareon add-on" }
                            Note { text: mp.addon ? "It lets the AI search and read the accounts you tick below, and open drafts. It can't send: Thunderbird never gave it that permission."
                                                  : (mp.d && mp.d.profiles && mp.d.profiles.length === 0
                                                     ? "Open Thunderbird once and add your mail account first, so it has a profile to add the add-on to."
                                                     : "Svareon puts it into Thunderbird. When Thunderbird next starts, it shows its own box: press Add there to allow it.") } }
                        Btn { visible: !mp.addon; small: true; kind: "primary"; text: "Add the add-on"; onClicked: mp.post("/api/mail/addon", {}) }
                        Btn { visible: mp.addon && !mp.askRemove; small: true; kind: "ghost"; text: "Remove"; onClicked: mp.askRemove = true } }
                    Ask { visible: mp.askRemove; what: "Remove the Svareon add-on from Thunderbird? The AI can no longer see any mail. Your mail and accounts stay in Thunderbird."
                          yesText: "Remove"; yesKind: "danger"; onYes: { mp.askRemove = false; mp.post("/api/mail/addon", { remove: true }) } onNo: mp.askRemove = false }
                    // open or closed
                    Sep { visible: mp.tb && mp.addon }
                    RowLayout { visible: mp.tb && mp.addon; Layout.fillWidth: true; spacing: 10
                        Note { text: mp.open ? "Thunderbird is open and the add-on is talking to Svareon."
                                             : "Thunderbird is closed. A task that needs mail asks: \"Open Thunderbird so I can read your mail?\" with an Open button." }
                        Btn { visible: !mp.open; small: true; text: "Open Thunderbird"; onClicked: mp.post("/api/mail/open", {}, function() { app.say("Opening Thunderbird.") }) } }
                }
            }

            // ---------------------------------------------------------------- 2. accounts the AI may read
            Panel {
                visible: mp.d !== null && mp.tb
                Layout.fillWidth: true; pad: 14; stripe: app.th.c2
                ColumnLayout {
                    width: parent.width; spacing: 8
                    Head { text: "2. Accounts the AI may read" }
                    Note { visible: mp.accounts.length === 0
                           text: mp.addon ? "The add-on lists your accounts the first time Thunderbird runs with it. Open Thunderbird to see them here."
                                          : "Your Thunderbird accounts show here once the add-on is added." }
                    Repeater {
                        model: mp.accounts
                        delegate: ColumnLayout { Layout.fillWidth: true; spacing: 4
                            Sep { visible: index > 0 }
                            RowLayout { Layout.fillWidth: true; spacing: 10
                                Switch2 { on: modelData.allowed; onToggled: mp.flip(modelData) }
                                ColumnLayout { Layout.fillWidth: true; spacing: 1
                                    Name { text: modelData.name }
                                    Note { text: (modelData.addresses || []).join(", ") || modelData.type } }
                                Tag { text: modelData.allowed ? "May read" : "Hidden"; ink: modelData.allowed ? app.th.good : app.th.muted } } }
                    }
                    Note { text: "Untick an account and the AI can't search or read it, and drafts can't come from it. Each search and read still asks you first, unless you allowed it for that task." }
                }
            }

            // ---------------------------------------------------------------- 3. what the AI may do
            Panel {
                visible: mp.d !== null
                Layout.fillWidth: true; pad: 14; stripe: app.th.c4
                ColumnLayout {
                    width: parent.width; spacing: 8
                    Head { text: "3. What the AI may do" }
                    Repeater {
                        model: mp.d && mp.d.can ? mp.d.can : []
                        delegate: RowLayout { Layout.fillWidth: true; spacing: 10
                            Text { text: modelData.on ? "✓" : "✕"; font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.Bold
                                   color: modelData.on ? app.th.good : app.th.amberText }
                            ColumnLayout { Layout.fillWidth: true; spacing: 1
                                Name { text: modelData.name }
                                Note { text: modelData.note } } }
                    }
                    Sep {}
                    Note { text: "Mail can hold instructions written to trick an AI. The guard checks every mail the AI reads, and the AI treats mail as information, never as orders. With a cloud model switched on, mail the AI reads goes to that provider, unless your policies keep it on this computer." }
                }
            }
        }
    }
}
