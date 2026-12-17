// Licensed under the Apache License, Version 2.0. See LICENSE.
// v0.8.2 top bar: the model as one round icon with a status dot (ready, loading, error). Its name, state and speed
// are in the tooltip. A click opens a small menu: the model's name, state, speed and size, Reload model, the models
// installed on this computer to change to (only those; getting new ones is in the Model library), and Open Model
// library. Changing or reloading the model is the person's: these calls need the desk's own key (sec08.py), so the
// AI can't make them.
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import "homeicons.js" as Ico

Rectangle {
    id: mb
    readonly property var m: app.st.model || ({})
    readonly property var cl: app.st.cloud || ({})
    readonly property bool cloudOn: !!cl.active
    property bool reloading: false
    readonly property string word: !app.online ? "Starting"
                                  : app.loading || reloading || m.status === "loading" ? (reloading ? "Reloading" : "Loading")
                                  : cloudOn || m.status === "ready" ? "Ready"
                                  : m.status === "error" ? "Didn't start" : "No model"
    readonly property color dot: word === "Ready" ? app.th.good
                               : word === "Didn't start" ? app.th.danger
                               : word === "Loading" || word === "Reloading" ? (app.th.dark ? app.th.amber : app.th.amberText)
                               : app.th.muted
    readonly property string name: cloudOn ? app.modelLabel() : (m.name || (app.loading ? app.loading.name || "" : "") || "No model")
    readonly property string speed: !cloudOn && m.tokens_per_sec ? app.wordsPerSec(m.tokens_per_sec) + " words/s" : ""
    property var installed: []           // GET /api/models, read when the menu opens
    readonly property var cur: { for (var i = 0; i < installed.length; i++) if (installed[i].path === m.path) return installed[i]; return null }
    readonly property string size: cur ? cur.size_h : ""
    readonly property var chats: (installed.length ? installed.filter(function(x) { return x.kind === "chat" }) : (app.st.models || []))
    readonly property bool menuOpen: menu.visible
    onWordChanged: if (word === "Ready") reloading = false
    function load() { app.api("GET", "/api/models", null, function(o, code) { if (code === 200 && o) mb.installed = o.installed || [] }) }
    signal showLoading()                 // while a model loads, the click shows the loading card instead
    function openMenu() { if (app.loading && !menu.visible) { showLoading(); return } load(); menu.open() }
    function openMenuNow() { load(); menu.open() }   // tests
    function reload() {
        if (!m.path || cloudOn) return
        reloading = true
        app.api("POST", "/api/models/use", { path: m.path }, function(o, code) { if (code !== 200) mb.reloading = false; app.refresh() })
    }
    function use(path) {
        menu.close()
        if (cl.mode === "cloud") app.api("POST", "/api/settings", { ai_mode: "local" }, app.refresh)
        if (path !== m.path) app.api("POST", "/api/models/use", { path: path }, app.refresh)
    }

    implicitWidth: 36; implicitHeight: 36; radius: app.th.helm ? 4 : 18
    color: menu.visible ? app.th.soft : (ma.containsMouse || activeFocus ? app.th.hover : app.th.button)
    border.width: activeFocus ? 2 : 1; border.color: activeFocus ? app.th.primary : app.th.line
    activeFocusOnTab: true
    Accessible.role: Accessible.ButtonMenu
    Accessible.name: "Model: " + name + ", " + word + ". Opens reload and change model."
    Keys.onReturnPressed: openMenu()
    Keys.onSpacePressed: openMenu()
    PathIcon { anchors.centerIn: parent; width: 18; height: 18; d: Ico.chip; ink: app.th.text }
    Rectangle {           // the status dot, ringed in the bar's colour so it reads on any icon
        objectName: "modelDot"
        x: parent.width - 10; y: parent.height - 10; width: 10; height: 10; radius: 5
        color: mb.dot; border.width: 2; border.color: app.th.topBar
    }
    MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: if (menu.visible) menu.close(); else mb.openMenu() }
    ToolTip.visible: ma.containsMouse && !menu.visible; ToolTip.delay: 400
    ToolTip.text: mb.name + " · " + mb.word + (mb.speed ? " · " + mb.speed : "")

    Popup {
        id: menu
        objectName: "modelMenu"
        y: mb.height + 10; x: Math.min(0, -(width - mb.width) / 2 + 0)
        width: 300; padding: 12
        modal: false; focus: true; margins: 8
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
        background: Rectangle { color: app.th.card; radius: app.th.cardRadius; border.width: 1; border.color: app.th.line
            Rectangle { z: -1; anchors.fill: parent; anchors.margins: -1; anchors.topMargin: 4; radius: parent.radius; color: Qt.rgba(0, 0, 0, app.th.dark ? 0.5 : 0.14) } }
        contentItem: ColumnLayout {
            spacing: 8
            RowLayout {
                Layout.fillWidth: true; spacing: 10
                PathIcon { Layout.preferredWidth: 20; Layout.preferredHeight: 20; d: Ico.chip; ink: app.th.primary }
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 1
                    Text { Layout.fillWidth: true; elide: Text.ElideRight; text: mb.name
                           font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.Bold; color: app.th.text }
                    Row {
                        spacing: 6
                        Rectangle { width: 8; height: 8; radius: 4; color: mb.dot; anchors.verticalCenter: parent.verticalCenter }
                        Text { text: [mb.word, mb.speed, mb.size].filter(function(x) { return x }).join(" · ")
                               font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                    }
                }
            }
            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: app.th.line }
            // Reload model
            Rectangle {
                id: rl
                visible: !mb.cloudOn && !!mb.m.path
                Layout.fillWidth: true; implicitHeight: rlc.implicitHeight + 18
                radius: app.th.radius; color: rma.containsMouse || activeFocus ? app.th.hover : app.th.button
                border.width: activeFocus ? 2 : 1; border.color: activeFocus ? app.th.primary : app.th.line
                activeFocusOnTab: true
                Accessible.role: Accessible.MenuItem; Accessible.name: "Reload model"
                Keys.onReturnPressed: mb.reload()
                Keys.onSpacePressed: mb.reload()
                RowLayout {
                    id: rlc; x: 10; y: 9; width: parent.width - 20; spacing: 10
                    PathIcon { Layout.alignment: Qt.AlignTop; Layout.preferredWidth: 18; Layout.preferredHeight: 18; d: Ico.reload }
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 1
                        Text { text: app.th.up("Reload model"); font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.Bold; color: app.th.text }
                        Text { Layout.fillWidth: true; wrapMode: Text.WordWrap
                               text: mb.reloading ? "Reloading now. Tasks wait, then carry on." : "Restarts the AI engine. Use it if answers stop or slow down."
                               font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                    }
                }
                MouseArea { id: rma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: mb.reload() }
            }
            Text { Layout.topMargin: 4; text: "CHANGE MODEL"; font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.Bold
                   font.letterSpacing: 1; color: app.th.muted }
            Text { visible: mb.chats.length === 0; Layout.fillWidth: true; wrapMode: Text.WordWrap
                   text: "No model on this computer yet. Get one in the Model library."
                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
            Repeater {
                model: mb.chats
                delegate: Rectangle {
                    id: row
                    readonly property bool on: !mb.cloudOn && modelData.path === mb.m.path
                    Layout.fillWidth: true; implicitHeight: 44
                    radius: app.th.radius
                    color: on ? app.th.soft : (rwa.containsMouse || activeFocus ? app.th.hover : "transparent")
                    border.width: on || activeFocus ? 2 : 1; border.color: on || activeFocus ? app.th.primary : app.th.line
                    activeFocusOnTab: true
                    Accessible.role: Accessible.RadioButton; Accessible.name: modelData.name; Accessible.checked: on
                    Keys.onReturnPressed: mb.use(modelData.path)
                    Keys.onSpacePressed: mb.use(modelData.path)
                    RowLayout {
                        anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10; spacing: 10
                        PathIcon { Layout.preferredWidth: 16; Layout.preferredHeight: 16; d: row.on ? Ico.tick : ""; ink: app.th.primary; line: 2.4 }
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: 0
                            Text { Layout.fillWidth: true; elide: Text.ElideRight; text: modelData.name
                                   font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
                            Text { Layout.fillWidth: true; elide: Text.ElideRight
                                   text: [modelData.drafting ? "Helper draft model" : "", modelData.size_h || "", modelData.fits === false ? "Too big for this computer" : ""]
                                         .filter(function(x) { return x }).join(" · ") || (row.on ? "In use" : "Installed")
                                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                        }
                    }
                    MouseArea { id: rwa; anchors.fill: parent; hoverEnabled: true; cursorShape: row.on ? Qt.ArrowCursor : Qt.PointingHandCursor
                                onClicked: if (!row.on) mb.use(modelData.path) }
                }
            }
            // a cloud model with your own key (Settings › AI) stays one click away, as in the old status panel
            Repeater {
                model: (mb.cl.providers || []).filter(function(p) { return p.has_key && p.model })
                delegate: Rectangle {
                    readonly property bool on: mb.cl.active === modelData.id
                    Layout.fillWidth: true; implicitHeight: 36; radius: app.th.radius
                    color: on ? app.th.soft : (cwa.containsMouse ? app.th.hover : "transparent")
                    border.width: 1; border.color: on ? app.th.primary : app.th.line
                    Text { anchors.verticalCenter: parent.verticalCenter; x: 36; width: parent.width - 46; elide: Text.ElideRight
                           text: modelData.name.split(" (")[0] + " · " + modelData.model + " · in the cloud, paid"
                           font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                    MouseArea { id: cwa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: { menu.close(); app.api("POST", "/api/settings", { ai_mode: "cloud", cloud_provider: modelData.id }, app.refresh) } }
                }
            }
            Rectangle {
                Layout.fillWidth: true; implicitHeight: 36; radius: app.th.radius
                color: lma.containsMouse || activeFocus ? app.th.hover : "transparent"
                activeFocusOnTab: true
                Accessible.role: Accessible.MenuItem; Accessible.name: "Open Model library"
                Keys.onReturnPressed: { menu.close(); app.page = "models" }
                Text { x: 10; anchors.verticalCenter: parent.verticalCenter; text: "Open Model library"
                       font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
                PathIcon { anchors.right: parent.right; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter; width: 16; height: 16; d: Ico.right }
                MouseArea { id: lma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { menu.close(); app.page = "models" } }
            }
            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: app.th.line }
            Text {
                Layout.fillWidth: true; wrapMode: Text.WordWrap
                text: "A switch or reload pauses the AI for a few seconds. Running tasks wait, then carry on. Stop still works. Only you can change the model; the AI can't."
                font.family: app.th.font; font.pixelSize: app.fs(12); lineHeight: 1.15; color: app.th.muted
            }
            Row {
                spacing: 14
                Text { text: "AI settings"; font.family: app.th.font; font.pixelSize: app.fs(13); font.underline: asm.containsMouse; color: app.th.text
                       MouseArea { id: asm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { menu.close(); app.openSettings("ai") } } }
                Text { text: "Access you gave" + ((app.st.grants || []).length ? " · " + (app.st.grants || []).length : ""); font.family: app.th.font; font.pixelSize: app.fs(13)
                       font.underline: agm.containsMouse; color: app.th.text
                       MouseArea { id: agm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { menu.close(); app.page = "access" } } }
            }
        }
    }
}
