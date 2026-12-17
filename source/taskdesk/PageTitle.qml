import QtQuick
import QtQuick.Layouts

ColumnLayout {
    property string title: ""
    property string sub: ""
    spacing: 4
    Text { textFormat: Text.PlainText;
        text: app.th.up(parent.title)
        font.family: app.th.font; font.pixelSize: app.fs(app.th.hud ? 14 : app.th.helm ? 20 : 22); font.weight: Font.Bold
        font.letterSpacing: app.th.caps ? 2 : 0; color: app.th.text
    }
    Text { textFormat: Text.PlainText;
        visible: parent.sub !== ""
        Layout.fillWidth: true; wrapMode: Text.WordWrap
        text: parent.sub
        font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted
    }
}
