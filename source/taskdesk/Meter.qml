import QtQuick
import QtQuick.Layouts

// One load bar: CPU, RAM or GPU, as a share of the whole computer.
RowLayout {
    id: m
    property string k: "CPU"
    property var v: null            // percent, or null when not measured
    property color tint: app.th.accent
    property int labelWidth: 30
    property int valueWidth: 38
    spacing: 6
    Text { textFormat: Text.PlainText;
        Layout.preferredWidth: m.labelWidth
        text: m.k; font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.DemiBold; color: app.th.muted
    }
    Rectangle {
        Layout.fillWidth: true; Layout.preferredHeight: 6
        radius: 3; color: app.th.soft
        Rectangle {
            height: parent.height; radius: 3; color: m.tint
            width: m.v === null || m.v === undefined ? 0 : parent.width * Math.min(100, Math.max(0, m.v)) / 100
            Behavior on width { enabled: app.motion; NumberAnimation { duration: 400 } }
        }
    }
    Text { textFormat: Text.PlainText;
        Layout.preferredWidth: m.valueWidth; horizontalAlignment: Text.AlignRight
        text: m.v === null || m.v === undefined ? "–" : Math.round(m.v) + "%"
        font.family: app.th.mono; font.pixelSize: app.fs(11); color: app.th.text
    }
}
