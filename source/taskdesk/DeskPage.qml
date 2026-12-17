import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import "esc.js" as Esc

// Desk: one desk, several views. The switch in the top bar picks Home (v0.5, the first screen),
// Dashboard (pinned answers), Deck (the status dial) or History. (v0.8: the Map is gone; the Home ring draws links.)
// The install-to-disk progress shows above every view while aios-install runs.
Item {
    id: desk
    readonly property var ip: app.st.install_progress || null
    function homeHook(what) { deskHome.hook(what) }   // tests: pictures of the Home board (v0.8.2: HomeDeck.qml)

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // Install to disk: progress while aios-install runs
        Panel {
            Layout.fillWidth: true
            Layout.leftMargin: 18; Layout.rightMargin: 18; Layout.topMargin: 14; Layout.bottomMargin: 4
            visible: !!desk.ip
            edge: desk.ip && desk.ip.failed ? app.th.danger : app.th.accent
            stripe: app.th.c1
            ColumnLayout {
                width: parent.width; spacing: 8
                RowLayout {
                    Layout.fillWidth: true
                    Text { Layout.fillWidth: true
                           text: !desk.ip ? "" : desk.ip.failed ? "The install stopped" : desk.ip.pct >= 100 ? "Svareon is installed" : "Installing Svareon on this disk"
                           font.family: app.th.font; font.pixelSize: app.fs(16); font.weight: Font.DemiBold; color: app.th.text }
                    Text { visible: !!desk.ip && !desk.ip.failed && desk.ip.pct < 100; text: desk.ip ? Math.floor(desk.ip.pct) + "%" : ""
                           font.family: app.th.mono; font.pixelSize: app.fs(20); font.weight: Font.Bold; color: app.th.primary }
                    Btn { visible: !!desk.ip && !desk.ip.failed && desk.ip.pct >= 100
                          kind: "primary"; text: "Shut down now"; onClicked: app.power("shutdown") }
                }
                Text {
                    Layout.fillWidth: true; wrapMode: Text.WordWrap
                    text: !desk.ip ? "" : desk.ip.failed ? (desk.ip.detail || "Something went wrong.") + " Nothing on the stick changed; you can try again from Settings."
                          : desk.ip.pct >= 100 ? "Shut down, take out the stick or the ISO, and start the computer again."
                          : (desk.ip.step || "") + (desk.ip.detail ? " · " + desk.ip.detail : "") +
                            (desk.ip.left ? " · about " + app.dur(desk.ip.left) + " left" : "")
                    font.family: app.th.font; font.pixelSize: app.fs(13); color: desk.ip && desk.ip.failed ? app.th.danger : app.th.muted
                }
                Rectangle {
                    Layout.fillWidth: true; Layout.preferredHeight: 8; radius: 4; color: app.th.soft
                    visible: !!desk.ip && !desk.ip.failed
                    Rectangle { height: parent.height; radius: 4; color: app.th.primary; width: parent.width * Math.min(100, desk.ip ? desk.ip.pct : 0) / 100
                                Behavior on width { enabled: app.motion; NumberAnimation { duration: 500 } } }
                }
                RowLayout {
                    Layout.fillWidth: true; spacing: 16
                    visible: !!desk.ip && !desk.ip.failed && desk.ip.pct < 100
                    // The steps as one wrapping line of text (a Flow inside a layout can
                    // keep the height it had before it got its width).
                    Text {
                        Layout.fillWidth: true; wrapMode: Text.WordWrap; textFormat: Text.StyledText
                        font.family: app.th.font; font.pixelSize: app.fs(12); lineHeight: 1.3
                        text: {
                            if (!desk.ip) return ""
                            var st = desk.ip.steps || [], cur = desk.ip.step_index !== undefined ? desk.ip.step_index : st.indexOf(desk.ip.step), out = []
                            for (var i = 0; i < st.length; i++) {
                                var c = i < cur ? app.th.good : i === cur ? app.th.text : app.th.muted
                                var t = (i < cur ? "✓ " : i === cur ? "● " : "○ ") + Esc.esc(st[i])
                                out.push("<font color='" + c + "'>" + (i === cur ? "<b>" + t + "</b>" : t) + "</font>")
                            }
                            return out.join("&nbsp;&nbsp;&nbsp; ")
                        }
                    }
                    ColumnLayout {
                        Layout.preferredWidth: 190; spacing: 3
                        Meter { Layout.fillWidth: true; k: "CPU"; v: (app.liveLoad || {}).cpu; tint: app.th.accent }
                        Meter { Layout.fillWidth: true; k: "RAM"; v: (app.liveLoad || {}).mem; tint: app.th.amber }
                    }
                }
            }
        }

        Item {
            Layout.fillWidth: true; Layout.fillHeight: true
            HomeDeck { id: deskHome; anchors.fill: parent; visible: app.deskView === "home" }   // v0.8.2: Home with the Deck (DeskHome.qml is no longer used)
            HistoryPage { anchors.fill: parent; visible: app.deskView === "history" }
            DeskDashboard { anchors.fill: parent; visible: app.deskView === "dashboard" }
            DeskDeck { anchors.fill: parent; visible: app.deskView === "deck" }
        }
    }
}
