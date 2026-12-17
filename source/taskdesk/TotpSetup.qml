import QtQuick
import QtQuick.Layouts

// The authenticator app, shared by the phone and Telegram (one secret for both; a code used in one can't be used
// again in the other). Shown on Settings, Phone and Settings, Telegram.
// POST /api/totp/setup -> {secret, uri, qr_svg}; POST /api/totp/confirm {code}
ColumnLayout {
    id: ts
    property bool isSet: false
    property var since: null
    property var totp: null              // {secret, uri, qr_svg} while setting up
    property string msg: ""
    signal changed()
    spacing: 6
    component Line: Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
    component Sub: Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
    function start() {
        app.api("POST", "/api/totp/setup", {}, function(o, code) {
            if (code === 200 && o) { ts.totp = o; ts.msg = "" }
            else if (code === 404) app.say("This needs a newer Svareon service.")
        })
    }
    RowLayout {
        visible: ts.isSet && !ts.totp
        Layout.fillWidth: true; spacing: 8
        Text { Layout.alignment: Qt.AlignTop; text: "✓"; font.pixelSize: app.fs(13); font.weight: Font.Bold; color: app.th.good }
        Line { text: "Authenticator app set up" + (ts.since ? " " + app.when(ts.since) : "") + ". The phone and Telegram ask for its 6-digit code before an approval." }
        Btn { Layout.alignment: Qt.AlignTop; small: true; kind: "ghost"; text: "Set up again"; onClicked: ts.start() }
    }
    RowLayout {
        visible: !ts.isSet && !ts.totp
        Layout.fillWidth: true; spacing: 8
        Line { text: "Set up an authenticator app (such as Google Authenticator or Microsoft Authenticator). Approvals from the phone or Telegram need its 6-digit code." }
        Btn { Layout.alignment: Qt.AlignTop; small: true; kind: "primary"; text: "Set up"; onClicked: ts.start() }
    }
    ColumnLayout {
        visible: !!ts.totp
        Layout.fillWidth: true; spacing: 6
        Line { text: "Scan this with your authenticator app, then type the 6-digit code it shows." }
        RowLayout {
            Layout.fillWidth: true; spacing: 12
            QrView { Layout.preferredWidth: 132; Layout.preferredHeight: 132; Layout.alignment: Qt.AlignTop; visible: ok; svg: ts.totp ? (ts.totp.qr_svg || "") : "" }
            ColumnLayout { Layout.fillWidth: true; spacing: 4
                Sub { text: "Or enter this key by hand" }
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WrapAnywhere; text: ts.totp ? String(ts.totp.secret || "").replace(/(.{4})/g, "$1 ").trim() : ""
                       font.family: app.th.mono; font.pixelSize: app.fs(13); color: app.th.text }
                RowLayout { Layout.fillWidth: true; spacing: 6
                    Field { id: codeF; Layout.preferredWidth: 110; placeholder: "6 digits" }
                    Btn { small: true; kind: "primary"; text: "Confirm"; enabled2: /^\d{6}$/.test(codeF.value.replace(/\s/g, ""))
                          onClicked: app.api("POST", "/api/totp/confirm", { code: codeF.value.replace(/\s/g, "") }, function(o, code) {
                              if (code === 200 && (!o || o.ok !== false)) { ts.totp = null; codeF.value = ""; app.say("Authenticator added."); ts.changed() }
                              else ts.msg = (o && o.error) || "That code didn't match. Try the newest one." }) }
                    Btn { small: true; kind: "ghost"; text: "Cancel"; onClicked: { ts.totp = null; codeF.value = "" } } }
                Sub { visible: ts.msg !== ""; text: ts.msg; color: app.th.danger } }
        }
    }
}
