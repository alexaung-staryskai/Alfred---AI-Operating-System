// Licensed under the Apache License, Version 2.0. See LICENSE.
// v0.8: the Markdown editor in a normal labwc window ("Trip to Penang.md · Svareon"; a * marks unsaved edits). Closing
// with unsaved edits asks first; the service keeps a recovery copy every 30 seconds until you save or say Don't save.
import QtQuick
import QtQuick.Window

Window {
    id: ew
    property string path: ""
    property string by: "you"
    property string taskId: ""
    property int key: 0
    signal gone(int key)
    readonly property alias editor: ed

    transientParent: null
    flags: Qt.Window
    color: app.th.bg
    minimumWidth: 480; minimumHeight: 360
    width: Math.max(minimumWidth, Math.min(1100, Screen.desktopAvailableWidth - 80))
    height: Math.max(minimumHeight, Math.min(760, Screen.desktopAvailableHeight - 80))
    title: (ed.dirty ? "* " : "") + ed.name + " · Svareon"
    visible: true

    onClosing: function(close) {
        if (ed.dirty && !ed.closeOk) { close.accepted = false; ed.askClose(); ew.raise(); return }
        ed.closing()
        ew.gone(ew.key)
    }
    MarkdownEditor {
        id: ed
        anchors.fill: parent
        path: ew.path; by: ew.by; taskId: ew.taskId
        onCloseNow: ew.close()
    }
}
