import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Apps inventory, "Get apps" tab: the curated apps (the service's app list, GET /api/apps/catalogue) that aren't on
// this computer yet, each with "Install from Flathub". Installing goes through POST /api/launch, which starts a task
// that waits for your OK on the Desk (the same path as the v0.4 Apps page). Below: the curated apps already here.
//   cat: the catalogue answer, or null (not loaded, or an older service)
Item {
    id: ag
    property var cat: null
    property bool failed: false          // the service has no catalogue (404)
    property var asked: ({})             // id -> true once Install was pressed, until the catalogue says otherwise
    signal reload()
    readonly property var list: (cat && cat.apps) ? cat.apps : []
    readonly property var missing: list.filter(function(a) { return !a.installed })
    readonly property var here: list.filter(function(a) { return a.installed })

    function install(a) {
        app.api("POST", "/api/launch", { app: a.id }, function(o, code) {
            if (code === 200 && o && o.installing) {
                var d = ag.asked; d[a.id] = true; ag.asked = d; ag.askedChanged()
                app.say("Installing " + a.name + " needs your OK. It's on the Desk.")
                app.refresh(); ag.reload()
            } else if (code === 200 && o && o.opened) {
                app.say(a.name + " was already on this computer, so it opened."); ag.reload()
            }
        })
    }
    function openIt(a) {
        app.api("POST", "/api/launch", { app: a.id }, function(o, code) { if (code === 200 && o && o.opened) app.say("Opened " + a.name + ".") })
    }
    function waiting(a) { return a.installing === "needs_you" || a.installing === "queued" || a.installing === "thinking" || (!a.installing && !!ag.asked[a.id] && !a.installed) }

    Flickable {
        id: fl
        anchors.fill: parent; anchors.margins: 20
        contentWidth: width; contentHeight: col.implicitHeight + 10
        clip: true; boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: fl.contentHeight > fl.height ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff }
        ColumnLayout {
            id: col
            width: fl.width; spacing: 14
            Text { textFormat: Text.PlainText;
                Layout.fillWidth: true; wrapMode: Text.WordWrap
                text: ag.failed ? "This AI service has no app list to install from. Update Svareon to get it back."
                      : !ag.cat ? "Reading the app list…"
                      : ag.missing.length === 0 ? "Every app on the list is already on this computer."
                      : "Apps picked for Svareon that aren't on this computer yet. They come from Flathub and run sandboxed. Installing asks for your OK on the Desk first, and you can say no there."
                font.family: app.th.font; font.pixelSize: app.fs(13.5); color: app.th.text
            }
            Flow {
                Layout.fillWidth: true; spacing: 14
                visible: ag.missing.length > 0
                Repeater {
                    model: ag.missing
                    delegate: Panel {
                        id: card
                        readonly property bool wait: ag.waiting(modelData)
                        readonly property bool busy: modelData.installing === "running"
                        width: Math.max(240, Math.min(320, (col.width - 28) / 3)); stripe: app.th.c4
                        ColumnLayout {
                            width: parent.width; spacing: 6
                            RowLayout {
                                Layout.fillWidth: true; spacing: 10
                                Rectangle {
                                    width: 36; height: 36; radius: app.th.caps ? app.th.radius : 9
                                    color: app.th.dark ? "transparent" : Qt.rgba(app.th.accent.r, app.th.accent.g, app.th.accent.b, 0.12)
                                    border.width: app.th.dark ? 1 : 0; border.color: app.th.accent
                                    Text { textFormat: Text.PlainText; anchors.centerIn: parent; text: modelData.name.charAt(0); font.pixelSize: app.fs(17); font.weight: Font.Bold; color: app.th.accent }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 1
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: modelData.name
                                           font.family: app.th.font; font.pixelSize: app.fs(16); font.weight: Font.DemiBold; color: app.th.text }
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: modelData.detail
                                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                                }
                            }
                            Text { textFormat: Text.PlainText;
                                Layout.fillWidth: true; wrapMode: Text.WordWrap
                                text: card.busy ? "Installing now. It shows under Apps when it's done."
                                      : card.wait ? "Waiting for your OK on the Desk."
                                      : modelData.can_install ? "From Flathub (" + modelData.flatpak + "), sandboxed. Asks you first on the Desk."
                                      : "Not available to install on this computer."
                                font.family: app.th.font; font.pixelSize: app.fs(12)
                                color: card.wait ? app.th.amberText : app.th.muted
                            }
                            RowLayout {
                                Layout.fillWidth: true; spacing: 8
                                Btn {
                                    small: true
                                    visible: !card.wait && !card.busy
                                    text: "Install from Flathub"; kind: "primary"
                                    enabled2: !!modelData.can_install
                                    onClicked: ag.install(modelData)
                                }
                                Btn { small: true; visible: card.wait; text: "Go to the Desk"; kind: "amber"; onClicked: app.page = "desk" }
                                Item { Layout.fillWidth: true }
                            }
                        }
                    }
                }
            }
            Text { textFormat: Text.PlainText;
                visible: ag.here.length > 0
                Layout.topMargin: 6
                text: app.th.up("Already on this computer"); font.family: app.th.font; font.pixelSize: app.fs(12)
                font.weight: Font.DemiBold; font.letterSpacing: app.th.caps ? 1 : 0; color: app.th.muted
            }
            Flow {
                Layout.fillWidth: true; spacing: 8
                visible: ag.here.length > 0
                Repeater {
                    model: ag.here
                    delegate: Rectangle {
                        width: hr.implicitWidth + 20; height: 40; radius: app.th.radius
                        color: app.th.card; border.width: 1; border.color: app.th.line
                        RowLayout {
                            id: hr
                            anchors.verticalCenter: parent.verticalCenter; x: 12; spacing: 10
                            Text { textFormat: Text.PlainText; text: modelData.name; font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
                            Text { textFormat: Text.PlainText; text: modelData.detail; Layout.maximumWidth: 200; elide: Text.ElideRight
                                   font.family: app.th.font; font.pixelSize: app.fs(11.5); color: app.th.muted }
                            Btn { small: true; text: "Open"; onClicked: ag.openIt(modelData) }
                        }
                    }
                }
            }
        }
    }
}
