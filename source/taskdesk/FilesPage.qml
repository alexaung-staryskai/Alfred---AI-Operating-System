import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import Qt.labs.folderlistmodel

// Files: browse your home folder. "Ask AI" starts a task that still asks before reading.
Item {
    id: fp
    property string folder: app.home
    ColumnLayout {
        anchors.fill: parent; anchors.margins: 18; spacing: 12
        PageTitle { title: "Files"; sub: "Your files stay on this computer. Ask AI starts a task, and the AI still asks before it reads anything." }
        RowLayout {
            spacing: 8
            Btn { text: "Up"; enabled2: fp.folder !== "/"; onClicked: fp.folder = fp.folder.substring(0, fp.folder.lastIndexOf("/")) || "/" }
            Btn { text: "Home"; onClicked: fp.folder = app.home }
            Text { textFormat: Text.PlainText;
                Layout.fillWidth: true; elide: Text.ElideMiddle
                text: fp.folder.replace(app.home, "~")
                font.family: app.th.mono; font.pixelSize: app.fs(14); color: app.th.text
            }
            Btn { text: "Ask AI about this folder"; onClicked: app.ask("Give me a short overview of the folder " + fp.folder.replace(app.home, "~"), [fp.folder]) }
            Btn { text: "Open file manager"; onClicked: app.api("POST", "/api/launch", { app: "files" }) }
        }
        Panel {
            Layout.fillWidth: true; Layout.fillHeight: true
            pad: 6
            ListView {
                id: lv
                width: parent.width
                height: fp.height - 150
                clip: true
                model: FolderListModel {
                    folder: "file://" + fp.folder
                    showDirsFirst: true
                    showHidden: false
                    sortField: FolderListModel.Name
                }
                delegate: Rectangle {
                    width: lv.width; height: 44
                    color: rowMa.containsMouse ? app.th.hover : "transparent"
                    radius: app.th.radius
                    RowLayout {
                        anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 8; spacing: 10
                        Rectangle {
                            width: 22; height: 18; radius: 3
                            color: fileIsDir ? app.th.amber : "transparent"
                            border.width: fileIsDir ? 0 : 1; border.color: app.th.muted
                            opacity: 0.85
                        }
                        Text { textFormat: Text.PlainText;
                            Layout.fillWidth: true; elide: Text.ElideRight
                            text: fileName
                            font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text
                        }
                        Text { textFormat: Text.PlainText;
                            text: fileIsDir ? "folder" : app.human(fileSize)
                            font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
                            Layout.preferredWidth: 80
                        }
                        Text { textFormat: Text.PlainText;
                            text: Qt.formatDateTime(fileModified, "d MMM yyyy")
                            font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
                            Layout.preferredWidth: 100
                        }
                        Btn { small: true; text: "Open"; onClicked: fileIsDir ? (fp.folder = filePath) : app.api("POST", "/api/open", { path: filePath }) }
                        Btn { small: true; text: "Ask AI"; visible: !fileIsDir
                              onClicked: app.ask("Summarize " + fileName, [String(filePath)]) }
                    }
                    MouseArea {
                        id: rowMa; anchors.fill: parent; hoverEnabled: true; z: -1
                        onDoubleClicked: fileIsDir ? (fp.folder = filePath) : app.api("POST", "/api/open", { path: filePath })
                    }
                }
                Text {
                    visible: lv.count === 0
                    anchors.centerIn: parent
                    text: "This folder is empty."
                    font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.muted
                }
            }
        }
    }
}
