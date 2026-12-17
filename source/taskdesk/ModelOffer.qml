import QtQuick
import QtQuick.Layouts

// One model you can download, with its progress bar while downloading.
ColumnLayout {
    id: mo2
    property var m: ({})
    signal changed()
    property var dl: m.download
    spacing: 6
    RowLayout {
        Layout.fillWidth: true; spacing: 10
        ColumnLayout {
            Layout.fillWidth: true; spacing: 1
            Text { textFormat: Text.PlainText; text: mo2.m.name + (mo2.m.recommended ? "   Recommended" : ""); font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.DemiBold; color: app.th.text }
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight
                   text: mo2.m.role + " " + mo2.m.size_h + " download. " + mo2.m.licence + "." + (mo2.m.fits ? "" : " Too big for this computer's memory.")
                   font.family: app.th.font; font.pixelSize: app.fs(12); color: mo2.m.fits ? app.th.muted : app.th.amberText }
        }
        Text { visible: mo2.m.installed; text: "Installed"; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.good }
        Btn {
            visible: !mo2.m.installed && !(mo2.dl && (mo2.dl.state === "downloading" || mo2.dl.state === "starting"))
            text: mo2.dl && mo2.dl.state === "error" ? "Try again" : "Download"
            kind: mo2.m.recommended ? "primary" : "normal"; small: true
            enabled2: mo2.m.fits
            onClicked: app.api("POST", "/api/models/download", { id: mo2.m.id }, function() { mo2.changed() })
        }
        Btn {
            visible: !!(mo2.dl && (mo2.dl.state === "downloading" || mo2.dl.state === "starting"))
            text: "Cancel"; small: true; kind: "ghost"
            onClicked: app.api("POST", "/api/models/cancel", { id: mo2.m.id }, function() { mo2.changed() })
        }
    }
    Rectangle {
        visible: !!(mo2.dl && mo2.dl.state !== "done")
        Layout.fillWidth: true; height: 8; radius: 4; color: app.th.codeBg
        Rectangle {
            height: parent.height; radius: 4; color: mo2.dl && mo2.dl.state === "error" ? app.th.danger : app.th.accent
            width: mo2.dl && mo2.dl.total ? parent.width * Math.min(1, mo2.dl.done / mo2.dl.total) : 0
        }
    }
    Text { textFormat: Text.PlainText;
        visible: !!(mo2.dl && mo2.dl.state !== "done")
        Layout.fillWidth: true; wrapMode: Text.WordWrap
        text: !mo2.dl ? "" : mo2.dl.state === "error" ? mo2.dl.error :
              mo2.dl.state === "starting" ? "Starting..." :
              app.human(mo2.dl.done) + " of " + app.human(mo2.dl.total) + (mo2.dl.speed ? "  ·  " + app.human(mo2.dl.speed) + "/s" : "")
        font.family: app.th.font; font.pixelSize: app.fs(12); color: mo2.dl && mo2.dl.state === "error" ? app.th.danger : app.th.muted
    }
}
