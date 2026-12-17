import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import QtQuick.Templates as T

// Code and git (v0.6): GitHub, GitLab or your own git server. Opened from Tools and connections.
// The AI reads and copies freely in the repositories you pick; its own ai/ branches, pull requests and workflows
// ask first; main asks first or never; deleting is never. GET /api/git; POST /api/git/<host>/<action>.
Item {
    id: gp
    property var info: null
    property string sel: "github"
    property bool picking: false
    property var avail: []
    property string availErr: ""
    property string connectFor: ""            // host whose connect box is open
    property string how: "browser"            // browser | token (GitHub, GitLab)
    property string auth: "ssh"               // ssh | https | none (your own server)
    property string pubKey: ""
    property var test: null                   // {ok, text}
    property bool busy: false
    readonly property var hosts: (info && info.hosts) ? info.hosts : []
    function host(id) { for (var i = 0; i < hosts.length; i++) if (hosts[i].id === id) return hosts[i]; return null }
    readonly property var cur: host(sel)
    readonly property bool hub: sel !== "custom"

    function load() { app.api("GET", "/api/git", null, function(o, code) { if (code === 200 && o) gp.info = o }) }
    function post(h, act, body, done) {
        gp.busy = true
        app.api("POST", "/api/git/" + h + "/" + act, body || {}, function(o, code) {
            gp.busy = false
            if (code === 200 && o && o.hosts) gp.info = o
            if (code !== 200) app.say((o && o.error) || "That didn't work.")
            if (done) done(o, code)
        })
    }
    Timer { interval: connectFor !== "" ? 1500 : 6000; running: gp.visible; repeat: true; triggeredOnStart: true; onTriggered: gp.load() }
    onVisibleChanged: if (visible) { picking = false; load() }

    // the words for each permission, per service
    function permWords(p) {
        var gl = sel === "gitlab"
        var w = {
            read: [hub ? "Read code, issues and " + (gl ? "merge requests" : "pull requests") : "Read code and history", "Only in the repositories you pick."],
            clone: ["Copy to this computer and pull updates", "Into Documents, Code. The AI works on the copy."],
            branch: ["Commit and push to its own branch", "Branch names start with ai/. This never changes your main branch."],
            pr: [gl ? "Open merge requests, issues and comments" : "Open pull requests, issues and comments", "They show your name, with a line saying the AI wrote them."],
            ci: [gl ? "Start pipelines" : "Start workflows", "Runs on the service and may use your paid minutes."],
            main: ["Push to main, merge, or force-push", "Changes code other people use."],
            "delete": ["Delete repositories, branches or tags", "Can't be undone."] }
        return w[p] || [p, ""]
    }
    readonly property var choiceWords: ({ allow: "Allowed", ask: "Asks first", never: "Never" })
    function ago(t) {
        var s = Date.now() / 1000 - t
        if (s < 90) return "just now"; if (s < 3600) return Math.round(s / 60) + " min ago"
        if (s < 86400) return Math.round(s / 3600) + " h ago"; return Math.round(s / 86400) + " d ago"
    }
    function openConnect(h) {
        connectFor = h; test = null; pubKey = ""
        var x = host(h)
        how = (x && x.browser_ok) ? "browser" : "token"
        auth = "ssh"; urlBox.value = h === "gitlab" ? "https://gitlab.com" : ""; tokBox.value = ""; userBox.value = ""
        if (h === "custom") getKey()
        connectBox.open()
    }
    function getKey() {
        app.api("POST", "/api/git/custom/key", {}, function(o, code) { if (code === 200 && o) gp.pubKey = o.public_key || "" })
    }
    function loadAvail() {
        avail = []; availErr = ""
        app.api("GET", "/api/git/" + sel + "/available", null, function(o, code) {
            if (code === 200 && o) gp.avail = o.repos || []
            else gp.availErr = (o && o.error) || "Couldn't list the repositories."
        })
    }
    TextEdit { id: clip; visible: false }
    function copy(t) { clip.text = t; clip.selectAll(); clip.copy(); clip.text = "" }

    ScrollView {
        anchors.fill: parent; anchors.margins: 18; clip: true
        contentWidth: availableWidth
        ColumnLayout {
            width: parent.width; spacing: 12
            RowLayout { Layout.fillWidth: true; spacing: 10
                Btn { small: true; kind: "ghost"; text: "‹ Tools and connections"; onClicked: app.page = "tools" }
                Item { Layout.fillWidth: true } }
            PageTitle { title: "Code and git"
                        sub: "Let the AI read code, work on its own branch and open pull requests. It sees only the repositories you pick, every push asks you first, and it never touches your main branch without asking." }

            // ---- the three services
            GridLayout {
                Layout.fillWidth: true; columns: width > 900 ? 3 : 1; columnSpacing: 12; rowSpacing: 12
                Repeater {
                    model: gp.hosts
                    delegate: Panel {
                        id: hc
                        readonly property bool picked: gp.sel === modelData.id
                        Layout.fillWidth: true; Layout.preferredWidth: 10; Layout.alignment: Qt.AlignTop; pad: 14
                        stripe: modelData.on ? app.th.good : app.th.c3
                        edge: picked ? app.th.primary : app.th.cardLine
                        border.width: picked ? 2 : 1
                        ColumnLayout {
                            width: parent.width; spacing: 6
                            RowLayout { Layout.fillWidth: true; spacing: 8
                                LineIcon { width: 22; height: 22; name: modelData.id === "custom" ? "term" : "flow"; ink: hc.picked ? app.th.primary : app.th.muted }
                                Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: modelData.name; elide: Text.ElideRight; font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.Bold; color: app.th.text }
                                Rectangle { implicitHeight: 20; implicitWidth: pill.implicitWidth + 14; radius: app.th.helm ? 2 : 10
                                    color: modelData.on ? Qt.rgba(app.th.good.r, app.th.good.g, app.th.good.b, 0.15) : app.th.soft
                                    Text { textFormat: Text.PlainText; id: pill; anchors.centerIn: parent; text: modelData.on ? "Connected" : "Not connected"; font.family: app.th.font; font.pixelSize: app.fs(11)
                                           font.weight: Font.Bold; color: modelData.on ? app.th.good : app.th.muted } } }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted
                                   text: modelData.id === "github" ? "Repositories, issues, pull requests and Actions."
                                       : modelData.id === "gitlab" ? "Projects, issues, merge requests and pipelines."
                                       : "Plain git: clone, pull and push. No issues or pull requests." }
                            Text { textFormat: Text.PlainText; visible: modelData.on && modelData.account !== ""; Layout.fillWidth: true; elide: Text.ElideRight
                                   text: modelData.account + (modelData.repos.length ? " · " + modelData.repos.length + (modelData.repos.length === 1 ? " repository" : " repositories") : "")
                                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text }
                            RowLayout { spacing: 6
                                Btn { small: true; kind: modelData.on ? "normal" : "primary"; text: modelData.on ? (hc.picked ? "Showing" : "Show") : "Connect…"
                                      enabled2: !(modelData.on && hc.picked)
                                      onClicked: { gp.sel = modelData.id; gp.picking = false; if (!modelData.on) gp.openConnect(modelData.id) } }
                                Btn { visible: !modelData.on; small: true; kind: "ghost"; text: hc.picked ? "Limits shown below" : "See limits"; enabled2: !hc.picked
                                      onClicked: { gp.sel = modelData.id; gp.picking = false } } }
                        }
                        MouseArea { anchors.fill: parent; z: -1; onClicked: { gp.sel = modelData.id; gp.picking = false } }
                    }
                }
            }

            // ---- limits and repositories for the picked service
            GridLayout {
                Layout.fillWidth: true; columns: width > 900 ? 2 : 1; columnSpacing: 12; rowSpacing: 12
                visible: gp.cur !== null
                Panel {
                    Layout.fillWidth: true; Layout.preferredWidth: 14; Layout.alignment: Qt.AlignTop; pad: 14; stripe: app.th.c4
                    ColumnLayout {
                        width: parent.width; spacing: 8
                        RowLayout { Layout.fillWidth: true
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: "What the AI can do on " + (gp.cur ? gp.cur.name : ""); wrapMode: Text.WordWrap
                                   font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.Bold; color: app.th.text }
                            Text { textFormat: Text.PlainText; text: gp.cur && gp.cur.on ? gp.cur.account : "Not connected yet"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted } }
                        Repeater {
                            model: gp.cur ? gp.cur.perms : []
                            delegate: ColumnLayout {
                                Layout.fillWidth: true; spacing: 4
                                Rectangle { Layout.fillWidth: true; height: 1; color: app.th.line; visible: index > 0 }
                                RowLayout { Layout.fillWidth: true; spacing: 10
                                    ColumnLayout { Layout.fillWidth: true; spacing: 1
                                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: gp.permWords(modelData.id)[0]
                                               font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
                                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: gp.permWords(modelData.id)[1]
                                               font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted } }
                                    SegPick {
                                        visible: !modelData.locked; small: true
                                        options: modelData.choices.map(function(c) { return [c, gp.choiceWords[c]] })
                                        value: modelData.value
                                        tones: ({ allow: app.th.good, ask: app.th.primary, never: app.th.danger })
                                        onPicked: function(v) { gp.post(gp.sel, "rule", { perm: modelData.id, value: v }, function(o, code) {
                                                      if (code === 200) app.say(gp.permWords(modelData.id)[0] + ": " + gp.choiceWords[v] + " on " + gp.cur.name + ".") }) }
                                    }
                                    Text { textFormat: Text.PlainText; visible: modelData.locked; Layout.maximumWidth: 200; wrapMode: Text.WordWrap; horizontalAlignment: Text.AlignRight
                                           text: modelData.id === "delete" ? "Never. Do this yourself on the site." : "Never, without a sign-in"
                                           font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: app.th.muted }
                                }
                            }
                        }
                        Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
                               text: "These limits stay when you disconnect, so they're ready next time. Stop (Super+Esc) blocks every change at once." }
                    }
                }
                Panel {
                    Layout.fillWidth: true; Layout.preferredWidth: 10; Layout.alignment: Qt.AlignTop; pad: 14; stripe: app.th.c2
                    visible: gp.cur !== null && gp.cur.on
                    ColumnLayout {
                        width: parent.width; spacing: 8
                        RowLayout { Layout.fillWidth: true
                            Text { Layout.fillWidth: true; text: "Repositories it can see"; font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.Bold; color: app.th.text }
                            Text { textFormat: Text.PlainText; text: gp.cur ? String(gp.cur.repos.length) : ""; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted } }
                        Repeater {
                            model: gp.cur ? gp.cur.repos : []
                            delegate: RowLayout { Layout.fillWidth: true; spacing: 8
                                LineIcon { width: 16; height: 16; name: "files"; ink: app.th.muted }
                                Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: modelData; elide: Text.ElideMiddle; font.family: app.th.mono; font.pixelSize: app.fs(13); color: app.th.text }
                                Btn { visible: gp.hub; small: true; kind: "ghost"; text: "×"
                                      onClicked: gp.post(gp.sel, "repos", { remove: [modelData] }, function(o, code) { if (code === 200) app.say(modelData + " is hidden from the AI again.") }) } }
                        }
                        Text { visible: gp.cur && gp.cur.repos.length === 0; Layout.fillWidth: true; wrapMode: Text.WordWrap
                               text: "None yet. The AI can't see any repository until you pick it."; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.amberText }
                        RowLayout { visible: gp.hub; spacing: 8
                            Btn { small: true; kind: gp.picking ? "normal" : "primary"; text: gp.picking ? "Done picking" : "+ Pick more"
                                  onClicked: { gp.picking = !gp.picking; if (gp.picking) gp.loadAvail() } } }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
                               text: gp.hub ? "Only the ones you pick. New repositories stay hidden until you add them." : "The one repository at the address you gave." }
                        // the pick list
                        ColumnLayout {
                            visible: gp.picking; Layout.fillWidth: true; spacing: 4
                            Text { textFormat: Text.PlainText; visible: gp.availErr !== ""; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: gp.availErr; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.amberText }
                            Text { textFormat: Text.PlainText; visible: gp.availErr === "" && gp.avail.length === 0; text: "Asking " + (gp.cur ? gp.cur.name : "") + "…"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                            Repeater {
                                model: gp.avail.slice(0, 40)
                                delegate: Rectangle {
                                    readonly property bool have: gp.cur && gp.cur.repos.indexOf(modelData.name) >= 0
                                    Layout.fillWidth: true; implicitHeight: 30; radius: app.th.radius
                                    color: ama.containsMouse ? app.th.hover : "transparent"
                                    RowLayout { anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8; spacing: 8
                                        Text { textFormat: Text.PlainText; text: parent.parent.have ? "✓" : "+"; font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.Bold
                                               color: parent.parent.have ? app.th.good : app.th.primary }
                                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: modelData.name; elide: Text.ElideMiddle; font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.text }
                                        Text { textFormat: Text.PlainText; text: modelData.note; font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted } }
                                    MouseArea { id: ama; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                                onClicked: gp.post(gp.sel, parent.have ? "repos" : "repos", parent.have ? { remove: [modelData.name] } : { add: [modelData.name] }) }
                                }
                            }
                        }
                        Rectangle { Layout.fillWidth: true; height: 1; color: app.th.line }
                        Text { text: "Last used"; font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
                        Repeater {
                            model: gp.cur ? gp.cur.recent.slice(0, 5) : []
                            delegate: RowLayout { Layout.fillWidth: true; spacing: 8
                                Text { textFormat: Text.PlainText; Layout.preferredWidth: 74; text: gp.ago(modelData.at); font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                                Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: modelData.text; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text } }
                        }
                        RowLayout { spacing: 8
                            Btn { small: true; text: "What it did"; onClicked: app.page = "actions" }
                            Btn { small: true; kind: "ghost"; text: "Disconnect"
                                  onClicked: gp.post(gp.sel, "disconnect", {}, function(o, code) { if (code === 200) app.say(gp.host(gp.sel).name + " disconnected. Its key was removed from this computer.") }) } }
                    }
                }
            }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
                   text: "Every connection runs on this computer. Nothing goes through a Svareon server. Keys are kept in a private file on this computer that only you can read (not encrypted), never in the AI's memory or the action log." }
        }
    }

    // ---- connect box
    Popup {
        id: connectBox
        parent: T.Overlay.overlay
        modal: true; focus: true
        width: Math.min(540, (parent ? parent.width : 560) - 40)
        x: parent ? (parent.width - width) / 2 : 0; y: parent ? Math.max(20, (parent.height - height) / 3) : 0
        onClosed: { if (gp.connectFor !== "" && gp.host(gp.connectFor) && gp.host(gp.connectFor).flow.state === "browser") gp.post(gp.connectFor, "cancel", {}); gp.connectFor = "" }
        readonly property var h: gp.host(gp.connectFor)
        readonly property var flow: h ? (h.flow || {}) : {}
        readonly property bool custom: gp.connectFor === "custom"
        background: Rectangle { color: app.th.card; radius: app.th.radius; border.width: 1; border.color: app.th.line }
        onFlowChanged: if (flow.state === "done" && opened) { app.say((h ? h.name : "") + " connected. Now pick the repositories it may see."); gp.picking = true; gp.loadAvail(); close() }
        contentItem: ColumnLayout {
            spacing: 10
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(16); font.weight: Font.Bold; color: app.th.text
                   text: connectBox.custom ? "Add your own git server" : "Connect " + (connectBox.h ? connectBox.h.name : "") }
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted
                   text: connectBox.custom ? "Any server that speaks git over SSH or https: Gitea, Forgejo, cgit, a plain server."
                                           : "The AI gets its own key. You pick which repositories it can see after this." }
            // GitHub / GitLab: browser or token
            SegPick { visible: !connectBox.custom; small: true; value: gp.how
                      options: [["browser", "Sign in with the browser"], ["token", "Paste a token"]]
                      onPicked: function(v) { gp.how = v } }
            Text { textFormat: Text.PlainText; visible: !connectBox.custom && gp.how === "browser" && connectBox.h && !connectBox.h.browser_ok; Layout.fillWidth: true; wrapMode: Text.WordWrap
                   text: connectBox.h ? connectBox.h.browser_note : ""; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.amberText }
            Text { textFormat: Text.PlainText; visible: gp.connectFor === "gitlab" || connectBox.custom; text: connectBox.custom ? "Repository address" : "GitLab address"
                   font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: app.th.text }
            Field { id: urlBox; visible: gp.connectFor === "gitlab" || connectBox.custom; Layout.fillWidth: true
                    placeholder: connectBox.custom ? (gp.auth === "ssh" ? "ssh://git@git.example.com/team/project.git" : "https://git.example.com/team/project.git") : "https://gitlab.com" }
            // browser flow, step by step
            ColumnLayout {
                visible: !connectBox.custom && gp.how === "browser" && connectBox.flow.state !== undefined && connectBox.flow.state !== "" && connectBox.flow.state !== "cancelled"
                Layout.fillWidth: true; spacing: 4
                Text { visible: !!connectBox.flow.code; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text
                       text: "Firefox opened GitHub. Type this code there, then press Authorize:" }
                RowLayout { visible: !!connectBox.flow.code; spacing: 8
                    Text { textFormat: Text.PlainText; text: connectBox.flow.code || ""; font.family: app.th.mono; font.pixelSize: app.fs(22); font.weight: Font.Bold; color: app.th.primary }
                    Btn { small: true; text: "Copy code"; onClicked: { gp.copy(connectBox.flow.code); app.say("Copied.") } } }
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(12)
                       color: connectBox.flow.state === "failed" ? app.th.amberText : app.th.muted
                       text: connectBox.flow.state === "failed" ? (connectBox.flow.error || "The sign-in didn't finish.")
                           : connectBox.flow.state === "saving" ? "Key received. Saving it…"
                           : connectBox.flow.state === "done" ? "Key saved." : "Waiting for you to finish in the browser. Svareon never sees your password." }
            }
            // token
            ColumnLayout {
                visible: (!connectBox.custom && gp.how === "token") || (connectBox.custom && gp.auth === "https")
                Layout.fillWidth: true; spacing: 4
                Field { id: userBox; visible: connectBox.custom; Layout.fillWidth: true; placeholder: "Username on the server" }
                Field { id: tokBox; Layout.fillWidth: true; echoMode: TextInput.Password
                        placeholder: connectBox.custom ? "Access token or app password" : (gp.connectFor === "gitlab" ? "Personal access token" : "Fine-grained personal access token") }
                Text { textFormat: Text.PlainText; visible: !connectBox.custom; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
                       text: gp.connectFor === "gitlab" ? "Make one under Preferences > Access tokens with the api and write_repository scopes."
                                                        : "Use a fine-grained token (not a classic one). Make it under Settings > Developer settings, with Contents, Pull requests, Issues and Actions, only for the repositories you want." }
            }
            // your own server
            ColumnLayout {
                visible: connectBox.custom; Layout.fillWidth: true; spacing: 6
                Text { text: "How to sign in"; font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: app.th.text }
                SegPick { small: true; value: gp.auth
                          options: [["ssh", "New SSH key for the AI"], ["https", "Username and token"], ["none", "No sign-in"]]
                          onPicked: function(v) { gp.auth = v; gp.test = null } }
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
                       text: gp.auth === "ssh" ? "Add this public key to your account on the server. Only the AI uses it, and Disconnect deletes it."
                           : gp.auth === "https" ? "Sent only to this server, over https."
                           : "Read only. The AI can copy and pull, but can't push." }
                RowLayout { visible: gp.auth === "ssh"; Layout.fillWidth: true; spacing: 8
                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: gp.pubKey || "Making a key…"; elide: Text.ElideMiddle; font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.text }
                    Btn { small: true; text: "Copy public key"; enabled2: gp.pubKey !== ""; onClicked: { gp.copy(gp.pubKey); app.say("Copied the public key.") } } }
            }
            GridLayout { columns: 2; columnSpacing: 12; rowSpacing: 3; Layout.fillWidth: true
                Text { text: "AI starts at"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: "Reading allowed, every change asks you first"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text }
                Text { text: "Key kept in"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: "A private file on this computer that only you can read (not encrypted)"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text }
            }
            Text { textFormat: Text.PlainText; visible: gp.test !== null; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: gp.test ? (gp.test.ok ? "✓ " : "⚠ ") + gp.test.text : ""
                   font.family: app.th.font; font.pixelSize: app.fs(12); color: gp.test && gp.test.ok ? app.th.good : app.th.amberText }
            RowLayout { Layout.fillWidth: true; spacing: 8
                Item { Layout.fillWidth: true }
                Btn { text: "Cancel"; kind: "ghost"; onClicked: connectBox.close() }
                Btn { visible: connectBox.custom; text: "Test connection"; enabled2: !gp.busy && urlBox.value.trim() !== ""
                      onClicked: gp.post("custom", "test", { url: urlBox.value.trim(), auth: gp.auth, user: userBox.value, token: tokBox.value }, function(o, code) { if (code === 200 && o) gp.test = o }) }
                Btn { kind: "primary"; enabled2: !gp.busy && (connectBox.custom ? urlBox.value.trim() !== "" : (gp.how === "token" ? tokBox.value.trim() !== "" : (connectBox.h && connectBox.h.browser_ok)))
                      text: connectBox.custom ? "Add server" : gp.how === "token" ? "Connect" : (connectBox.flow.state === "browser" ? "Open the page again" : "Continue in browser")
                      onClicked: {
                          if (connectBox.custom)
                              gp.post("custom", "custom", { url: urlBox.value.trim(), auth: gp.auth, user: userBox.value, token: tokBox.value }, function(o, code) {
                                  if (code === 200) { tokBox.value = ""; app.say("Your git server is connected. The AI can read it; every push asks you first."); connectBox.close() } })
                          else if (gp.how === "token")
                              gp.post(gp.connectFor, "token", { token: tokBox.value.trim(), base: gp.connectFor === "gitlab" ? urlBox.value.trim() : "" }, function(o, code) {
                                  if (code === 200) { tokBox.value = ""; var n = connectBox.h ? connectBox.h.name : ""; app.say(n + " connected. Now pick the repositories it may see."); connectBox.close(); gp.picking = true; gp.loadAvail() } })
                          else
                              gp.post(gp.connectFor, "browser", { base: gp.connectFor === "gitlab" ? urlBox.value.trim() : "" })
                      } }
            }
        }
    }
}
