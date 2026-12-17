import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import QtQuick.Templates as T

// All apps (v0.6): every app in one place, opened from the menu's All apps row.
// Groups: Svareon (its own pages), Your apps (on this computer), Ready to add (from Flathub, each asks first).
// Each app's dots button: Pin to Deck, AI can use it (Allowed, Asks first, Never; every app starts on Asks first),
// What it can reach (Apps inventory), Remove (only apps added from Flathub; it asks first on a card).
// GET /api/allapps; POST /api/allapps/<id>/open | ai | pin | add.
Item {
    id: aa
    property var info: null
    property string q: ""
    property string filt: "all"
    property string menuFor: ""
    property var addApp: null
    property var undoAi: null           // {id, was} after an AI change, for Undo
    readonly property var menuApp: { for (var i = 0; i < apps.length; i++) if (apps[i].id === menuFor) return apps[i]; return null }
    property real mx: 0; property real my: 0; property real mw: 0; property real mh: 0; property bool mLeft: false
    property string shutId: ""; property real shutAt: 0
    property Item menuItem: null
    function placeMenu(item, left) { menuItem = item; mLeft = left; placeTimer.restart() }
    Timer { id: placeTimer; interval: 60      // wait for the grid to lay the tile out
            onTriggered: { var it = aa.menuItem; if (!it || aa.menuFor === "") return
                           var p = it.mapToItem(null, 0, 0); aa.mx = p.x; aa.my = p.y; aa.mw = it.width; aa.mh = it.height; dots.open() } }
    onMenuForChanged: if (menuFor === "" && dots.opened) dots.close()
    function load() {
        app.api("GET", "/api/allapps", null, function(o, code) {
            if (code !== 200 || !o) return
            aa.info = o
            if (app.allAppsOpen !== "") {
                var w = app.allAppsOpen; app.allAppsOpen = ""
                if (w.indexOf("add-") === 0) { aa.addApp = o.apps.filter(function(x) { return x.id === w.substring(4) })[0] || null; if (aa.addApp) addBox.open() }
                else aa.menuFor = w
            }
        })
    }
    Timer { interval: 5000; running: aa.visible; repeat: true; triggeredOnStart: true; onTriggered: aa.load() }
    onVisibleChanged: if (visible) { q = ""; filt = "all"; menuFor = ""; searchBox.value = ""; searchBox.forceActiveFocus(); load() }

    readonly property var apps: (info && info.apps) ? info.apps : []
    function liveDetail(a) {
        if (a.id === "models" && app.st.model && app.st.model.status === "ready") return app.modelLabel() + " in use"
        return a.detail
    }
    function match(a) { var w = q.trim().toLowerCase(); return !w || (a.name + " " + a.detail).toLowerCase().indexOf(w) >= 0 }
    function inFilter(a, f) {
        var w = f === undefined ? filt : f
        if (w === "os") return a.kind === "os"
        if (w === "mine") return a.kind === "mine"
        if (w === "running") return !!a.running
        if (w === "ready") return a.kind === "ready"
        return true
    }
    // Counts for each filter button; reads the filter as an argument (writing filt here made a binding loop).
    function count(f) { var n = 0; for (var i = 0; i < apps.length; i++) { if (inFilter(apps[i], f) && match(apps[i])) n++ } return n }
    readonly property var sections: {
        var out = [], defs = [["os", "Svareon", "Comes with the system"], ["mine", "Your apps", "On this computer"], ["ready", "Ready to add", "From Flathub, each asks you first"]]
        for (var d = 0; d < defs.length; d++) {
            var list = apps.filter(function(a) { return a.kind === defs[d][0] && aa.inFilter(a) && aa.match(a) })
            if (list.length) out.push({ title: defs[d][1], note: defs[d][2], apps: list })
        }
        return out
    }
    readonly property int hits: sections.reduce(function(n, s) { return n + s.apps.length }, 0)
    readonly property var first: { for (var i = 0; i < apps.length; i++) if (apps[i].kind !== "ready" && inFilter(apps[i]) && match(apps[i])) return apps[i]; return null }

    function openIt(a) {
        if (a.kind === "ready") { addApp = a; menuFor = ""; addBox.open(); return }
        app.api("POST", "/api/allapps/" + a.id + "/open", {}, function(o, code) {
            if (code !== 200) { app.say((o && o.error) || ("Couldn't open " + a.name + ".")); return }
            if (o.page) { app.goPage(o.page); return }
            if (o.installing) { app.say("Installing " + a.name + " needs your OK. It's on the Desk."); app.refresh(); return }
            app.say((a.running ? "Switching to " : "Opening ") + a.name + ".")
        })
    }
    function setAi(a, v, quiet) {
        var was = a.ai
        app.api("POST", "/api/allapps/" + a.id + "/ai", { ai: v }, function(o, code) {
            if (code !== 200) { app.say((o && o.error) || "That didn't change."); return }
            aa.load()
            if (!quiet) { aa.undoAi = { id: a.id, name: a.name, was: was, now: v }; undoTimer.restart() }
        })
    }
    function pin(a) {
        app.api("POST", "/api/allapps/" + a.id + "/pin", { on: !a.pinned }, function(o, code) {
            if (code === 200) { app.say(a.pinned ? a.name + " is off the Deck." : a.name + " is pinned to the Deck."); aa.load() }
        })
        menuFor = ""
    }
    function removeIt(a) {
        menuFor = ""
        if (!a.inv_id) return
        app.api("POST", "/api/apps/" + encodeURIComponent(a.inv_id) + "/remove", {}, function(o, code) {
            if (code === 200) { app.say("Removing " + a.name + " needs your OK. It's on the Desk. Your files are kept."); app.refresh() }
            else app.say((o && o.error) || ("Couldn't remove " + a.name + "."))
        })
    }
    function reach(a) { menuFor = ""; app.appsTab = "apps"; app.page = "apps"; if (a.inv_id) app.appsPick = a.inv_id }
    function confirmAdd() {
        var a = addApp; addBox.close()
        app.api("POST", "/api/allapps/" + a.id + "/add", { confirmed: true }, function(o, code) {
            if (code !== 200) { app.say((o && o.error) || ("Couldn't add " + a.name + ".")); return }
            app.say(o.installing ? "Adding " + a.name + " from Flathub. The AI asks you before it uses it." : a.name + " is already here.")
            aa.load(); app.refresh()
        })
    }
    function askAi() {
        app.ask("Find an app on Flathub that does this: " + q.trim() + ". Show me what you find as a card, and add nothing on your own.")
        app.say("The AI is looking on Flathub. It shows what it finds as a card, and adds nothing on its own.")
    }
    Timer { id: undoTimer; interval: 8000; onTriggered: aa.undoAi = null }
    readonly property var aiWords: ({ allow: "Allowed", ask: "Asks first", never: "Never" })

    Flickable {
        id: fl
        anchors.fill: parent; anchors.margins: 22
        contentWidth: width; contentHeight: col.implicitHeight + 20
        onContentYChanged: if (aa.menuFor !== "") aa.menuFor = ""
        clip: true; boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: fl.contentHeight > fl.height ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff }
        MouseArea { anchors.fill: parent; z: -1; onClicked: aa.menuFor = "" }
        ColumnLayout {
            id: col; width: fl.width; spacing: 14
            RowLayout {
                Layout.fillWidth: true; spacing: 10
                PageTitle { Layout.fillWidth: true; title: "All apps"
                            sub: "Click an app to open it. The dots button has pin, AI use and remove." }
                Btn { text: "Apps inventory"; onClicked: { app.appsTab = "apps"; app.page = "apps" } }
                Btn { text: "Get more apps"; kind: "primary"; onClicked: { aa.filt = "ready"; aa.q = ""; searchBox.value = "" } }
            }
            Flow {
                Layout.fillWidth: true; spacing: 10
                Field { id: searchBox; width: Math.min(360, col.width); placeholder: "Find an app, e.g. writer"
                        onTextChanged: { aa.q = text; aa.menuFor = "" }
                        Keys.onReturnPressed: if (aa.first) aa.openIt(aa.first) }
                SegPick {
                    value: aa.filt; onPicked: function(v) { aa.filt = v; aa.menuFor = "" }
                    options: [["all", "All " + aa.count("all")], ["os", "Svareon " + aa.count("os")], ["mine", "Your apps " + aa.count("mine")],
                              ["running", "Running " + aa.count("running")], ["ready", "Ready to add " + aa.count("ready")]]
                }
            }
            Text { textFormat: Text.PlainText; visible: !!aa.first && aa.q.trim() !== ""; text: "Enter opens " + (aa.first ? aa.first.name : "")
                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            // nothing found: offer the AI's help, which only shows what it finds
            Panel {
                visible: aa.q.trim() !== "" && aa.hits === 0; Layout.fillWidth: true
                ColumnLayout { width: parent.width; spacing: 8
                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap; text: "No app here matches “" + aa.q.trim() + "”. The AI can look on Flathub for an app that does this. Nothing is added until you say yes."
                           font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text }
                    Btn { text: "Ask the AI to find one"; onClicked: aa.askAi() }
                }
            }
            Repeater {
                model: aa.sections
                delegate: ColumnLayout {
                    id: sec
                    Layout.fillWidth: true; spacing: 8
                    readonly property var info: modelData
                    RowLayout { spacing: 10
                        Text { textFormat: Text.PlainText; text: app.th.up(sec.info.title); font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.Bold; color: app.th.text }
                        Text { textFormat: Text.PlainText; text: sec.info.note; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted } }
                    GridLayout {
                        id: grid
                        Layout.fillWidth: true; columnSpacing: 10; rowSpacing: 10
                        columns: Math.max(1, Math.min(5, Math.floor((col.width + 10) / 230)))
                        Repeater {
                            model: sec.info.apps
                            delegate: Rectangle {
                                id: tile
                                readonly property var a: modelData
                                readonly property bool ready: a.kind === "ready" && !a.installing
                                readonly property bool open: aa.menuFor === a.id
                                z: open ? 5 : 0
                                Layout.fillWidth: true; Layout.preferredWidth: 220; implicitHeight: 74
                                Layout.maximumWidth: (col.width - (grid.columns - 1) * 10) / grid.columns
                                radius: app.th.cardRadius; color: ready ? "transparent" : app.th.card
                                border.width: 1; border.color: open ? app.th.primary : (tma.containsMouse ? app.th.accent : app.th.line)
                                MouseArea { id: tma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                            onClicked: aa.openIt(tile.a); Accessible.name: tile.ready ? tile.a.name + ", not on this computer yet" : "Open " + tile.a.name }
                                RowLayout {
                                    anchors.fill: parent; anchors.margins: 10; spacing: 10
                                    Rectangle { implicitWidth: 40; implicitHeight: 40; radius: app.th.helm ? 2 : 10
                                                color: tile.ready || app.th.helm ? "transparent" : app.th.soft
                                                border.width: tile.ready || app.th.helm ? 1 : 0; border.color: app.th.line
                                        LineIcon { anchors.centerIn: parent; width: 22; height: 22; name: tile.a.icon
                                                   ink: tile.ready ? app.th.muted : (tile.a.kind === "os" ? app.th.primary : app.th.text) } }
                                    ColumnLayout { Layout.fillWidth: true; spacing: 2
                                        RowLayout { spacing: 6; Layout.fillWidth: true
                                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: tile.a.name
                                                   font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
                                            Rectangle { visible: !!tile.a.running; implicitWidth: 8; implicitHeight: 8; radius: 4; color: app.th.good
                                                        ToolTip.visible: rdma.containsMouse; ToolTip.text: "Running"
                                                        MouseArea { id: rdma; anchors.fill: parent; hoverEnabled: true } } }
                                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; maximumLineCount: 2; wrapMode: Text.Wrap
                                               text: tile.a.installing ? "Adding from Flathub" : tile.ready ? tile.a.detail + " · " + tile.a.size_mb + " MB" : aa.liveDetail(tile.a)
                                               font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                                    }
                                    Btn { visible: tile.ready; small: true; text: "Add"; onClicked: aa.openIt(tile.a) }
                                    Rectangle {
                                        visible: !tile.ready && !tile.a.installing
                                        implicitWidth: 28; implicitHeight: 28; radius: app.th.radius
                                        color: tile.open ? app.th.soft : (dma.containsMouse ? app.th.hover : "transparent")
                                        Text { anchors.centerIn: parent; text: "⋯"; font.pixelSize: app.fs(16); font.weight: Font.Bold; color: app.th.text }
                                        MouseArea { id: dma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                                    Accessible.name: "More for " + tile.a.name
                                                    onClicked: { if (aa.shutId === tile.a.id && Date.now() - aa.shutAt < 400) return; aa.menuFor = tile.open ? "" : tile.a.id } }
                                    }
                                }
                                onOpenChanged: if (open) aa.placeMenu(tile, (index % grid.columns) >= grid.columns - 2 && grid.columns > 2)
                            }
                        }
                    }
                }
            }
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap; text: (aa.info && aa.info.note) || ""
                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
        }
    }
    // Undo after an AI-use change
    Rectangle {
        visible: !!aa.undoAi
        anchors.horizontalCenter: parent.horizontalCenter; anchors.bottom: parent.bottom; anchors.bottomMargin: 16
        width: urow.implicitWidth + 28; height: urow.implicitHeight + 16; radius: app.th.radius; color: app.th.text
        RowLayout { id: urow; anchors.centerIn: parent; spacing: 12
            Text { textFormat: Text.PlainText; text: aa.undoAi ? "AI use of " + aa.undoAi.name + ": " + aa.aiWords[aa.undoAi.now] + "." : ""
                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.bg }
            Text { text: "Undo"; font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.Bold; color: app.th.bg; font.underline: true
                   MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                               onClicked: { var u = aa.undoAi; aa.undoAi = null; var t = aa.apps.filter(function(x) { return x.id === u.id })[0]; if (t) aa.setAi(t, u.was, true) } } } }
    }
    // the dots menu, one for the page, placed under the tile (or above it near the bottom)
    Popup {
        id: dots
        parent: T.Overlay.overlay
        padding: 8; width: 300
        readonly property real winH: parent ? parent.height : 800
        readonly property real winW: parent ? parent.width : 1280
        x: Math.max(8, Math.min(winW - width - 8, aa.mLeft ? aa.mx + aa.mw - width : aa.mx))
        y: (aa.my + aa.mh + 4 + height <= winH - 8) ? aa.my + aa.mh + 4 : Math.max(8, aa.my - height - 4)
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        onClosed: { aa.shutId = aa.menuFor; aa.shutAt = Date.now(); aa.menuFor = "" }
        background: Rectangle { color: app.th.card; radius: app.th.cardRadius; border.width: 1; border.color: app.th.line }
        contentItem: ColumnLayout {
                spacing: 6
                Text { textFormat: Text.PlainText; visible: (aa.menuApp || {}).kind !== "os"; text: (aa.menuApp || {}).source || ""; font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                Btn { Layout.fillWidth: true; kind: "ghost"; text: (aa.menuApp || {}).pinned ? "Unpin from Deck" : "Pin to Deck"; onClicked: aa.pin(aa.menuApp) }
                ColumnLayout { visible: (aa.menuApp || {}).kind !== "os"; Layout.fillWidth: true; spacing: 4
                    Text { text: "AI can use it"; font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
                    SegPick { visible: !(aa.menuApp || {}).ai_fixed; small: true; value: (aa.menuApp || {}).ai || "ask"
                              options: [["allow", "Allowed"], ["ask", "Asks first"], ["never", "Never"]]
                              onPicked: function(v) { aa.setAi(aa.menuApp, v) } }
                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
                           text: (aa.menuApp || {}).ai_fixed ? "It runs in Terminal, so the AI follows your rules in Terminal commands. Opening it asks you first."
                               : (aa.menuApp || {}).ai === "allow" ? "The AI opens " + (aa.menuApp || {}).name + " and works in it when you ask. The amber light shows while it does."
                               : (aa.menuApp || {}).ai === "never" ? "The AI never opens or controls " + (aa.menuApp || {}).name + "."
                               : "The AI asks you each time before it opens or types in " + (aa.menuApp || {}).name + "." }
                    Btn { visible: !!(aa.menuApp || {}).ai_fixed; small: true; kind: "ghost"; text: "Terminal commands"; onClicked: { aa.menuFor = ""; app.openSettings("commands") } }
                }
                Btn { visible: (aa.menuApp || {}).kind !== "os"; Layout.fillWidth: true; kind: "ghost"; text: "What it can reach"; onClicked: aa.reach(aa.menuApp) }
                Btn { visible: !!(aa.menuApp || {}).can_remove; Layout.fillWidth: true; kind: "ghost"; text: "Remove…"; onClicked: aa.removeIt(aa.menuApp) }
                Text { textFormat: Text.PlainText; visible: !(aa.menuApp || {}).can_remove && !!(aa.menuApp || {}).no_remove; Layout.fillWidth: true; wrapMode: Text.Wrap; text: (aa.menuApp || {}).no_remove || ""
                       font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            }
    }
    // the Add box: size, source, sandbox, reach, AI use, before anything downloads
    Popup {
        id: addBox
        parent: T.Overlay.overlay
        modal: true; focus: true
        width: Math.min(480, (parent ? parent.width : 520) - 40)
        x: parent ? (parent.width - width) / 2 : 0; y: parent ? (parent.height - height) / 4 : 0
        background: Rectangle { color: app.th.card; radius: app.th.radius; border.width: 1; border.color: app.th.line }
        contentItem: ColumnLayout {
            spacing: 10
            RowLayout { spacing: 10
                LineIcon { width: 28; height: 28; name: aa.addApp ? aa.addApp.icon : "apps" }
                ColumnLayout { spacing: 0
                    Text { textFormat: Text.PlainText; text: aa.addApp ? "Add " + aa.addApp.name + "?" : ""; font.family: app.th.font; font.pixelSize: app.fs(16); font.weight: Font.Bold; color: app.th.text }
                    Text { textFormat: Text.PlainText; text: aa.addApp ? aa.addApp.detail : ""; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted } } }
            GridLayout { columns: 2; columnSpacing: 14; rowSpacing: 6; Layout.fillWidth: true
                Repeater {
                    model: aa.addApp ? [["Download", "about " + aa.addApp.size_mb + " MB"], ["Comes from", "Flathub, the Flatpak app store"],
                                        ["Runs", "Walled off in its own sandbox, as you"], ["It asks to reach", aa.addApp.reach || "—"],
                                        ["AI can use it", "Asks you first each time. You can change it in the dots button."]] : []
                    delegate: Item { Layout.columnSpan: 2; Layout.fillWidth: true; implicitHeight: arow.implicitHeight
                        RowLayout { id: arow; width: parent.width; spacing: 14
                            Text { textFormat: Text.PlainText; Layout.preferredWidth: 120; text: modelData[0]; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap; text: modelData[1]; font.family: app.th.font; font.pixelSize: app.fs(13)
                                   color: index === 3 && aa.addApp && aa.addApp.wide ? app.th.amber : app.th.text } } }
                }
            }
            RowLayout { Layout.fillWidth: true; spacing: 8
                Item { Layout.fillWidth: true }
                Btn { text: "Cancel"; onClicked: addBox.close() }
                Btn { kind: "primary"; text: aa.addApp ? "Add " + aa.addApp.name : "Add"; onClicked: aa.confirmAdd() } }
        }
    }
}
