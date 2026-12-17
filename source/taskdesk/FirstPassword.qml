import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// v0.8 (idea 1): the first start of an installed computer, or one upgraded from 0.7 that still has the old public
// password. Svareon asks you to choose the computer password that the system's password box asks for before anything
// changes your system prompt, profile, policies or permissions. The desk sends it once to POST /api/account/password,
// which hands it to /opt/aios/bin/aios-set-password on standard input; nothing keeps a copy, and the AI never sees it.
// Not shown on the live USB: there the account gets a random password at every start (aios-live-setup).
// Licensed under the Apache License, Version 2.0.
Panel {
    id: fp
    property string err: ""
    property bool busy: false
    property int minLen: 8
    signal saved()
    glow: true
    pad: app.height < 700 ? 18 : 26
    function fill(a, b) { pw1.text = a; pw2.text = b }      // tests: the snapshot hook types a sample password
    // 0 nothing, 1 too short, 2 weak, 3 good, 4 strong. Length counts most; mixing kinds of characters helps.
    function score(s) {
        if (!s.length) return 0
        if (s.length < fp.minLen) return 1
        var kinds = (/[a-z]/.test(s) ? 1 : 0) + (/[A-Z]/.test(s) ? 1 : 0) + (/[0-9]/.test(s) ? 1 : 0) + (/[^A-Za-z0-9]/.test(s) ? 1 : 0)
        var n = 2
        if (s.length >= 12 || (s.length >= 10 && kinds >= 3)) n = 3
        if (s.length >= 16 || (s.length >= 12 && kinds >= 3)) n = 4
        return n
    }
    readonly property int strength: score(pw1.text)
    readonly property string strengthWords: {
        var n = pw1.text.length
        var chars = n + (n === 1 ? " character." : " characters.")
        if (strength === 0) return "At least " + fp.minLen + " characters. A few words you can remember work well."
        if (strength === 1) return "Too short. " + chars
        if (strength === 2) return "Weak. " + chars + " Longer is safer."
        return "Strong enough. " + chars
    }
    readonly property bool canSave: !busy && strength >= 2 && pw2.text.length > 0
    function save() {
        fp.err = ""
        if (pw1.text !== pw2.text) { fp.err = "The two passwords aren't the same."; return }
        fp.busy = true
        app.api("POST", "/api/account/password", { password: pw1.text, again: pw2.text }, function(o, code) {
            fp.busy = false
            if (code === 200 && o && o.ok) { pw1.text = ""; pw2.text = ""; app.say("Your computer password is saved."); fp.saved() }
            else fp.err = (o && o.error) ? o.error : "The password couldn't be saved."
        })
    }
    ColumnLayout {
        width: parent.width; spacing: app.height < 700 ? 10 : 14
        Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: "Welcome to Svareon"
               font.family: app.th.font; font.pixelSize: app.fs(26); font.weight: Font.Bold; color: app.th.text }
        Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: "Choose your computer password"
               font.family: app.th.font; font.pixelSize: app.fs(18); font.weight: Font.DemiBold; color: app.th.text }
        Text { Layout.fillWidth: true; wrapMode: Text.WordWrap
               text: "Svareon asks for it before anything changes your system prompt, profile, policies or permissions. The AI never sees it."
               font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.muted }
        Text { Layout.topMargin: 4; text: "New password"; font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold
               color: app.th.text }
        Field { id: pw1; Layout.fillWidth: true; echoMode: TextInput.Password; placeholder: "New password"
                Accessible.name: "New password"; onAccepted: pw2.forceActiveFocus(); focus: true }
        RowLayout {
            Layout.fillWidth: true; spacing: 6
            Repeater {
                model: 4
                Rectangle {
                    Layout.fillWidth: true; height: 6; radius: 3
                    color: index >= fp.strength ? app.th.line
                         : fp.strength <= 1 ? app.th.danger : fp.strength === 2 ? app.th.amber : app.th.good
                }
            }
        }
        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: fp.strengthWords
               font.family: app.th.font; font.pixelSize: app.fs(12.5); color: app.th.muted }
        Text { Layout.topMargin: 2; text: "Type it again"; font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold
               color: app.th.text }
        Field { id: pw2; Layout.fillWidth: true; echoMode: TextInput.Password; placeholder: "Type it again"
                Accessible.name: "Type it again"; onAccepted: if (fp.canSave) fp.save() }
        Rectangle {
            Layout.fillWidth: true; Layout.topMargin: 4; implicitHeight: noteText.implicitHeight + 22
            radius: app.th.radius; color: app.th.amberSoft; border.width: 1; border.color: app.th.amber
            Text { id: noteText; x: 12; y: 11; width: parent.width - 24; wrapMode: Text.WordWrap
                   text: "Write it down somewhere safe. If you forget it, you can't change locked settings until you reset it from the boot menu, which needs the computer in front of you."
                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.amberText }
        }
        Text { textFormat: Text.PlainText; visible: fp.err !== ""; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: fp.err
               font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.danger }
        Btn { Layout.alignment: Qt.AlignRight; text: fp.busy ? "Saving..." : "Save password"; kind: "primary"
              enabled: fp.canSave; opacity: enabled ? 1 : 0.55; onClicked: fp.save() }
    }
}
