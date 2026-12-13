import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import QtQuick.Templates as T

Item {
    id: sp
    property var d: ({ connectors: [], skills: [], storage: { candidates: [] }, system: {}, gpu: { cards: [] },
                       install: { live: false, targets: [] }, memory: { counts: {} } })
    function load() { app.api("GET", "/api/settings", null, function(o) { if (o) sp.d = o }) }
    function save(k, v) {
        var b = {}; b[k] = v
        app.api("POST", "/api/settings", b, function(o, code) {
            if (code !== 200) app.say((o && o.error) || "Couldn't save that")
            else if (o.restart_model) app.say("Saved. Reload the model to use it.")
            sp.load(); app.refresh()
        })
    }
    function task(path, body) {
        app.api("POST", path, body, function(o, code) {
            if (code === 200) { app.page = "desk"; app.refresh() } else app.say((o && o.error) || "That didn't work")
        })
    }
    // How long the action log keeps its rows (0: for ever). The service's default is a year.
    property int logDaysPicked: -1
    readonly property int logDays: logDaysPicked >= 0 ? logDaysPicked : (sp.d.action_log_days !== undefined ? sp.d.action_log_days : 2557)
    property var net: ({ ok: false, wired: [], wifi: [] })
    property bool netBusy: false
    property string keyMsg: ""
    property string keyProv: ""
    readonly property string tab: ["network", "display", "ai", "appearance", "storage", "privacy"].indexOf(app.settingsTab) >= 0 ? app.settingsTab : "network"
    readonly property var cl: app.st.cloud || ({ providers: [] })
    property var disp: ({ outputs: [], scales: [], pending: null })
    property int dispLeft: 0
    function loadDisp() { app.api("GET", "/api/display", null, function(o) { if (o) { sp.disp = o; sp.dispLeft = o.pending ? o.pending.seconds : 0 } }) }
    function tryDisp(out, mode, scale) {
        var b = { output: out }; if (mode) b.mode = mode; if (scale !== undefined && scale !== null) b.scale = scale
        app.api("POST", "/api/display", b, function(o, code) { if (code === 200) sp.dispLeft = o.revert_in; sp.loadDisp() })
    }
    function dispAct(what) { app.api("POST", "/api/display/" + what, {}, function() { sp.dispLeft = 0; sp.loadDisp() }) }
    Timer { interval: 1000; repeat: true; running: sp.dispLeft > 0
            onTriggered: { sp.dispLeft -= 1; if (sp.dispLeft <= 0) sp.loadDisp() } }
    onTabChanged: if (tab === "display") loadDisp()
    function loadNet() { app.api("GET", "/api/network", null, function(o) { if (o) sp.net = o }) }
    // Keep the Network tab current (a cable pulled, a network that joins later).
    Timer { interval: 5000; repeat: true; running: sp.visible && sp.tab === "network" && !sp.netBusy; onTriggered: sp.loadNet() }
    function netDo(act, body) {
        sp.netBusy = true
        app.api("POST", "/api/network/" + act, body, function(o, code) {
            sp.netBusy = false
            if (code !== 200) app.say((o && o.error) || "The network didn't answer")
            sp.loadNet(); app.refresh()
        })
    }
    function prov(id) { var ps = sp.cl.providers || []; for (var i = 0; i < ps.length; i++) if (ps[i].id === id) return ps[i]; return null }
    function provName(id) { var p = sp.prov(id); return p ? p.name.split(" (")[0] : id }
    function saveKey(id, key) {
        sp.keyMsg = key ? "Checking the key with " + sp.provName(id) + "…" : ""; sp.keyProv = id
        app.api("POST", "/api/cloud/key", { provider: id, key: key }, function(o, code) {
            if (code !== 200) sp.keyMsg = (o && o.error) || "The key couldn't be checked."
            else sp.keyMsg = key ? "Key works. Saved on this computer, readable only by your account." : "Key removed from this computer."
            app.refresh()
        })
    }
    onVisibleChanged: if (visible) { load(); loadNet(); if (tab === "display") loadDisp() }
    // Turning the sandbox off asks first; turning it on doesn't.
    function askSandboxOff() { sandboxAsk.open() }
    Popup {
        id: sandboxAsk
        parent: T.Overlay.overlay
        modal: true; focus: true
        width: Math.min(440, (parent ? parent.width : 480) - 40)
        x: parent ? (parent.width - width) / 2 : 0; y: parent ? (parent.height - height) / 3 : 0
        padding: 20
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        T.Overlay.modal: Rectangle { color: Qt.rgba(0, 0, 0, 0.35) }
        background: Rectangle { color: app.th.card; radius: app.th.cardRadius; border.width: 1; border.color: app.th.line }
        ColumnLayout {
            width: parent.width; spacing: 12
            Text { text: "Turn the sandbox off?"; font.family: app.th.font; font.pixelSize: app.fs(18); font.weight: Font.DemiBold; color: app.th.text }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap
                   text: "Commands the AI runs will no longer be boxed in. They can change any of your files and use the network. Turn the sandbox off?"
                   font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.amberText }
            RowLayout {
                Layout.fillWidth: true; spacing: 8
                Item { Layout.fillWidth: true }
                Btn { text: "Cancel"; kind: "ghost"; onClicked: sandboxAsk.close() }
                Btn { text: "Turn it off"; kind: "danger"; onClicked: { sandboxAsk.close(); sp.save("sandbox", false) } }
            }
        }
    }

    // Shortening the action log removes older entries for good, so it asks first; keeping longer doesn't.
    property int logAskDays: 0
    function logWords(d) { return d === 0 ? "for ever" : d === 30 ? "30 days" : d === 90 ? "90 days" : d === 365 ? "1 year" : d === 2557 ? "7 years" : d + " days" }
    function pickLogDays(d) {
        var cur = sp.logDays
        if (d !== 0 && (cur === 0 || d < cur)) { sp.logAskDays = d; logAsk.open() }
        else { sp.logDaysPicked = d; sp.save("action_log_days", d) }
    }
    Popup {
        id: logAsk
        parent: T.Overlay.overlay
        modal: true; focus: true
        width: Math.min(460, (parent ? parent.width : 480) - 40)
        x: parent ? (parent.width - width) / 2 : 0; y: parent ? (parent.height - height) / 3 : 0
        padding: 20
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        T.Overlay.modal: Rectangle { color: Qt.rgba(0, 0, 0, 0.35) }
        background: Rectangle { color: app.th.card; radius: app.th.cardRadius; border.width: 1; border.color: app.th.line }
        ColumnLayout {
            width: parent.width; spacing: 12
            Text { text: "Keep the action log for " + sp.logWords(sp.logAskDays) + "?"; font.family: app.th.font; font.pixelSize: app.fs(18); font.weight: Font.DemiBold; color: app.th.text }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap
                   text: "Entries older than " + sp.logWords(sp.logAskDays) + " will be removed for good as soon as you choose this, and they can't be brought back. "
                         + "If you need them for an audit or for tax records (often 5 to 7 years), export the log first from the Action log page."
                   font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.amberText }
            RowLayout {
                Layout.fillWidth: true; spacing: 8
                Item { Layout.fillWidth: true }
                Btn { text: "Cancel"; kind: "ghost"; onClicked: logAsk.close() }
                Btn { text: "Remove older entries"; kind: "danger"; onClicked: { logAsk.close(); sp.logDaysPicked = sp.logAskDays; sp.save("action_log_days", sp.logAskDays) } }
            }
        }
    }

    component Row2: RowLayout {
        property string label: ""
        default property alias rest: holder.data
        Layout.fillWidth: true; spacing: 8
        Text { text: parent.label; font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text; Layout.preferredWidth: 170; wrapMode: Text.WordWrap }
        RowLayout { id: holder; spacing: 6 }
        Item { Layout.fillWidth: true }
    }
    component Toggle: Rectangle {      // on/off switch
        id: sw
        property bool on: false
        signal toggled()
        implicitWidth: 44; implicitHeight: 26; radius: 13
        color: on ? app.th.primary : app.th.line
        Rectangle { width: 20; height: 20; radius: 10; y: 3; x: sw.on ? 21 : 3; color: "#ffffff" }
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: sw.toggled() }
    }
    component SwitchRow: RowLayout {   // a switch with its words beside it
        property string label: ""
        property string help: ""
        property bool on: false
        signal toggled()
        Layout.fillWidth: true; spacing: 12
        ColumnLayout { Layout.fillWidth: true; spacing: 2
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: parent.parent.label; font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; visible: text !== ""; text: parent.parent.help; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted } }
        Toggle { on: parent.on; onToggled: parent.toggled(); Layout.alignment: Qt.AlignTop }
    }
    component Note: Text {
        Layout.fillWidth: true; wrapMode: Text.WordWrap
        font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
    }

    ScrollView {
        anchors.fill: parent; anchors.margins: 18; clip: true
        contentWidth: availableWidth
        ColumnLayout {
            width: parent.width; spacing: 14
            PageTitle { title: "Settings" }
            Row {
                spacing: 4
                Repeater {
                    model: [["network", "Network"], ["display", "Display"], ["ai", "AI and models"], ["appearance", "Appearance"], ["storage", "Storage"], ["privacy", "Privacy and connectors"]]
                    delegate: Rectangle {
                        readonly property bool cur: sp.tab === modelData[0]
                        width: tl.implicitWidth + 28; height: 36; radius: app.th.radius
                        color: cur ? app.th.card : "transparent"
                        border.width: cur ? 1 : 0; border.color: app.th.line
                        Rectangle { visible: parent.cur; anchors.bottom: parent.bottom; anchors.horizontalCenter: parent.horizontalCenter
                                    width: parent.width - 16; height: 3; radius: 1; color: app.th.accent }
                        Text { id: tl; anchors.centerIn: parent; text: app.th.up(modelData[1]); font.family: app.th.font; font.pixelSize: app.fs(14)
                               font.weight: parent.cur ? Font.DemiBold : Font.Normal; color: parent.cur ? app.th.text : app.th.muted }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: app.settingsTab = modelData[0] }
                    }
                }
            }
            GridLayout {
                Layout.fillWidth: true; columns: width > 900 ? 2 : 1; columnSpacing: 14; rowSpacing: 14


                // ---- wired network
                Panel {
                    visible: sp.tab === "network"
                    Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; stripe: app.th.c3
                    ColumnLayout {
                        width: parent.width; spacing: 10
                        SectionHead { text: "Wired network"; block: app.th.c3 }
                        Note { visible: !sp.net.ok; color: app.th.text; font.pixelSize: app.fs(14); text: sp.net.error || "Checking the network…" }
                        Repeater {
                            model: sp.net.ok ? (sp.net.wired || []) : []
                            delegate: ColumnLayout {
                                Layout.fillWidth: true; spacing: 4
                                RowLayout { Layout.fillWidth: true; spacing: 8
                                    Rectangle { width: 10; height: 10; radius: 5; color: modelData.connected ? app.th.good : app.th.muted }
                                    Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text
                                           text: modelData.device + " · " + (modelData.connected ? "Connected" : !modelData.cable ? "No cable" : "Not connected") }
                                    Btn { small: true; kind: modelData.connected ? "normal" : "primary"; enabled2: !sp.netBusy && (modelData.connected || modelData.cable)
                                          text: modelData.connected ? "Disconnect" : "Connect"
                                          onClicked: sp.netDo(modelData.connected ? "wired-down" : "wired-up", { device: modelData.device }) } }
                                Note { text: modelData.connected ? "Address " + (modelData.ip || "not given yet")
                                             : !modelData.cable ? "Plug in a network cable, then press Connect." : "The cable is in. Press Connect to join." }
                            }
                        }
                        Note { visible: sp.net.ok && !(sp.net.wired || []).length; color: app.th.text; font.pixelSize: app.fs(14); text: "No wired network card found." }
                        SwitchRow {
                            visible: sp.net.ok
                            label: "Join the wired network at startup"
                            on: !!sp.net.wired_autojoin
                            help: sp.net.wired_autojoin ? "Agent-OS joins by itself when a cable is in and the network answers. If not, it starts offline and joins later when it can."
                                                        : "Agent-OS starts offline. Press Connect when you want the network."
                            onToggled: sp.netDo("wired-autojoin", { on: !sp.net.wired_autojoin })
                        }
                        Note { visible: sp.net.ok
                               text: "Internet: " + ({ full: "working", limited: "limited (the network answers, the internet doesn't)", portal: "the network wants you to sign in on a web page",
                                                       none: "not reachable", unknown: "not checked" }[sp.net.internet] || "not checked") }
                    }
                }

                // ---- Wi-Fi
                Panel {
                    visible: sp.tab === "network"
                    Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; stripe: app.th.c4
                    ColumnLayout {
                        width: parent.width; spacing: 10
                        SectionHead { text: "Wi-Fi"; block: app.th.c4 }
                        Note { visible: sp.net.ok && !(sp.net.wifi || []).length; color: app.th.text; font.pixelSize: app.fs(14)
                               text: "No Wi-Fi card found. In a virtual machine the network is always wired." }
                        SwitchRow {
                            visible: sp.net.ok && (sp.net.wifi || []).length > 0
                            label: "Wi-Fi"; on: !!sp.net.wifi_radio
                            help: { var w = (sp.net.wifi || []).filter(function(x) { return x.connected })[0]
                                    return !sp.net.wifi_radio ? "Off." : w ? "Connected to " + w.ssid + "." : "On, not connected." }
                            onToggled: sp.netDo("wifi-radio", { on: !sp.net.wifi_radio })
                        }
                        Btn { visible: sp.net.ok && (sp.net.wifi || []).length > 0 && !!sp.net.wifi_radio; small: true; text: "Choose network…"; onClicked: wifiMenu.open() }
                        Note { text: "Passwords for Wi-Fi networks are kept by the system's network service and are readable only by it." }
                    }
                }

                // ---- where the AI runs
                Panel {
                    visible: sp.tab === "ai"
                    Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; Layout.columnSpan: parent.columns; stripe: app.th.c1
                    ColumnLayout {
                        width: parent.width; spacing: 10
                        SectionHead { text: "Where the AI runs"; block: app.th.c1 }
                        Repeater {
                            model: [["local", "On this computer", "Private and works offline. Speed depends on this computer. This is the default."],
                                    ["cloud", "In the cloud, with your own key", "Uses Claude or ChatGPT through your own account. Faster and stronger, needs the internet, and the provider charges you for each use."]]
                            delegate: Rectangle {
                                readonly property bool cur: (sp.cl.mode || "local") === modelData[0]
                                Layout.fillWidth: true; implicitHeight: oc.implicitHeight + 20; radius: app.th.radius
                                color: cur ? Qt.rgba(app.th.primary.r, app.th.primary.g, app.th.primary.b, 0.08) : "transparent"
                                border.width: cur ? 2 : 1; border.color: cur ? app.th.primary : app.th.line
                                RowLayout { id: oc; x: 12; y: 10; width: parent.width - 24; spacing: 10
                                    Rectangle { width: 18; height: 18; radius: 9; color: "transparent"; border.width: 2; border.color: parent.parent.cur ? app.th.primary : app.th.muted
                                                Layout.alignment: Qt.AlignTop
                                                Rectangle { visible: parent.parent.parent.cur; anchors.centerIn: parent; width: 8; height: 8; radius: 4; color: app.th.primary } }
                                    ColumnLayout { Layout.fillWidth: true; spacing: 2
                                        Text { text: modelData[1]; font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
                                        Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: modelData[2]; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted } } }
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: sp.save("ai_mode", modelData[0]) }
                            }
                        }
                        ColumnLayout {
                            visible: sp.cl.mode === "cloud"
                            Layout.fillWidth: true; spacing: 10
                            Row2 { label: "Provider"
                                Repeater { model: sp.cl.providers || []
                                    Btn { small: true; text: modelData.name.split(" (")[0]; kind: sp.cl.provider === modelData.id ? "primary" : "normal"
                                          onClicked: { sp.keyMsg = ""; sp.save("cloud_provider", modelData.id) } } } }
                            // the chosen provider's key and model
                            ColumnLayout {
                                id: pv
                                readonly property var p: sp.prov(sp.cl.provider) || ({ models: [] })
                                Layout.fillWidth: true; spacing: 8
                                RowLayout { Layout.fillWidth: true; spacing: 6; visible: !pv.p.has_key
                                    Field { id: keyField; Layout.fillWidth: true; echoMode: TextInput.Password
                                            placeholder: "Paste your " + sp.provName(sp.cl.provider) + " API key" }
                                    Btn { small: true; kind: "primary"; text: "Check and save"; enabled2: keyField.value.trim() !== ""
                                          onClicked: { sp.saveKey(sp.cl.provider, keyField.value.trim()); keyField.value = "" } } }
                                RowLayout { Layout.fillWidth: true; spacing: 8; visible: !!pv.p.has_key
                                    Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text
                                           text: "Key" + (pv.p.key_hint ? " " + pv.p.key_hint : "") + " is saved on this computer, readable only by your account." }
                                    Btn { small: true; kind: "ghost"; text: "Remove key"; onClicked: sp.saveKey(sp.cl.provider, "") } }
                                Note { visible: sp.keyMsg !== "" && sp.keyProv === sp.cl.provider; text: sp.keyMsg; color: sp.keyMsg.indexOf("works") >= 0 ? app.th.good : app.th.amberText }
                                Row2 { visible: !!pv.p.has_key && (pv.p.models || []).length > 0; label: "Model"
                                    ComboBox {
                                        id: cm
                                        Layout.preferredWidth: 300
                                        model: (pv.p.models || []).map(function(m) { return m.name })
                                        currentIndex: (pv.p.models || []).map(function(m) { return m.id }).indexOf(pv.p.model)
                                        onActivated: function(i) { app.api("POST", "/api/cloud/model", { provider: sp.cl.provider, model: pv.p.models[i].id }, function() { app.refresh() }) }
                                    } }
                            }
                            Rectangle {
                                Layout.fillWidth: true; implicitHeight: wt.implicitHeight + 20; radius: app.th.radius
                                color: Qt.rgba(app.th.amber.r, app.th.amber.g, app.th.amber.b, 0.12); border.width: 1; border.color: app.th.amber
                                Text { id: wt; x: 12; y: 10; width: parent.width - 24; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.amberText
                                       text: "While cloud mode is on, a task's request, and any files, notes from memory and results from other tasks it uses, may be sent over the internet to "
                                             + sp.provName(sp.cl.provider) + ". "
                                             + (sp.cl.ask_files !== false ? "A task asks you first each time, before anything from this computer goes. "
                                                                          : "You switched off asking first below, so files, notes and results go without asking. ")
                                             + sp.provName(sp.cl.provider)
                                             + " charges your account for each use. Tasks that use the cloud show a cloud mark." }
                            }
                            SwitchRow { label: "Use the local model when the internet is down"; on: sp.cl.fallback !== false
                                        help: "Tasks keep going on this computer, slower, until the cloud answers again."
                                        onToggled: sp.save("cloud_fallback", !(sp.cl.fallback !== false)) }
                            SwitchRow { label: "Ask before files, notes or results go to the cloud"; on: sp.cl.ask_files !== false
                                        help: "A task shows an OK card before it sends files, command output, notes from memory or other tasks' results to " + sp.provName(sp.cl.provider) + "."
                                        onToggled: sp.save("cloud_ask_files", !(sp.cl.ask_files !== false)) }
                        }
                    }
                }


                // ---- display: resolution, scale and text size
                Panel {
                    visible: sp.tab === "display"
                    Layout.fillWidth: true; Layout.columnSpan: 2; Layout.alignment: Qt.AlignTop; stripe: app.th.c4
                    ColumnLayout {
                        width: parent.width; spacing: 10
                        SectionHead { text: "Screen"; block: app.th.c4 }
                        Note { visible: !!sp.disp.error || sp.disp.outputs.length === 0
                               text: sp.disp.error ? "Couldn't read the screens: " + sp.disp.error : "Looking for screens…" }
                        Rectangle {    // a new resolution is on trial: keep it, or it goes back by itself
                            visible: sp.dispLeft > 0
                            Layout.fillWidth: true; implicitHeight: kr.implicitHeight + 20; radius: app.th.radius
                            color: app.th.amberSoft; border.color: app.th.amber
                            RowLayout { id: kr; anchors.fill: parent; anchors.margins: 10; spacing: 10
                                Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: app.th.amberText
                                       font.family: app.th.font; font.pixelSize: app.fs(14)
                                       text: "Keep this resolution? It goes back in " + sp.dispLeft + " s if you do nothing." }
                                Btn { small: true; text: "Keep"; kind: "primary"; onClicked: sp.dispAct("keep") }
                                Btn { small: true; text: "Go back"; onClicked: sp.dispAct("revert") } }
                        }
                        Repeater {
                            model: sp.disp.outputs
                            delegate: ColumnLayout {
                                id: od
                                readonly property var o: modelData
                                Layout.fillWidth: true; spacing: 8
                                Text { text: od.o.name + (od.o.desc ? "  ·  " + od.o.desc : "") + "  ·  now " + od.o.current + " at " + Math.round(od.o.scale * 100) + "%"
                                       Layout.fillWidth: true; elide: Text.ElideRight
                                       font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
                                RowLayout { Layout.fillWidth: true; spacing: 8
                                    Text { text: "Resolution"; Layout.preferredWidth: 170; Layout.alignment: Qt.AlignTop
                                           font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text }
                                    Flow { Layout.fillWidth: true; spacing: 6
                                        Repeater { model: od.o.modes
                                            Btn { small: true; text: modelData.w + "×" + modelData.h
                                                  kind: od.o.current === (modelData.w + "x" + modelData.h) ? "primary" : "normal"
                                                  onClicked: sp.tryDisp(od.o.name, modelData.w + "x" + modelData.h) } } } }
                                Row2 { label: "Scale"
                                    Repeater { model: sp.disp.scales
                                        Btn { small: true; text: Math.round(modelData * 100) + "%"
                                              kind: Math.abs(od.o.scale - modelData) < 0.01 ? "primary" : "normal"
                                              onClicked: sp.tryDisp(od.o.name, null, modelData) } } }
                                Row2 { label: "Automatic"
                                    Btn { small: true; text: "Largest up to 1920×1080"; onClicked: app.api("POST", "/api/display/auto", { output: od.o.name }, sp.loadDisp) } }
                            }
                        }
                        Note { text: "A new resolution goes back by itself after 15 seconds unless you press Keep, so a setting the screen can't show undoes itself. Kept choices are used at every start." }
                        SectionHead { text: "Text"; block: app.th.c1 }
                        Row2 { label: "Text size"
                            Repeater { model: [10, 11, 12, 13]
                                Btn { small: true; text: modelData + " pt"; kind: app.textPt === modelData ? "primary" : "normal"; onClicked: sp.save("text_pt", modelData) } } }
                        Note { text: "Font: Ubuntu Sans for text and Ubuntu Sans Mono for code, in Agent-OS, the file manager, the terminal and LibreOffice. The size here sets Agent-OS; other apps use 11 pt." }
                    }
                }
                // ---- appearance
                Panel {
                    visible: sp.tab === "appearance"
                    Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; stripe: app.th.c1
                    ColumnLayout {
                        width: parent.width; spacing: 8
                        SectionHead { text: "Appearance"; block: app.th.c1 }
                        Row2 { label: "Theme"
                            Repeater { model: [["default", "Default"], ["hud", "HUD"], ["helm", "Helm"]]
                                Btn { small: true; text: modelData[1]; kind: app.themeName === modelData[0] ? "primary" : "normal"; onClicked: app.setTheme(modelData[0]) } } }
                        Row2 { label: "Answers"
                            Btn { small: true; text: "Expressive"; kind: sp.d.style !== "plain" ? "primary" : "normal"; onClicked: sp.save("style", "expressive") }
                            Btn { small: true; text: "Plain"; kind: sp.d.style === "plain" ? "primary" : "normal"; onClicked: sp.save("style", "plain") } }
                        Note { text: sp.d.style === "plain" ? "Plain: no emoji, charts still shown when the AI has real numbers." : "Expressive: emoji, headings and charts. Charts only use numbers the AI read, with the source shown under them." }
                        Row2 { label: "Motion"
                            Btn { small: true; text: app.motion ? "On" : "Off"; onClicked: sp.save("motion", !app.motion) } }
                    }
                }

                // ---- on-device AI
                Panel {
                    visible: sp.tab === "ai"
                    Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; stripe: app.th.c2
                    ColumnLayout {
                        width: parent.width; spacing: 8
                        SectionHead { text: "On-device AI"; block: app.th.c2 }
                        Row2 { label: "Processor threads: " + (sp.d.threads || "?")
                            Btn { small: true; text: "-"; onClicked: sp.save("threads", Math.max(1, sp.d.threads - 1)) }
                            Btn { small: true; text: "+"; onClicked: sp.save("threads", sp.d.threads + 1) } }
                        Row2 { label: "Context"
                            Repeater { model: [4096, 8192, 16384]
                                Btn { small: true; text: (modelData / 1024) + "K"; kind: sp.d.ctx === modelData ? "primary" : "normal"; onClicked: sp.save("ctx", modelData) } } }
                        Row2 { label: "Faster answers (draft model)"
                            Repeater { model: [["auto", "Auto"], ["off", "Off"]]
                                Btn { small: true; text: modelData[1]; kind: sp.d.draft === modelData[0] ? "primary" : "normal"; onClicked: sp.save("draft", modelData[0]) } } }
                        Note { text: "Auto lets the small 0.8B model guess ahead for the 4B model when both are installed. Answers are the same, often faster. " +
                                     (app.st.model && app.st.model.draft ? "Now on: " + app.st.model.draft : "Not active right now.") }
                        Row2 { label: "Meaning search"
                            Btn { small: true; text: sp.d.embed_model === "off" ? "Turn on" : "Turn off"
                                  onClicked: app.api("POST", "/api/settings", { embed_model: sp.d.embed_model === "off" ? "auto" : "off" }, function() { sp.load(); app.refresh() }) } }
                        Note { text: sp.d.memory && sp.d.memory.meaning ? "Ready: memory finds notes by meaning, not only by exact words." : (sp.d.embed_model === "off" ? "Off: memory finds notes by their words only." : "On, waiting for an embedding model. Add one on the Models page.") }
                        Btn { small: true; text: "Reload the model to apply"
                              onClicked: app.api("POST", "/api/models/use", { path: app.st.model.path }) }
                    }
                }

                // ---- graphics card
                Panel {
                    visible: sp.tab === "ai"
                    Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; stripe: app.th.c4
                    ColumnLayout {
                        width: parent.width; spacing: 8
                        SectionHead { text: "Graphics card"; block: app.th.c4 }
                        Note { color: app.th.text; font.pixelSize: app.fs(14)
                               text: (sp.d.gpu.cards || []).length ? "Found: " + sp.d.gpu.cards.join(", ") : "No NVIDIA card found. The AI runs on the processor, and on other graphics cards through Vulkan when it can." }
                        Note { visible: (sp.d.gpu.cards || []).length > 0
                               text: "Driver: " + (sp.d.gpu.driver || "not installed") + " · CUDA runtime: " + (sp.d.gpu.cuda_runtime ? "yes" : "no") + " · CUDA toolkit: " + (sp.d.gpu.cuda_sdk ? "yes" : "no") }
                        Note { visible: !!sp.d.gpu.note; text: sp.d.gpu.note || ""; color: app.th.amberText }
                        RowLayout {
                            visible: (sp.d.gpu.cards || []).length > 0 && !sp.d.gpu.live; spacing: 6
                            Btn { small: true; kind: "primary"; text: "Install driver + CUDA runtime"; enabled2: !sp.d.gpu.driver || !sp.d.gpu.cuda_runtime
                                  onClicked: sp.task("/api/gpu/install", { what: "driver" }) }
                            Btn { small: true; text: "Install CUDA toolkit (developers)"; enabled2: !sp.d.gpu.cuda_sdk
                                  onClicked: sp.task("/api/gpu/install", { what: "sdk" }) }
                        }
                        Note { visible: (sp.d.gpu.cards || []).length > 0; text: "Both download from Ubuntu's servers and ask you with an OK card first. The runtime is about 1 GB; the toolkit is about 3 GB more." }
                        Row2 { label: "Use the graphics card"
                            Btn { small: true; text: sp.d.use_gpu ? "On" : "Off"; onClicked: sp.save("use_gpu", !sp.d.use_gpu) } }
                    }
                }

                // ---- safety
                Panel {
                    visible: sp.tab === "privacy"
                    Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; stripe: app.th.c3
                    ColumnLayout {
                        width: parent.width; spacing: 8
                        SectionHead { text: "Command sandbox"; block: app.th.c3 }
                        Row2 { label: "Run AI commands in a sandbox"
                            Btn { small: true; text: sp.d.sandbox ? "On" : "Off"; kind: sp.d.sandbox ? "normal" : "danger"
                                  onClicked: if (sp.d.sandbox) sp.askSandboxOff(); else sp.save("sandbox", true) } }
                        Note { text: sp.d.system.sandbox === false ? "The sandbox tool (bubblewrap) is missing, so the AI can't run commands."
                                     : "A command the AI runs sees only the folders on its OK card, has no internet unless the card says so, and is stopped when it runs too long." }
                        Row2 { label: "Memory limit: " + (sp.d.sandbox_mem_mb || 1024) + " MB"
                            Repeater { model: [512, 1024, 2048, 4096]
                                Btn { small: true; text: modelData >= 1024 ? (modelData / 1024) + "G" : modelData + "M"; kind: sp.d.sandbox_mem_mb === modelData ? "primary" : "normal"; onClicked: sp.save("sandbox_mem_mb", modelData) } } }
                        Row2 { label: "Time limit: " + (sp.d.sandbox_timeout || 120) + " s"
                            Repeater { model: [60, 120, 300, 900]
                                Btn { small: true; text: modelData < 120 ? modelData + "s" : (modelData / 60) + "m"; kind: sp.d.sandbox_timeout === modelData ? "primary" : "normal"; onClicked: sp.save("sandbox_timeout", modelData) } } }
                        SectionHead { text: "Web search and weather"; block: app.th.c3 }
                        Note { text: "Each search and weather lookup asks you first. Only the search words go to the search service, and only the place name goes to Open-Meteo. The AI's reader has no cookies and no logins." }
                        Row2 { label: "Search service: " + (!sp.d.search_engine || sp.d.search_engine === "duckduckgo" ? "DuckDuckGo" : sp.d.search_engine)
                            Btn { small: true; text: "DuckDuckGo"; kind: (!sp.d.search_engine || sp.d.search_engine === "duckduckgo") ? "primary" : "normal"; onClicked: sp.save("search_engine", "duckduckgo") } }
                        RowLayout { Layout.fillWidth: true; spacing: 6
                            Field { id: searx; Layout.fillWidth: true; placeholder: "Or your own SearXNG server, e.g. https://searx.example.org" }
                            Btn { small: true; text: "Use it"; enabled2: searx.value.indexOf("http") === 0; onClicked: { sp.save("search_engine", searx.value); searx.value = "" } } }
                    }
                }

                // ---- the action log
                Panel {
                    visible: sp.tab === "privacy"
                    Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; stripe: app.th.c4
                    ColumnLayout {
                        width: parent.width; spacing: 8
                        SectionHead { text: "Action log"; block: app.th.c4 }
                        Text { text: "Keep the action log for"; font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text }
                        Flow { Layout.fillWidth: true; spacing: 6
                            Repeater { model: [[30, "30 days"], [90, "90 days"], [365, "1 year"], [2557, "7 years"], [0, "For ever"]]
                                Btn { small: true; text: (sp.logDays === modelData[0] ? "✓ " : "") + modelData[1]; kind: sp.logDays === modelData[0] ? "primary" : "normal"
                                      onClicked: sp.pickLogDays(modelData[0]) } } }
                        Note { text: "Now: keep it " + sp.logWords(sp.logDays) + ". "
                                     + (sp.logDays > 0 ? "Older entries are removed once a day. " : "Nothing is removed from the log. ")
                                     + "Copies kept for Undo are removed after 30 days either way. Export the log from the Action log page." }
                    }
                }

                // ---- install to disk (only when running from the stick)
                Panel {
                    visible: sp.tab === "storage" && !!sp.d.install.live
                    Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; stripe: app.th.amber
                    ColumnLayout {
                        width: parent.width; spacing: 8
                        SectionHead { text: "Install to disk"; block: app.th.amber }
                        Note { color: app.th.text; font.pixelSize: app.fs(14)
                               text: "You're running from the USB stick or ISO. Installing copies Agent-OS to a disk so it starts without the stick and keeps everything." }
                        Repeater {
                            model: sp.d.install.targets || []
                            delegate: RowLayout { Layout.fillWidth: true; spacing: 8
                                Text { Layout.fillWidth: true; wrapMode: Text.WordWrap
                                       text: modelData.device + " · " + modelData.size + " · " + modelData.model + (modelData.has_data ? " · has data that will be erased" : " · empty")
                                       font.family: app.th.font; font.pixelSize: app.fs(13); color: modelData.has_data ? app.th.amberText : app.th.text }
                                Btn { small: true; kind: "amber"; text: "Install here"; onClicked: sp.task("/api/install", { device: modelData.device }) } }
                        }
                        Note { visible: (sp.d.install.targets || []).length === 0; text: "No disk of 16 GB or more is free. In a VM, add a virtual disk of 20 GB or more and open this page again." }
                        Note { text: "You'll see an OK card that names the disk before anything is erased." }
                    }
                }

                // ---- storage
                Panel {
                    visible: sp.tab === "storage"
                    Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; stripe: app.th.c5
                    ColumnLayout {
                        width: parent.width; spacing: 8
                        SectionHead { text: "Storage"; block: app.th.c5 }
                        Note { color: app.th.text; font.pixelSize: app.fs(14)
                               text: sp.d.storage.mounted ? "Data disk in use: " + sp.d.storage.free + " free of " + sp.d.storage.total + ". Models, memory and settings are kept there."
                                     : sp.d.install.live ? "No data disk. Models, memory and files live in memory and are lost when you shut down." : "Everything is kept on this computer's disk." }
                        Repeater {
                            model: sp.d.storage.mounted ? [] : sp.d.storage.candidates
                            delegate: RowLayout { spacing: 8
                                Text { text: "Empty disk " + modelData.device + " (" + modelData.size + ")"; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                                Btn { small: true; text: "Use as data disk"; onClicked: sp.task("/api/storage/setup", { device: modelData.device }) } }
                        }
                    }
                }

                // ---- memory
                Panel {
                    visible: sp.tab === "storage"
                    Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; stripe: app.th.c2
                    ColumnLayout {
                        width: parent.width; spacing: 8
                        SectionHead { text: "Memory"; block: app.th.c2 }
                        Note { color: app.th.text; font.pixelSize: app.fs(14)
                               text: "Hot " + (sp.d.memory.counts.hot || 0) + " · Warm " + (sp.d.memory.counts.warm || 0) + " · Cold " + (sp.d.memory.counts.cold || 0) }
                        Row2 { label: "Words given to the AI: " + (sp.d.memory_words || 600)
                            Repeater { model: [300, 600, 1200, 2000]
                                Btn { small: true; text: modelData; kind: sp.d.memory_words === modelData ? "primary" : "normal"; onClicked: sp.save("memory_words", modelData) } } }
                        Row2 { label: "Space cap: " + (sp.d.memory_cap_mb || 2048) + " MB"
                            Repeater { model: [512, 2048, 8192]
                                Btn { small: true; text: modelData >= 1024 ? (modelData / 1024) + " GB" : modelData + " MB"; kind: sp.d.memory_cap_mb === modelData ? "primary" : "normal"; onClicked: sp.save("memory_cap_mb", modelData) } } }
                        Note { text: "Tidied every night: duplicates merged, old notes moved to cold. Pinned notes stay hot. " +
                                     (sp.d.memory.consolidated_at ? "Last tidy: " + Qt.formatDateTime(new Date(sp.d.memory.consolidated_at * 1000), "d MMM HH:mm") : "Not tidied yet.") }
                    }
                }

                // ---- connectors
                Panel {
                    visible: sp.tab === "privacy"
                    Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; Layout.columnSpan: parent.columns; stripe: app.th.c4
                    ColumnLayout {
                        width: parent.width; spacing: 10
                        SectionHead { text: "Connectors"; block: app.th.c4 }
                        Note { text: "Each connector reads only, and only after you sign in. You make the app ID in the service's own developer console, so your data goes straight from the service to this computer. The steps are in /opt/aios/docs/CONNECTORS.md." }
                        Repeater {
                            model: sp.d.connectors
                            delegate: ColumnLayout {
                                id: cn
                                Layout.fillWidth: true; spacing: 6
                                RowLayout { Layout.fillWidth: true; spacing: 8
                                    Text { text: modelData.name; font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
                                    Text { Layout.fillWidth: true; text: modelData.detail; elide: Text.ElideRight; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                                    Text { text: modelData.status + (modelData.account ? " · " + modelData.account : ""); font.family: app.th.font; font.pixelSize: app.fs(12)
                                           color: modelData.connected ? app.th.good : app.th.muted } }
                                RowLayout { Layout.fillWidth: true; spacing: 6; visible: !modelData.connected
                                    Field { id: cid; Layout.fillWidth: true; placeholder: modelData.has_client ? "Client ID saved (type to replace)" : "Client ID" }
                                    Field { id: csec; Layout.preferredWidth: 180; visible: modelData.needs_secret; placeholder: "Client secret"; echoMode: TextInput.Password }
                                    Btn { small: true; text: "Save"; onClicked: app.api("POST", "/api/connectors/" + modelData.id + "/client", { client_id: cid.value, client_secret: csec.value }, function() { cid.value = ""; csec.value = ""; sp.load() }) }
                                    Btn { small: true; kind: "primary"; text: "Connect"; enabled2: modelData.has_client
                                          onClicked: app.api("POST", "/api/connectors/" + modelData.id + "/connect", {}, function(o, code) { app.say(code === 200 ? "Sign in on the page that opened in Firefox" : ((o && o.error) || "Couldn't start")) }) }
                                }
                                Note { visible: !modelData.connected; text: "Redirect address to register: " + modelData.redirect; font.family: app.th.mono }
                                Btn { visible: modelData.connected; small: true; kind: "ghost"; text: "Disconnect"
                                      onClicked: app.api("POST", "/api/connectors/" + modelData.id + "/disconnect", {}, sp.load) }
                            }
                        }
                    }
                }

                // ---- skills: search, open, edit, delete, and the New skill wizard (SkillsPanel.qml)
                SkillsPanel {
                    visible: sp.tab === "ai"
                    Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; Layout.columnSpan: parent.columns
                }

                // ---- about
                Panel {
                    visible: sp.tab === "storage"
                    Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; stripe: app.th.c1
                    ColumnLayout {
                        width: parent.width; spacing: 4
                        SectionHead { text: "About"; block: app.th.c1 }
                        Repeater {
                            model: ["Agent-OS " + (sp.d.system.version || "") + (sp.d.install.live ? " (live)" : ""),
                                    "Processor: " + (sp.d.system.cpu || "") + " (" + (sp.d.system.cores || "") + " cores)",
                                    "Memory: " + (sp.d.system.ram || "") + ", " + (sp.d.system.ram_free || "") + " free", "Data: " + (sp.d.system.data_dir || ""),
                                    "Licence: Apache-2.0. Models keep their own licences (Apache-2.0, MIT for voice)."]
                            delegate: Text { Layout.fillWidth: true; elide: Text.ElideRight; text: modelData; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                        }
                    }
                }
            }
        }
    }
}
