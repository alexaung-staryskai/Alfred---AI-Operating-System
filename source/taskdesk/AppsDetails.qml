import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Apps inventory, right: the details of what is picked (an app or model, an account, a path, a library or a
// kernel part), with Open and Remove for apps. Remove asks first (a card); apps that came with Svareon can't be
// removed here.
Rectangle {
    id: dp
    property string sel: ""              // a-<id> | u-<user> | p-<id> | d-<dep> | k-<kernel part>
    property var items: []               // every app or model in this tab
    property var detail: null            // GET /api/apps/<id> for the picked app, when it has come
    property var users: ({})
    property var deps: ({})
    property var kernel: ({})
    property string kernelVersion: ""
    signal openApp(var a)
    signal removeApp(var a)
    signal changePermissions(var a)
    color: app.th.topBar

    function find(id) { for (var i = 0; i < items.length; i++) if (items[i].id === id) return items[i]; return null }
    function uniq(arr) { return arr.filter(function(x, i) { return x && arr.indexOf(x) === i }) }
    function using(test) {   // names of the apps whose flows go through this part
        return items.filter(function(a) { return (a.chains || []).some(test) }).map(function(a) { return a.name })
    }
    readonly property var det: build(sel, detail, items)
    function build(s, dt, list) {
        var kind = s.charAt(0), id = s.substring(2)
        var d = { kicker: "", title: "", sub: "", rows: [], list: [], listLabel: "", note: "", isApp: false, item: null, may: [] }
        var a = (kind === "a" || kind === "p") ? find(id) : null
        var full = (dt && a && dt.id === a.id) ? dt : null
        if (kind === "a" && a && a.model) {
            d.kicker = "AI model"; d.title = a.name; d.sub = (a.ver || "") + (a.size_h ? " · " + a.size_h : "")
            d.rows = [["Runs as", uniq((a.chains || []).map(function(c) { return (users[c[0]] || {}).label })).join(" and ")],
                      [a.source === "Cloud" ? "Key file" : "Model file", ((a.path || {}).perm || "") + " · " + (a.file_rule || "")],
                      ["Runtime", uniq((a.chains || []).map(function(c) { return (deps[c[1]] || {}).label })).join(", ")]]
            d.may = a.may || []; d.note = a.note || ""; d.isApp = true; d.item = a
        } else if (kind === "a" && a) {
            d.kicker = a.kind === "tool" ? "Command" : "App"; d.title = a.name
            d.sub = "Version " + (a.ver || a.version || "?") + " · " + a.source
            var files = full ? full.files : ((a.path || {}).files || 0)
            d.rows = [["Installed", (a.date || "?") + " · " + (a.by === "you" ? "by you" : a.by === "dependency" ? "with another app" : "with Svareon")],
                      ["Runs as", uniq((a.chains || []).map(function(c) { return (users[c[0]] || {}).label })).join(" and ")],
                      ["Size", ((full && full.size_h) || a.size_h || "?") + (files ? " · " + Number(files).toLocaleString(Qt.locale("en_US"), "f", 0) + (files === 1 ? " file" : " files") : "")],
                      ["Uses", uniq((a.chains || []).map(function(c) { return (deps[c[1]] || {}).label })).join(", ")],
                      ["Kernel parts", uniq((a.chains || []).map(function(c) { return (kernel[c[2]] || {}).label })).join(", ")]]
            d.listLabel = "File paths"
            d.list = [((a.path || {}).full || "") + ((a.path || {}).perm ? " · " + a.path.perm : "")].concat(full ? (full.more || []) : ((a.path || {}).more || []))
            if (a.flatpak) d.may = a.flatpak.may || []
            d.note = full ? full.note : (a.source === "Flatpak" ? "Runs in a sandbox with its own runtime, so it cannot read your files unless you allow it."
                                                               : "Uses the shared system libraries, which update with Ubuntu security fixes.")
            d.isApp = true; d.item = a
        } else if (kind === "p" && a) {
            var p = a.path || {}
            d.kicker = a.model ? (a.source === "Cloud" ? "Key file" : "Model file") : "Files path"; d.title = p.short || ""; d.sub = "Belongs to " + a.name
            d.rows = [["Full path", p.full || ""], ["Owner and group", (p.perm || "").split(" ")[0]], ["Permissions", p.words || "Not readable here"]]
            if (a.model && a.file_rule) d.rows.push(["Agent", a.file_rule])
            d.listLabel = "Also installed at"; d.list = full ? (full.more || []) : (p.more || [])
        } else if (kind === "u") {
            var uu = users[id] || {}
            d.kicker = uu.kicker || "Account"; d.title = uu.title || id; d.sub = "User and groups"; d.rows = uu.rows || []
            d.listLabel = "Runs as it"; d.list = using(function(c) { return c[0] === id }); d.note = uu.note || ""
        } else if (kind === "d") {
            var dd = deps[id] || { label: "No shared libraries", note: "It uses only its own files." }
            var us = using(function(c) { return (c[1] || "self") === id })
            d.kicker = "Dependency"; d.title = dd.label || id; d.sub = dd.pkg ? dd.pkg + (dd.version ? " " + dd.version : "") : ""
            d.rows = (dd.path ? [["Path", dd.path]] : []).concat([["Used by", us.length + (us.length === 1 ? " item" : " items") + " here"]])
            d.listLabel = "Needed by"; d.list = us; d.note = dd.note || ""
        } else if (kind === "k") {
            var kk = kernel[id] || {}
            var ks = using(function(c) { return c[2] === id })
            d.kicker = "Kernel part"; d.title = kk.label || id; d.sub = "Linux " + (kernelVersion || "") + (kernelVersion ? " " : "") + "(the kernel)"
            d.rows = [["Access", kk.access || ""], ["Reached by", ks.length + (ks.length === 1 ? " item" : " items") + " here"]]
            if ((kk.groups || []).length) d.rows.push(["You", (kk.in_groups || []).length ? "In group " + kk.in_groups.join(" and ") : "Not in " + kk.groups.join(" or ")])
            d.listLabel = "Reached by"; d.list = ks; d.note = kk.note || ""
        }
        return d
    }
    readonly property var mayColors: ({ ok: ["Allowed", app.th.good], ask: ["Asks first", app.th.helm ? app.th.amberText : app.th.amberText], no: ["No", app.th.muted] })

    Rectangle { width: 1; height: parent.height; color: app.th.line }

    Flickable {
        id: fl
        x: 16; y: 14; width: parent.width - 30
        height: parent.height - 14 - (btns.visible ? btns.height + 14 : 6)
        contentHeight: col.implicitHeight + 8
        clip: true; boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: fl.contentHeight > fl.height ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff }
        ColumnLayout {
            id: col
            width: fl.width - 6; spacing: 8
            Label2 { label: dp.det.kicker; font.pixelSize: app.fs(11.5) }
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: dp.det.title; wrapMode: Text.WrapAtWordBoundaryOrAnywhere; maximumLineCount: 3; elide: Text.ElideRight
                   font.family: app.th.font; font.pixelSize: app.fs(16.5); font.weight: Font.Bold; color: app.th.text }
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; Layout.topMargin: -6; visible: text !== ""; text: dp.det.sub; wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            Rectangle {
                Layout.fillWidth: true; visible: dp.det.rows.length > 0
                implicitHeight: rowsCol.implicitHeight
                radius: app.th.cardRadius; color: app.th.card; border.width: 1; border.color: app.th.line
                Column {
                    id: rowsCol; width: parent.width
                    Repeater {
                        model: dp.det.rows
                        delegate: Item {
                            width: rowsCol.width; height: rv.y + rv.implicitHeight + 7
                            Text { textFormat: Text.PlainText; id: rk; x: 10; y: 6; width: parent.width - 20; text: modelData[0]; elide: Text.ElideRight
                                   font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                            Text { textFormat: Text.PlainText; id: rv; x: 10; y: rk.y + rk.implicitHeight; width: parent.width - 20; text: modelData[1] || "—"
                                   wrapMode: Text.WrapAtWordBoundaryOrAnywhere; font.family: app.th.mono; font.pixelSize: app.fs(11.5); color: app.th.text }
                            Rectangle { visible: index < dp.det.rows.length - 1; anchors.bottom: parent.bottom; width: parent.width; height: 1; color: app.th.line }
                        }
                    }
                }
            }
            Label2 { visible: dp.det.list.length > 0; label: dp.det.listLabel; font.pixelSize: app.fs(11.5) }
            Repeater {
                model: dp.det.list
                delegate: Rectangle {
                    Layout.fillWidth: true; implicitHeight: lt.implicitHeight + 10; radius: app.th.radius; color: app.th.soft
                    Text { textFormat: Text.PlainText; id: lt; x: 8; y: 5; width: parent.width - 16; text: modelData; wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                           font.family: app.th.mono; font.pixelSize: app.fs(11); color: app.th.text }
                }
            }
            Label2 { visible: dp.det.may.length > 0; label: "What it may do"; font.pixelSize: app.fs(11.5) }
            Rectangle {
                Layout.fillWidth: true; visible: dp.det.may.length > 0
                implicitHeight: mayCol.implicitHeight
                radius: app.th.cardRadius; color: app.th.card; border.width: 1; border.color: app.th.line
                Column {
                    id: mayCol; width: parent.width
                    Repeater {
                        model: dp.det.may
                        delegate: Item {
                            width: mayCol.width; height: Math.max(mk.y + mk.implicitHeight + mv.implicitHeight, ms.implicitHeight) + 10
                            Text { textFormat: Text.PlainText; id: mk; x: 10; y: 5; width: parent.width - ms.width - 26; text: modelData[0]; elide: Text.ElideRight
                                   font.family: app.th.font; font.pixelSize: app.fs(11.5); font.weight: Font.DemiBold; color: app.th.text }
                            Text { textFormat: Text.PlainText; id: mv; x: 10; y: mk.y + mk.implicitHeight; width: mk.width; text: modelData[1]; wrapMode: Text.Wrap
                                   font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                            Text { textFormat: Text.PlainText; id: ms; anchors.right: parent.right; anchors.rightMargin: 10; y: 5
                                   text: (dp.mayColors[modelData[2]] || ["", ""])[0]
                                   font.family: app.th.font; font.pixelSize: app.fs(11.5); font.weight: Font.Bold
                                   color: (dp.mayColors[modelData[2]] || ["", app.th.muted])[1] }
                            Rectangle { visible: index < dp.det.may.length - 1; anchors.bottom: parent.bottom; width: parent.width; height: 1; color: app.th.line }
                        }
                    }
                }
            }
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; visible: dp.det.note !== ""; text: dp.det.note; wrapMode: Text.Wrap
                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
        }
    }

    // Open and Remove, at the bottom
    ColumnLayout {
        id: btns
        visible: dp.det.isApp
        x: 16; width: parent.width - 36; spacing: 6
        anchors.bottom: parent.bottom; anchors.bottomMargin: 14
        readonly property var a: dp.det.item || ({})
        readonly property bool removable: !!a.removable
        RowLayout {
            Layout.fillWidth: true; spacing: 8
            Btn {
                Layout.fillWidth: true; Layout.preferredWidth: 100; kind: "primary"
                text: btns.a.model ? "Change permissions" : "Open"
                enabled2: btns.a.model ? true : !!btns.a.can_open
                onClicked: if (btns.a.model) dp.changePermissions(btns.a); else if (btns.a.can_open) dp.openApp(btns.a)
            }
            Rectangle {
                visible: btns.removable
                Layout.fillWidth: true; Layout.preferredWidth: 100; implicitHeight: 34; radius: app.th.radius
                color: rmma.containsMouse ? app.th.dangerSoft : app.th.card
                border.width: 1; border.color: app.th.danger
                Text { textFormat: Text.PlainText; anchors.centerIn: parent; text: app.th.up("Remove…"); font.family: app.th.font; font.pixelSize: app.fs(13)
                       font.weight: Font.DemiBold; font.letterSpacing: app.th.caps ? 1 : 0; color: app.th.danger }
                MouseArea { id: rmma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: dp.removeApp(btns.a) }
            }
        }
        Text { textFormat: Text.PlainText;
            Layout.fillWidth: true; wrapMode: Text.Wrap
            text: btns.a.model ? (btns.a.why_not || "")
                : btns.removable ? "Remove asks you first and shows which shared parts stay for other apps."
                : (btns.a.why_not || "Part of Svareon, so it can't be removed here.")
            font.family: app.th.font; font.pixelSize: app.fs(11.5); color: app.th.muted
        }
    }
}
