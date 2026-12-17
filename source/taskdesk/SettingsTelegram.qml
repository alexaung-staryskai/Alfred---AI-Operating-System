import QtQuick
import QtQuick.Layouts
import "esc.js" as Esc

// Settings, Telegram (v0.5): the bot key, the linked account, sign-in length and the authenticator app (shared with
// the phone), how much the bot says, and recent activity. Its status depends only on Telegram itself.
// GET /api/telegram, POST /api/telegram {token?, enabled?, signin_hours?, tunnel?, short_answers?},
// POST /api/telegram/link, POST /api/telegram/unlink, POST /api/totp/setup, POST /api/totp/confirm {code}
ColumnLayout {
    id: tg
    spacing: 14
    property var d: ({})
    property var link: null              // {code, expires} while linking
    property bool replacing: false
    property real now: Date.now() / 1000
    readonly property var t: {
        var o = {}, k, a = app.st.telegram || {}
        for (k in a) o[k] = a[k]
        for (k in d) o[k] = d[k]
        return o
    }
    readonly property bool hasKey: t.has_token !== undefined ? !!t.has_token : (t.enabled !== undefined || !!t.linked)
    readonly property int hours: t.signin_hours || 12
    readonly property bool shortAns: t.short_answers !== undefined ? !!t.short_answers : true
    function load() { app.api("GET", "/api/telegram", null, function(o, code) { if (code === 200 && o) tg.d = o }) }
    function post(path, body, done) {
        app.api("POST", path, body, function(o, code) {
            if (code === 200) { if (done) done(o) } else if (code === 404) app.say("This needs a newer Svareon service.")
            tg.load(); app.refresh()
        })
    }
    function fmtCode(c) { c = String(c || ""); return /^\d{6}$/.test(c) ? c.slice(0, 3) + " " + c.slice(3) : c }
    onVisibleChanged: if (visible) load()
    Timer { interval: 5000; running: tg.visible; repeat: true; onTriggered: { tg.now = Date.now() / 1000; tg.load() } }

    component Lab: Text { textFormat: Text.PlainText; font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.DemiBold; font.letterSpacing: app.th.caps ? 1.2 : 0.6; color: app.th.muted }
    component Line: Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
    component Sub: Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }

    GridLayout {
        Layout.fillWidth: true; columns: width > 760 ? 2 : 1; columnSpacing: 14; rowSpacing: 14
        // ---- your bot
        Panel {
            Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.alignment: Qt.AlignTop; stripe: app.th.c1
            ColumnLayout {
                width: parent.width; spacing: 8
                Lab { text: app.th.up("Your bot") }
                RowLayout {
                    Layout.fillWidth: true; spacing: 12
                    ColumnLayout { Layout.fillWidth: true; spacing: 2
                        Line { font.weight: Font.Bold; text: !tg.hasKey ? "Not set up yet" : tg.t.enabled ? "Running on this computer" : "Turned off" }
                        Sub { text: "It calls Telegram from here, so no port is opened. The bot key stays on this computer." } }
                    Switch2 { visible: tg.hasKey; Layout.alignment: Qt.AlignTop; on: !!tg.t.enabled; onToggled: tg.post("/api/telegram", { enabled: !tg.t.enabled }) }
                }
                RowLayout {
                    visible: tg.hasKey && !tg.replacing
                    Layout.fillWidth: true; spacing: 8
                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: "Bot key saved · " + (tg.t.token_hint ? "••••" + String(tg.t.token_hint).replace(/^[…•.]+/, "") : "••••••••")
                           font.family: app.th.mono; font.pixelSize: app.fs(13); color: app.th.text }
                    Btn { small: true; text: "Replace"; onClicked: tg.replacing = true }
                }
                ColumnLayout {
                    visible: !tg.hasKey || tg.replacing
                    Layout.fillWidth: true; spacing: 6
                    Sub { text: "Make a bot with @BotFather in Telegram, then paste the key it gives you here." }
                    RowLayout { Layout.fillWidth: true; spacing: 8
                        Field { id: keyF; Layout.fillWidth: true; placeholder: "Bot key" }
                        Btn { small: true; kind: "primary"; text: "Save"; enabled2: keyF.value.length > 20
                              onClicked: tg.post("/api/telegram", { token: keyF.value, enabled: true }, function() { keyF.value = ""; tg.replacing = false; app.say("Bot key saved.") }) }
                        Btn { visible: tg.replacing; small: true; kind: "ghost"; text: "Cancel"; onClicked: { keyF.value = ""; tg.replacing = false } } }
                }
            }
        }
        // ---- linked account
        Panel {
            Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.alignment: Qt.AlignTop; stripe: app.th.c2
            ColumnLayout {
                width: parent.width; spacing: 8
                Lab { text: app.th.up("Linked account") }
                RowLayout {
                    visible: !!tg.t.linked
                    Layout.fillWidth: true; spacing: 12
                    ColumnLayout { Layout.fillWidth: true; spacing: 2
                        Line { font.weight: Font.Bold; text: tg.t.account || "Your account" }
                        Sub { text: (tg.t.linked_at ? "Linked " + app.when(tg.t.linked_at) + " · " : "") + "messages from any other account are ignored" } }
                    Btn { Layout.alignment: Qt.AlignTop; small: true; text: "Unlink"; onClicked: tg.post("/api/telegram/unlink", {}) }
                }
                ColumnLayout {
                    visible: !tg.t.linked
                    Layout.fillWidth: true; spacing: 6
                    Sub { text: tg.hasKey ? "Send this to your bot in Telegram. It works once and ends in 5 minutes." : "Save a bot key first, then link your account." }
                    Text { visible: !!(tg.link && tg.link.deep_link); Layout.fillWidth: true; wrapMode: Text.WrapAnywhere; textFormat: Text.StyledText
                           text: tg.link && tg.link.deep_link ? "Or open this on your phone: <a href='" + Esc.esc(tg.link.deep_link) + "'>" + Esc.esc(tg.link.deep_link) + "</a>" : ""
                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text
                           onLinkActivated: function(u) { Qt.openUrlExternally(u) } }
                    RowLayout {
                        visible: tg.hasKey; Layout.fillWidth: true; spacing: 10
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: tg.link ? "/link " + tg.fmtCode(tg.link.code) : "/link ··· ···"
                               font.family: app.th.mono; font.pixelSize: 22; font.weight: Font.DemiBold; color: app.th.text }
                        Btn { small: true; text: tg.link ? "New code" : "Get a code"; onClicked: tg.post("/api/telegram/link", {}, function(o) { tg.link = o }) }
                    }
                }
            }
        }
        // ---- sign-in
        Panel {
            Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.alignment: Qt.AlignTop; stripe: app.th.c4
            ColumnLayout {
                width: parent.width; spacing: 8
                Lab { text: app.th.up("Sign-in") }
                Line { text: "How long a sign-in lasts" }
                SegPick { options: [[1, "1 hour"], [12, "12 hours"], [24, "24 hours"]]; value: tg.hours; onPicked: function(v) { tg.post("/api/telegram", { signin_hours: v }) } }
                Sub { text: "After " + (tg.hours === 1 ? "1 hour" : tg.hours + " hours") + ", the bot asks you to sign in again with the 6-digit code from your authenticator app. The bot deletes the code from the chat." }
                Lab { Layout.topMargin: 6; text: app.th.up("Authenticator app") }
                TotpSetup { Layout.fillWidth: true; isSet: !!tg.t.totp; since: tg.t.totp_since || null; onChanged: tg.load() }
                Sub { text: "The same authenticator app works for the phone. In this version it is the only check: fingerprint and face (passkeys) need the Anywhere connection, which comes in a later version." }
            }
        }
        // ---- away from home: Telegram needs nothing more
        Panel {
            Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.alignment: Qt.AlignTop; stripe: app.th.c3
            ColumnLayout {
                width: parent.width; spacing: 8
                Lab { text: app.th.up("Away from home") }
                Line { font.weight: Font.Bold; text: tg.t.enabled && tg.t.linked ? "Works from anywhere" : "Works from anywhere once it's set up" }
                Sub { text: "This computer calls Telegram, so Telegram works when you travel, as long as this computer is on and online. No port is opened and no tunnel is needed." }
            }
        }
        // ---- what Telegram can do
        Panel {
            Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.alignment: Qt.AlignTop; stripe: app.th.c5
            ColumnLayout {
                width: parent.width; spacing: 6
                Lab { text: app.th.up("What Telegram can do") }
                Repeater {
                    model: [[true, "Ask, and get answers"], [true, "Approve mail, invite and setting cards, with your authenticator code"],
                            [true, "Decline any card"], [true, "Stop everything, even when signed out"],
                            [false, "Pay, delete or change permissions: at the computer only"]]
                    delegate: RowLayout { Layout.fillWidth: true; spacing: 8
                        Text { textFormat: Text.PlainText; Layout.alignment: Qt.AlignTop; text: modelData[0] ? "✓" : "✕"; font.pixelSize: app.fs(13); font.weight: Font.Bold; color: modelData[0] ? app.th.good : app.th.danger }
                        Line { text: modelData[1] } }
                }
                Line { Layout.topMargin: 6; text: "How much the bot says" }
                SegPick { options: [[true, "Short summaries"], [false, "Full answers"]]; value: tg.shortAns; onPicked: function(v) { tg.post("/api/telegram", { short_answers: v }) } }
                Sub { text: tg.shortAns ? "Telegram can read bot chats, so answers stay short. Full detail opens on the computer or the phone app."
                                        : "Full answers pass through Telegram and stay in its chat history." }
            }
        }
        // ---- recent activity
        Panel {
            Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.alignment: Qt.AlignTop; stripe: app.th.c1
            ColumnLayout {
                width: parent.width; spacing: 4
                Lab { text: app.th.up("Recent Telegram activity") }
                Sub { visible: !(tg.t.recent || []).length; text: "Nothing yet." }
                Repeater {
                    model: (tg.t.recent || []).slice(0, 6)
                    delegate: RowLayout { Layout.fillWidth: true; spacing: 10
                        Text { textFormat: Text.PlainText; text: typeof modelData.time === "number" ? app.hm(modelData.time) : (modelData.time || ""); font.family: app.th.mono; font.pixelSize: app.fs(13); color: app.th.muted }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: modelData.text || modelData.label || ""; font.family: app.th.font; font.pixelSize: app.fs(13)
                               color: modelData.ok === false || /^ignored/i.test(modelData.text || "") ? app.th.danger : app.th.text } }
                }
            }
        }
    }
}
