import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// First run: no model yet. Also the time zone: the live system starts on UTC, so the first screen says which zone the
// clock uses (the service's best offline guess) and lets you pick yours (step "tz": a searchable list).
// v0.7: "Don't show this again" beside Look around first, and a close ×. Closing with the box ticked saves
// welcome_hidden in the settings, so it stays closed at every start; Settings, Help, Show welcome screen brings it back.
Panel {
    id: w
    property bool hideNext: false        // the box on screen
    function closeIt() {
        if (w.hideNext) app.api("POST", "/api/settings", { welcome_hidden: true }, function() { app.refresh() })
        app.welcomeDismissed = true; app.welcomeForced = false; w.hideNext = false; w.step = ""
    }
    property var cat: []
    property var tz: null                // GET /api/timezone
    property string step: ""             // "" | "tz"
    property string tzBusy: ""
    glow: true
    // v0.8.2 DK-1: the list is replaced only when the catalogue changed (it was rebuilt every second)
    function load() { app.api("GET", "/api/models", null, function(o) { if (o && JSON.stringify(o.catalogue) !== JSON.stringify(w.cat)) w.cat = o.catalogue }) }
    function loadTz() { app.api("GET", "/api/timezone", null, function(o, code) { if (code === 200 && o && o.zone) w.tz = o }) }
    onVisibleChanged: if (visible) loadTz()
    Component.onCompleted: loadTz()
    function setTz(zone) {
        w.tzBusy = zone
        app.api("POST", "/api/timezone", { zone: zone, from: "welcome" }, function(o, code) {
            w.tzBusy = ""
            if (code === 200 && o && o.ok) { app.say(o.words); w.step = ""; w.loadTz(); app.refresh() }
        })
    }
    readonly property var tzShown: !w.tz ? null : (w.tz.chosen ? { zone: w.tz.zone, label: w.tz.label, offset_words: w.tz.offset_words }
                                                                : w.tz.guess)
    readonly property bool tzIsUtc: !!w.tzShown && w.tzShown.label === "UTC"
    // every second only while a download runs (its progress), else every 5 s
    Timer { interval: (app.st.downloads || []).length ? 1000 : 5000; running: w.visible; repeat: true; triggeredOnStart: true; onTriggered: w.load() }
    pad: app.height < 700 ? 18 : 26
    // On a short screen (800x600) the list scrolls inside the window, so the window never runs off the screen.
    Column {
    width: parent.width; spacing: app.height < 700 ? 8 : 12
    Flickable {
        id: wf
        width: parent.width
        height: Math.min(wcol.implicitHeight, Math.max(200, app.height - 40 - w.pad * 2 - (lookBtn.visible ? lookBtn.height + parent.spacing : 0)))
        contentHeight: wcol.implicitHeight
        clip: true; boundsBehavior: Flickable.StopAtBounds
        ScrollIndicator.vertical: ScrollIndicator { active: wf.contentHeight > wf.height }
    ColumnLayout {
        id: wcol
        width: wf.width - (wf.contentHeight > wf.height ? 8 : 0); spacing: app.height < 700 ? 10 : 14
        Text { Layout.fillWidth: true; Layout.rightMargin: 36; wrapMode: Text.WordWrap
               text: "Welcome to Svareon"; font.family: app.th.font; font.pixelSize: app.fs(26); font.weight: Font.Bold; color: app.th.text }
        // ---- step "tz": pick the time zone
        Text { visible: w.step === "tz"; Layout.fillWidth: true; wrapMode: Text.WordWrap
               text: "Pick your time zone. The clock, reminders and History use it. It's set for the whole computer and kept when you install Svareon to a disk."
               font.family: app.th.font; font.pixelSize: app.fs(15); color: app.th.text }
        TzPicker {
            id: tzPick
            visible: w.step === "tz"
            Layout.fillWidth: true
            listHeight: Math.max(160, Math.min(300, app.height - 380))
            zones: w.tz ? (w.tz.zones || []) : []
            current: w.tzShown ? w.tzShown.zone : ""
            busy: w.tzBusy
            onPicked: function(zone) { w.setTz(zone) }
        }
        RowLayout {
            visible: w.step === "tz"
            Layout.fillWidth: true; spacing: 8
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: "Click a row to use it. You can change it later in Settings, Display."
                   font.family: app.th.font; font.pixelSize: app.fs(12.5); color: app.th.muted }
            Btn { text: "Back"; kind: "ghost"; onClicked: w.step = "" }
        }
        // ---- the first screen
        Rectangle {
            visible: w.step === "" && !!w.tzShown
            Layout.fillWidth: true; implicitHeight: tzRow.implicitHeight + 20
            radius: app.th.radius; color: app.th.soft; border.width: 1; border.color: app.th.line
            RowLayout {
                id: tzRow
                anchors.left: parent.left; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                anchors.leftMargin: 12; anchors.rightMargin: 12; spacing: 10
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 2
                    Text { Layout.fillWidth: true; elide: Text.ElideRight
                           text: !w.tzShown ? "" : (!w.tz.chosen && w.tzIsUtc) ? "Time zone not set yet"
                                 : "Time zone: " + w.tzShown.label + (w.tzIsUtc ? "" : " (" + w.tzShown.offset_words + ")")
                           font.family: app.th.font; font.pixelSize: app.fs(14.5); font.weight: Font.DemiBold; color: app.th.text }
                    Text { Layout.fillWidth: true; wrapMode: Text.WordWrap
                           text: !w.tz ? "" : w.tz.chosen ? "The clock shows your time. It's " + w.tz.time_words + " now."
                                 : w.tzIsUtc ? "The clock shows UTC, the time with no time zone. Pick yours so times are right."
                                 : w.tz.guess.why + " Use it, or pick another."
                           font.family: app.th.font; font.pixelSize: app.fs(12.5); color: w.tz && !w.tz.chosen && w.tzIsUtc ? app.th.amberText : app.th.muted }
                }
                Btn { visible: !!w.tz && !w.tz.chosen && !w.tzIsUtc; small: true; kind: "primary"
                      text: w.tzBusy ? "Setting…" : "Use " + (w.tzShown ? w.tzShown.label.split(",")[0] : "")
                      onClicked: if (!w.tzBusy) w.setTz(w.tzShown.zone) }
                Btn { small: true; kind: !!w.tz && !w.tz.chosen && w.tzIsUtc ? "primary" : "normal"
                      text: !!w.tz && w.tz.chosen ? "Change" : w.tzIsUtc ? "Pick time zone" : "Pick another"
                      onClicked: { w.step = "tz"; tzPick.focusSearch() } }
            }
        }
        Text { visible: w.step === ""; Layout.fillWidth: true; wrapMode: Text.WordWrap
               text: "The assistant runs on this computer, with no cloud. It needs a model first. Qwen3.5 4B is the default: about 3 GB to download, and it runs on 8 GB of memory."
               font.family: app.th.font; font.pixelSize: app.fs(15); color: app.th.text }
        Repeater {
            model: w.step === "" ? w.cat.filter(function(m) { return m.id !== "qwen3.5-9b" }) : []
            delegate: ModelOffer { Layout.fillWidth: true; m: modelData; onChanged: w.load() }
        }
        Text { visible: w.step === ""; Layout.fillWidth: true; wrapMode: Text.WordWrap
               text: "No internet? Copy model files (ending in .gguf) to a USB drive named AIOS-MODELS and plug it in." + (app.st.live ? " To keep models after a restart, install to a disk or set up a data disk in Settings." : "")
               font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
    }
    }
    Rectangle { visible: lookBtn.visible; width: parent.width; height: 1; color: app.th.line }
    RowLayout {
        id: lookBtn; visible: w.step === ""; width: parent.width; spacing: 12
        Tick { id: hideTick; text: "Don't show this again"; checked: w.hideNext; onToggled: w.hideNext = checked }
        Item { Layout.fillWidth: true }
        Btn { text: "Look around first"; kind: "ghost"; onClicked: w.closeIt() }
    }
    Text { visible: lookBtn.visible && w.hideNext; width: parent.width; wrapMode: Text.WordWrap
           text: "It won't open at start-up once you close it. You can open it again from Help in the menu."
           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
    }
    // the close ×, top right
    Rectangle {
        x: w.width - width - 12; y: 12
        parent: w; z: 5
        width: 32; height: 32; radius: 16
        color: xma.containsMouse ? app.th.hover : "transparent"
        Accessible.role: Accessible.Button; Accessible.name: "Close welcome screen"
        LineIcon { anchors.centerIn: parent; width: 14; height: 14; name: "close"; ink: app.th.muted }
        MouseArea { id: xma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: w.closeIt() }
        ToolTip.visible: xma.containsMouse; ToolTip.text: "Close"; ToolTip.delay: 500
    }
}
