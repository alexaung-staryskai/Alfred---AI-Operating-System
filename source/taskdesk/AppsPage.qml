import QtQuick
import QtQuick.Layouts

// Apps: open regular apps. Installs from Flathub wait for your OK on the Desk.
Item {
    id: ap
    property var apps: []
    function load() { app.api("GET", "/api/apps", null, function(o) { if (o) ap.apps = o.apps }) }
    onVisibleChanged: if (visible) load()
    Component.onCompleted: load()
    ColumnLayout {
        anchors.fill: parent; anchors.margins: 18; spacing: 14
        PageTitle { title: "Apps"; sub: "Apps open as windows over the desk. Alt+Tab switches between them, Super+Enter opens a terminal. In the terminal, type ai followed by a request." }
        Flow {
            Layout.fillWidth: true; spacing: 14
            Repeater {
                model: ap.apps
                delegate: Panel {
                    width: 240; height: 150
                    ColumnLayout {
                        width: parent.width; spacing: 6
                        Rectangle {
                            width: 36; height: 36; radius: app.th.dark ? app.th.radius : 9
                            color: app.th.dark ? "transparent" : Qt.rgba(app.th.accent.r, app.th.accent.g, app.th.accent.b, 0.12)
                            border.width: app.th.dark ? 1 : 0; border.color: app.th.accent
                            Text { anchors.centerIn: parent; text: modelData.name.charAt(0); font.pixelSize: app.fs(17); font.weight: Font.Bold; color: app.th.accent }
                        }
                        Text { text: modelData.name; font.family: app.th.font; font.pixelSize: app.fs(16); font.weight: Font.DemiBold; color: app.th.text }
                        Text { text: modelData.detail; Layout.fillWidth: true; elide: Text.ElideRight; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                        Btn {
                            small: true
                            text: modelData.installed ? "Open" : (modelData.can_install ? "Install from Flathub" : "Not installed")
                            kind: modelData.installed ? "primary" : "normal"
                            enabled2: modelData.installed || modelData.can_install
                            onClicked: app.api("POST", "/api/launch", { app: modelData.id }, function(o) {
                                if (o && o.installing) { app.say("Installing needs your OK. It's on the Desk."); app.page = "desk" }
                            })
                        }
                    }
                }
            }
        }
        Item { Layout.fillHeight: true }
    }
}
