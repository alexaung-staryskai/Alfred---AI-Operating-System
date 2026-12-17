import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Apps inventory: every app on this computer and every AI model, who installed it, the account it runs as, its files
// with their owner and permissions, the libraries it needs and the kernel parts it reaches. Read from the system's
// own records by the service (GET /api/apps, /api/apps/models). Open starts an app; Remove asks first on a card,
// and apps that came with Svareon can't be removed. Export list writes an SBOM (CycloneDX) to ~/Documents.
//   left AppsList · middle AppsSankey · right AppsDetails
// The "Get apps" tab (AppsGet, GET /api/apps/catalogue) lists the curated apps that aren't installed yet, each with
// "Install from Flathub" (POST /api/launch: a task that waits for your OK on the Desk).
Item {
    id: ap
    property string tab: app.appsTab === "models" ? "models" : app.appsTab === "get" ? "get" : "apps"
    property var inv: null               // GET /api/apps
    property var mdl: null               // GET /api/apps/models
    property var cat: null               // GET /api/apps/catalogue (the curated apps, for Get apps)
    property bool catFailed: false
    property string q: ""
    property string src: "all"
    property bool showSystem: true       // "Show apps that came with Svareon"
    property string sel: ""
    property var details: ({})           // GET /api/apps/<id>, by id
    property string saved: ""            // where the last Export put the list
    property bool loading: false

    function load() {
        loading = true
        app.api("GET", "/api/apps", null, function(o, code) { loading = false; if (code === 200 && o && o.apps) ap.inv = o })
        app.api("GET", "/api/apps/models", null, function(o, code) { if (code === 200 && o && o.models) ap.mdl = o })
        loadCat()
    }
    function loadCat() {
        app.api("GET", "/api/apps/catalogue", null, function(o, code) {
            if (code === 200 && o && o.apps) { ap.cat = o; ap.catFailed = false } else if (code === 404) ap.catFailed = true
        })
    }
    readonly property bool isG: tab === "get"
    readonly property int getCount: ap.cat ? (ap.cat.not_installed || 0) : 0
    onVisibleChanged: if (visible) { load(); if (app.appsPick !== "") { sel = "a-" + app.appsPick; app.appsPick = "" } }
    Component.onCompleted: if (visible) load()
    function setTab(t) { tab = t; app.appsTab = t; sel = ""; src = "all"; q = "" }

    readonly property bool isM: tab === "models"
    readonly property var cur: isM ? (mdl || {}) : (inv || {})
    readonly property var all: {
        var l = ((isM ? (cur.models || []) : (cur.apps || [])) || []).slice()
        if (!isM) l.sort(function(a, b) { return ((a.by === "you") === (b.by === "you")) ? a.name.toLowerCase().localeCompare(b.name.toLowerCase()) : (a.by === "you" ? -1 : 1) })
        return l
    }
    readonly property var view: all.filter(function(a) { return showSystem || a.by !== "system" })
    readonly property var shown: {
        var ql = q.toLowerCase()
        return view.filter(function(a) {
            return (src === "all" || a.source === src) &&
                   (!ql || a.name.toLowerCase().indexOf(ql) >= 0 || String(a.pkg || a.version || "").toLowerCase().indexOf(ql) >= 0)
        })
    }
    readonly property string selApp: sel.length > 2 && (sel.charAt(0) === "a" || sel.charAt(0) === "p") ? sel.substring(2) : ""
    // the diagram: the list as filtered, as many as fit, the picked one always among them
    readonly property int fitN: Math.max(3, Math.floor((sankey.height - 40) / 34))
    readonly property var graphApps: {
        var l = shown.slice(0, fitN)
        if (selApp && !l.some(function(a) { return a.id === selApp })) {
            var hit = all.filter(function(a) { return a.id === selApp })[0]
            if (hit) l = l.slice(0, fitN - 1).concat([hit])
        }
        return l
    }
    readonly property string effSel: sel !== "" ? sel : (shown.length ? "a-" + shown[0].id : "")
    onEffSelChanged: fetchDetail()
    function fetchDetail() {
        var k = effSel.charAt(0), id = effSel.substring(2)
        if (isM || (k !== "a" && k !== "p") || !id || details[id]) return
        app.api("GET", "/api/apps/" + id, null, function(o, code) {
            if (code === 200 && o && o.id) { var d = ap.details; d[o.id] = o; ap.details = d; ap.detailsChanged() }
        })
    }
    readonly property var usersShown: {
        var u = {}
        graphApps.forEach(function(a) { (a.chains || []).forEach(function(c) { u[c[0]] = true }) })
        return Object.keys(u).length
    }
    readonly property var depsShown: {
        var u = {}
        graphApps.forEach(function(a) { (a.chains || []).forEach(function(c) { u[c[1] || "self"] = true }) })
        return Object.keys(u).length
    }
    readonly property int youCount: all.filter(function(a) { return a.by === "you" }).length
    readonly property string checkedAt: cur.checked ? Qt.formatTime(new Date(cur.checked * 1000), "hh:mm") : ""

    function openApp(a) {
        app.api("POST", "/api/apps/" + a.id + "/open", {}, function(o, code) { if (code === 200) app.say("Opened " + a.name + ".") })
    }
    function removeApp(a) {
        app.api("POST", "/api/apps/" + a.id + "/remove", {}, function(o, code) {
            if (code === 200) {
                app.say("Removing " + a.name + " waits for your OK on the card.")
                app.refresh(); cardTimer.start()
            }
        })
    }
    Timer { id: cardTimer; interval: 900; onTriggered: if (app.richPending.length) app.openApprovals() }
    function exportList() {
        app.api("POST", "/api/apps/export", {}, function(o, code) {
            if (code === 200 && o && o.path) {
                ap.saved = o.shown || o.path
                app.say("Saved the list (" + o.components + " parts, CycloneDX SBOM) to " + ap.saved)
            }
        })
    }
    // a fresh look after a removal finishes
    readonly property string removals: (app.st.tasks || []).filter(function(t) { return t.kind === "app_remove" })
                                        .map(function(t) { return t.id + t.status }).join(",")
    onRemovalsChanged: if (visible && inv) reloadTimer.restart()
    readonly property string installs: (app.st.tasks || []).filter(function(t) { return t.kind === "install" })
                                        .map(function(t) { return t.id + t.status }).join(",")
    onInstallsChanged: if (visible) catTimer.restart()
    Timer { id: catTimer; interval: 800; onTriggered: { ap.loadCat(); if (ap.inv) { ap.details = ({}); ap.load() } } }
    Timer { id: reloadTimer; interval: 1500; onTriggered: { ap.details = ({}); ap.load() } }

    // ---------------------------------------------------------------- header
    Rectangle {
        id: header
        width: parent.width; height: 64; color: "transparent"
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: app.th.line }
        RowLayout {
            anchors.fill: parent; anchors.leftMargin: 20; anchors.rightMargin: 20; spacing: 14
            ColumnLayout {
                Layout.fillWidth: true; Layout.minimumWidth: 120; spacing: 2
                RowLayout {
                    spacing: 12
                    Text { textFormat: Text.PlainText; text: app.th.up(ap.width < 1000 ? "Apps" : "Apps inventory"); font.family: app.th.font; font.pixelSize: app.fs(app.th.helm ? 17 : 18.5)
                           font.weight: Font.Bold; font.letterSpacing: app.th.caps ? 1.6 : 0; color: app.th.text }
                    Row {
                        spacing: 4
                        Repeater {
                            model: [["apps", "Apps", ((ap.inv || {}).apps || []).length],
                                    ["models", ap.width < 1000 ? "Models" : "AI models", ((ap.mdl || {}).models || []).length],
                                    ["get", ap.width < 1000 ? "Get" : "Get apps", ap.getCount]]
                            delegate: Rectangle {
                                readonly property bool on: ap.tab === modelData[0]
                                width: tl.implicitWidth + 20; height: 26; radius: app.th.radius
                                color: on ? app.th.primary : (tma.containsMouse ? app.th.hover : app.th.card)
                                border.width: 1; border.color: on ? app.th.primary : app.th.line
                                Text { textFormat: Text.PlainText; id: tl; anchors.centerIn: parent; text: app.th.up(modelData[1]) + " " + modelData[2]
                                       font.family: app.th.font; font.pixelSize: app.fs(11.5); font.weight: Font.DemiBold
                                       font.letterSpacing: app.th.caps ? 0.8 : 0; color: parent.on ? app.th.inkAccent : app.th.text }
                                MouseArea { id: tma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                            onClicked: ap.setTab(modelData[0]) }
                            }
                        }
                    }
                }
                Text { textFormat: Text.PlainText;
                    Layout.fillWidth: true; elide: Text.ElideRight
                    text: ap.isG ? (ap.cat ? (ap.getCount ? ap.getCount + (ap.getCount === 1 ? " app" : " apps") + " to add · " : "Nothing to add · ")
                                             + "installs come from Flathub and wait for your OK on the Desk" : "Apps you can add to this computer")
                          : !ap.cur.checked ? (ap.loading ? "Reading the system's records…" : "The list isn't here yet.")
                          : ap.view.length + (ap.isM ? " models · " + ap.youCount + " added by you · " : " apps · " + ap.youCount + " installed by you · ")
                            + ap.usersShown + (ap.usersShown === 1 ? " account · " : " accounts · ") + ap.depsShown
                            + (ap.isM ? (ap.depsShown === 1 ? " runtime shown" : " runtimes shown") : (ap.depsShown === 1 ? " dependency shown" : " dependencies shown"))
                            + " · checked " + ap.checkedAt + " today" + (ap.saved ? " · list saved to " + ap.saved : "")
                    font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
                }
            }
            Switch2 { visible: !ap.isG; on: ap.showSystem; onToggled: ap.showSystem = !ap.showSystem }
            Text { textFormat: Text.PlainText;
                visible: !ap.isG
                Layout.maximumWidth: ap.width < 1000 ? 120 : 300; elide: Text.ElideRight
                text: ap.width < 1000 ? "Show Svareon " + (ap.isM ? "models" : "apps") : "Show " + (ap.isM ? "models" : "apps") + " that came with Svareon"
                font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: ap.showSystem = !ap.showSystem }
            }
            Btn { visible: !ap.isG; text: ap.width < 900 ? "Export (SBOM)" : "Export list (SBOM)"; onClicked: ap.exportList() }
        }
    }

    // ---------------------------------------------------------------- body
    readonly property int listW: width >= 1600 ? 250 : width >= 1200 ? 220 : width >= 1000 ? 200 : 170
    readonly property int detW: width >= 1600 ? 340 : width >= 1200 ? 280 : width >= 1000 ? 250 : 220
    AppsGet {
        visible: ap.isG
        anchors.top: header.bottom; anchors.bottom: parent.bottom; anchors.left: parent.left; anchors.right: parent.right
        cat: ap.cat; failed: ap.catFailed
        onReload: ap.loadCat()
    }
    AppsList {
        id: list
        visible: !ap.isG
        anchors.top: header.bottom; anchors.bottom: parent.bottom; anchors.left: parent.left
        width: ap.listW
        items: ap.shown; noun: ap.isM ? "models" : "apps"; query: ap.q; src: ap.src
        sources: ap.isM ? [["all", "All"], ["On this PC", "On this PC"], ["Cloud", "Cloud"]]
                        : [["all", "All"], ["Flatpak", "Flatpak"], ["apt", "apt"], [".deb file", ".deb"]]
        current: ap.effSel.charAt(0) === "a" ? ap.effSel.substring(2) : ""
        onSearched: function(v) { ap.q = v }
        onSourcePicked: function(v) { ap.src = v }
        onPicked: function(id) { ap.sel = "a-" + id }
        Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: app.th.line }
    }
    Item {
        id: mid
        visible: !ap.isG
        anchors.top: header.bottom; anchors.bottom: parent.bottom; anchors.left: list.right; anchors.right: det.left
        AppsSankey {
            id: sankey
            x: 10; y: 10; width: parent.width - 20; height: parent.height - 10 - hint.height - 6
            apps: ap.graphApps; models: ap.isM; sel: ap.effSel
            users: ap.cur.users || ({}); deps: ap.cur.deps || ({}); kernel: ap.cur.kernel || ({})
            kernelVersion: ap.cur.kernel_version || ""
            onPicked: function(id) { ap.sel = id }
        }
        Text { textFormat: Text.PlainText;
            id: hint
            anchors.bottom: parent.bottom; anchors.bottomMargin: 6; x: 18; width: parent.width - 30
            elide: Text.ElideRight; maximumLineCount: 2; wrapMode: Text.Wrap
            text: (ap.shown.length > ap.graphApps.length ? "Showing " + ap.graphApps.length + " of " + ap.shown.length + ". Search or pick a source to see others. " : "")
                  + "Click any bar to follow it. Grey lines under a name show groups or owner and permissions. Hover a bar for its full path."
            font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted
        }
        Text { textFormat: Text.PlainText;
            visible: ap.graphApps.length === 0 && !!ap.cur.checked
            anchors.centerIn: parent
            text: "No " + (ap.isM ? "models" : "apps") + " match."
            font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted
        }
    }
    AppsDetails {
        id: det
        visible: !ap.isG
        anchors.top: header.bottom; anchors.bottom: parent.bottom; anchors.right: parent.right
        width: ap.detW
        sel: ap.effSel; items: ap.all
        detail: ap.details[ap.selApp || ap.effSel.substring(2)] || null
        users: ap.cur.users || ({}); deps: ap.cur.deps || ({}); kernel: ap.cur.kernel || ({})
        kernelVersion: ap.cur.kernel_version || ""
        onOpenApp: function(a) { ap.openApp(a) }
        onRemoveApp: function(a) { ap.removeApp(a) }
        onChangePermissions: function(a) { app.page = "access" }
    }
}
