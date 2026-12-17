import QtQuick
import QtQuick.Layouts

// v0.7: a tick box with its words (the welcome screen's "Don't show this again").
// Licensed under the Apache License, Version 2.0. See LICENSE.
Item {
    id: tk
    property bool checked: false
    property string text: ""
    signal toggled()
    implicitWidth: trow.implicitWidth; implicitHeight: Math.max(28, trow.implicitHeight)
    Accessible.role: Accessible.CheckBox; Accessible.name: text; Accessible.checked: checked
    activeFocusOnTab: true
    Keys.onSpacePressed: { tk.checked = !tk.checked; tk.toggled() }
    RowLayout {
        id: trow; anchors.verticalCenter: parent.verticalCenter; spacing: 10
        Rectangle {
            Layout.preferredWidth: 18; Layout.preferredHeight: 18
            radius: app.th.hud ? 2 : app.th.helm ? 2 : 4
            color: tk.checked ? app.th.primary : app.th.card
            border.width: tk.checked ? 0 : 1.5; border.color: tk.activeFocus ? app.th.primary : app.th.muted
            LineIcon { anchors.centerIn: parent; width: 14; height: 14; name: "tick"; ink: app.th.inkAccent; visible: tk.checked }
        }
        Text { textFormat: Text.PlainText; text: tk.text; font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text }
    }
    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { tk.checked = !tk.checked; tk.toggled() } }
}
