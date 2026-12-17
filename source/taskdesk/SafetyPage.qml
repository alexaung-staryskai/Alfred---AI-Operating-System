import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import QtQuick.Templates as T
import "askwords.js" as AskWords
import "esc.js" as Esc

// Safety (v0.5): what the AI did today, what it was stopped from doing, and what it may touch.
// GET /api/safety, POST /api/safety/permission {id, kind}, undo through POST /api/actions/<id>/undo.
Item {
    id: sf
    property var d: ({})
    property string tab: "all"          // all | asked | auto | blocked
    property bool explain: false
    property bool guardCompact: false   // snapshot hook sec-guard-tries: How it works folded, so the attempts show
    // Blocked attempts other than the injection guard's and your policies' (those have their own section, with no Allow button)
    readonly property var otherBlocked: (sf.d.blocked || []).filter(function(r) { return ["guard", "protect", "policy"].indexOf(r.kind) < 0 })
    property var shown: ({})            // blocked attempts whose hidden text is open
    function load() {
        app.api("GET", "/api/safety", null, function(o, code) {
            if (code === 200 && o) sf.d = o
            else if (code === 404) sf.loadOld()
        })
    }
    // An older service without /api/safety: today's rows from the action log, the seal check, and the access list.
    property bool old: false
    readonly property var blockedKinds: ["guard.block", "tool.stopped", "access.denied", "command.denied"]
    function loadOld() {
        sf.old = true
        var day = Qt.formatDate(new Date(), "yyyy-MM-dd"), nd = {}, k
        for (k in sf.d) nd[k] = sf.d[k]
        app.api("GET", "/api/actions?limit=500&from=" + day + "&to=" + day, null, function(o, code) {
            if (code !== 200 || !o) return
            var rows = (o.actions || []).map(function(r) {
                var blocked = sf.blockedKinds.indexOf(r.kind) >= 0, asked = !!(r.asked || r.by_user === false && r.grant)
                return { time: r.ts, task: r.task_title || "", act: r.summary || AskWords.activity(r.kind), kind: blocked ? "blocked" : asked ? "asked" : "auto",
                         how: blocked ? "Blocked" : asked ? "You allowed it" : "Automatic", undo_id: r.can_undo && !r.undone ? r.id : null }
            })
            var c = o.counts || {}, m = {}
            for (k in sf.d) m[k] = sf.d[k]
            m.today = rows
            m.blocked = rows.filter(function(r) { return r.kind === "blocked" }).map(function(r) { return { time: r.time, title: r.act, text: "", task: r.task } })
            m.stats = [{ label: "Actions today", n: c.today !== undefined ? c.today : rows.length, sub: "" }, { label: "Asked you", n: c.asked || 0, sub: "" },
                       { label: "Blocked", n: c.blocked || 0, sub: "" }, { label: "Can be undone", n: c.undoable || 0, sub: "" }]
            sf.d = m
        })
        app.api("GET", "/api/actions/verify", null, function(o, code) {
            if (code !== 200 || !o) return
            var m = {}; for (var k2 in sf.d) m[k2] = sf.d[k2]
            m.seal = { ok: !!o.ok, broken_at: o.ok ? null : ((o.broken || [])[0] || {}).ts || null, note: "" }
            sf.d = m
        })
        app.api("GET", "/api/access", null, function(o, code) {
            if (code !== 200 || !o) return
            var m = {}; for (var k3 in sf.d) m[k3] = sf.d[k3]
            m.permissions = (o.grants || []).map(function(g) {
                return { id: g.id, name: (g.task_title ? g.task_title + ": " : "") + AskWords.grantWords(g.kind) + (g.scope ? " " + String(g.scope).replace(app.home, "~") : ""),
                         what: g.standing ? "Every run" : "Until the task ends", kind: "grant", btn: "Revoke", old: true }
            })
            sf.d = m
        })
    }
    Timer { interval: 4000; running: sf.visible; repeat: true; triggeredOnStart: true; onTriggered: sf.load() }

    function escH(t) { return Esc.esc(t) }    // v0.8.2: the shared escape (esc.js)
    // A blocked command: Allow once, Always allow <word>, or Keep blocked (POST /api/safety/blocked/<id>/allow {how})
    property string busyId: ""
    function allowBlocked(b, how, scope) {
        sf.busyId = b.id
        app.api("POST", "/api/safety/blocked/" + b.id + "/allow", scope ? { how: how, scope: scope } : { how: how }, function(o, code) {
            sf.busyId = ""
            if (code === 200 && o) app.say(o.words || "Done.")
            else app.say((o && o.error) || "That didn't work.")
            sf.load()
        })
    }
    // v0.6 Always allow: a check first, with how much to allow. The default is only this exact command (Alex, 13 Dec).
    property var alwaysRow: ({})
    property string alwaysScope: "exact"
    Popup {
        id: alwaysAsk
        parent: T.Overlay.overlay
        modal: true; focus: true
        width: Math.min(560, (parent ? parent.width : 600) - 40)
        x: parent ? (parent.width - width) / 2 : 0; y: parent ? (parent.height - height) / 4 : 0
        background: Rectangle { color: app.th.card; radius: app.th.radius; border.width: 1; border.color: app.th.line }
        contentItem: ColumnLayout {
            spacing: 10
            Text { text: "Always allow this for the AI?"; font.family: app.th.font; font.pixelSize: app.fs(16); font.weight: Font.Bold; color: app.th.text }
            Rectangle { Layout.fillWidth: true; implicitHeight: acmd.implicitHeight + 14; radius: app.th.radius; color: app.th.codeBg
                Text { textFormat: Text.PlainText; id: acmd; x: 8; y: 7; width: parent.width - 16; wrapMode: Text.WrapAnywhere; text: sf.alwaysRow.cmd || ""
                       font.family: app.th.mono; font.pixelSize: app.fs(13); color: app.th.text } }
            Repeater {
                model: [["exact", "Only this exact command", "The same words, nothing more. Recommended."],
                        ["word", "Any " + (sf.alwaysRow.word || "") + " command", "Every " + (sf.alwaysRow.word || "") + " command the AI asks to run, whatever follows it."]]
                delegate: Rectangle {
                    visible: modelData[0] === "exact" || !!sf.alwaysRow.word
                    Layout.fillWidth: true; implicitHeight: srow.implicitHeight + 14; radius: app.th.radius
                    color: sf.alwaysScope === modelData[0] ? app.th.soft : "transparent"
                    border.width: 1; border.color: sf.alwaysScope === modelData[0] ? app.th.accent : app.th.line
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: sf.alwaysScope = modelData[0] }
                    RowLayout { id: srow; x: 10; width: parent.width - 20; anchors.verticalCenter: parent.verticalCenter; spacing: 10
                        Rectangle { implicitWidth: 16; implicitHeight: 16; radius: 8; border.width: 2; border.color: app.th.accent; color: "transparent"
                                    Rectangle { anchors.centerIn: parent; width: 8; height: 8; radius: 4; color: app.th.accent; visible: sf.alwaysScope === modelData[0] } }
                        ColumnLayout { Layout.fillWidth: true; spacing: 1
                            Text { textFormat: Text.PlainText; text: modelData[1]; font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap; text: modelData[2]; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted } } }
                }
            }
            Text { Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.StyledText
                   text: "<b>What changes:</b> Terminal commands › " + sf.escH(sf.alwaysRow.group_name || "Everything else") + " › "
                         + sf.escH(sf.alwaysScope === "exact" ? (sf.alwaysRow.cmd || "") : (sf.alwaysRow.word || "")) + ": Blocked → Allowed"
                   font.family: app.th.font; font.pixelSize: app.fs(12.5); color: app.th.text }
            Text { Layout.fillWidth: true; wrapMode: Text.Wrap
                   text: "Still only in the AI terminal, under its own limited account, without administrator rights. You can change it back on the Terminal commands page at any time."
                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            RowLayout { Layout.fillWidth: true; spacing: 8
                Item { Layout.fillWidth: true }
                Btn { text: "Cancel"; onClicked: alwaysAsk.close() }
                Btn { kind: "primary"; text: "Always allow"; onClicked: { alwaysAsk.close(); sf.allowBlocked(sf.alwaysRow, "always", sf.alwaysScope) } } }
        }
    }
    // Undo asks first, naming what it puts back (as the Action log does).
    property var undoRow: ({})
    Popup {
        id: undoAsk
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
            Text { text: "Undo this action?"; font.family: app.th.font; font.pixelSize: app.fs(18); font.weight: Font.DemiBold; color: app.th.text }
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap
                   text: (sf.undoRow.act || "") + "\n\nThis puts things back as they were before it. Changes made since then are lost."
                   font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text }
            RowLayout {
                Layout.fillWidth: true; spacing: 8
                Item { Layout.fillWidth: true }
                Btn { text: "Cancel"; kind: "ghost"; onClicked: undoAsk.close() }
                Btn { text: "Undo it"; kind: "primary"
                      onClicked: {
                          undoAsk.close()
                          app.api("POST", "/api/actions/" + sf.undoRow.undo_id + "/undo", {}, function(o, code) {
                              app.say(code === 200 ? "Undone." : ((o && o.error) || "That couldn't be undone.")); sf.load() })
                      } }
            }
        }
    }

    readonly property var s: app.safety
    readonly property var seal: (s.seal && s.seal.ok === false) ? s.seal : (d.seal || s.seal || { ok: true })
    function howKind(r) {
        if (r.kind) return r.kind
        if (r["class"]) return r["class"]          // the service's word: asked | auto | blocked
        var h = String(r.how || "").toLowerCase()
        return h.indexOf("blocked") >= 0 ? "blocked" : (h.indexOf("you allowed") >= 0 || h.indexOf("you said") >= 0 || h.indexOf("asked") >= 0) ? "asked" : "auto"
    }
    readonly property var rows: (d.today || []).filter(function(r) { return sf.tab === "all" || sf.howKind(r) === sf.tab })
    function tm(t) { return typeof t === "number" ? app.hm(t) : String(t || "") }

    component Chip: Rectangle {
        property string text: ""
        property color dot: app.th.good
        signal clicked()
        implicitHeight: 30; implicitWidth: crow.implicitWidth + 20; radius: app.th.helm ? 3 : 15
        color: app.th.card; border.width: 1; border.color: app.th.line
        Row { id: crow; anchors.centerIn: parent; spacing: 6
              Rectangle { width: 8; height: 8; radius: 4; color: parent.parent.dot; anchors.verticalCenter: parent.verticalCenter }
              Text { textFormat: Text.PlainText; text: parent.parent.text; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text; anchors.verticalCenter: parent.verticalCenter } }
    }
    component Card: Rectangle {
        default property alias content: cin.data
        radius: app.th.cardRadius; color: app.th.card; border.width: 1; border.color: app.th.line
        implicitHeight: cin.childrenRect.height + 24
        Item { id: cin; x: 14; y: 12; width: parent.width - 28; height: childrenRect.height }
    }

    ColumnLayout {
        x: 24; y: 18; width: parent.width - 48; height: parent.height - 36; spacing: 14
        // title and status chips
        RowLayout {
            Layout.fillWidth: true; spacing: 16
            ColumnLayout {
                Layout.fillWidth: true; spacing: 2
                Text { textFormat: Text.PlainText; text: app.th.up("Safety"); font.family: app.th.font; font.pixelSize: app.fs(22); font.weight: Font.Bold; font.letterSpacing: app.th.caps ? 1.5 : 0; color: app.th.text }
                Text { Layout.fillWidth: true; wrapMode: Text.WordWrap
                       text: "What the AI did today, what it was stopped from doing, and what it may touch. Only you can change this page."
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
            }
            Flow {
                id: chipFlow
                readonly property real natural: (ch1.visible ? ch1.width + spacing : 0) + (ch2.visible ? ch2.width + spacing : 0) + (ch3.visible ? ch3.width : 0)
                Layout.preferredWidth: Math.min(natural, sf.width * 0.5); Layout.alignment: Qt.AlignTop; spacing: 6
                Chip { id: ch1; visible: sf.s.guard_on !== undefined; text: sf.s.guard_on === false ? "Injection guard off" : "Injection guard on"; dot: sf.s.guard_on === false ? app.th.danger : app.th.good }
                Chip { id: ch2; visible: sf.s.sandbox_on !== undefined; text: sf.s.sandbox_on === false ? "Command sandbox off" : "Command sandbox on"; dot: sf.s.sandbox_on === false ? app.th.danger : app.th.good }
                Chip { id: ch3; visible: !!(sf.s.seal || sf.d.seal); text: sf.seal.ok === false ? "Action log seal broken" : "Action log sealed"; dot: sf.seal.ok === false ? app.th.danger : app.th.good }
            }
        }
        // the action log was deleted
        Rectangle {
            visible: sf.seal.ok === false
            Layout.fillWidth: true; implicitHeight: sealCol.implicitHeight + 20
            radius: app.th.cardRadius; color: app.th.dangerSoft; border.width: 1.5; border.color: app.th.danger
            ColumnLayout {
                id: sealCol; x: 14; y: 10; width: parent.width - 28; spacing: 6
                RowLayout {
                    Layout.fillWidth: true; spacing: 12
                    LineIcon { width: 20; height: 20; name: "warn"; ink: app.th.danger }
                    Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; textFormat: Text.StyledText
                           text: "<b>The action log was deleted outside Svareon" + (sf.seal.broken_at ? " at " + sf.tm(sf.seal.broken_at) : "") + ".</b> Actions before then can't be checked or undone."
                                 + (sf.seal.broken_at ? " A new sealed log started at " + sf.tm(sf.seal.broken_at) + "." : "")
                           font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                    Btn { small: true; text: sf.explain ? "Hide" : "What this means"; onClicked: sf.explain = !sf.explain }
                }
                Text { textFormat: Text.PlainText; visible: sf.explain; Layout.fillWidth: true; wrapMode: Text.WordWrap
                       text: sf.seal.note || "Every action is written to a log that is sealed, so a change to it shows. The whole log was removed by something outside Svareon, so older actions can't be proved or undone. Svareon keeps working and seals every new action."
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
            }
        }
        // stats
        RowLayout {
            Layout.fillWidth: true; spacing: 12
            visible: (sf.d.stats || []).length > 0
            Repeater {
                model: (sf.d.stats || []).slice(0, 4)
                delegate: Rectangle {
                    Layout.fillWidth: true; Layout.preferredWidth: 1; implicitHeight: stc.implicitHeight + 24
                    radius: app.th.cardRadius; color: app.th.card; border.width: 1; border.color: app.th.line
                    ColumnLayout {
                        id: stc; x: 14; y: 12; width: parent.width - 28; spacing: 0
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: modelData.label || ""; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                        Text { textFormat: Text.PlainText; text: modelData.n !== undefined ? modelData.n : ""; font.family: app.th.mono; font.pixelSize: 28; font.weight: Font.DemiBold
                               color: /block/i.test(modelData.label || "") && modelData.n ? app.th.danger : /undo/i.test(modelData.label || "") ? app.th.good : app.th.text }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: modelData.sub || ""; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                    }
                }
            }
        }
        // today's actions | blocked attempts and permissions
        RowLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; spacing: 16
            Rectangle {
                id: tableBox
                // narrow (a small screen): the Task column folds into the Action column
                readonly property bool narrow: width < 600
                Layout.fillWidth: true; Layout.fillHeight: true
                radius: app.th.cardRadius; color: app.th.card; border.width: 1; border.color: app.th.line
                clip: true
                ColumnLayout {
                    anchors.fill: parent; spacing: 0
                    RowLayout {
                        Layout.fillWidth: true; Layout.margins: 10; Layout.leftMargin: 14; Layout.rightMargin: 14; spacing: 10
                        Text { visible: tableBox.width > 520; text: "Today's actions"; font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.Bold; color: app.th.text }
                        Item { Layout.fillWidth: true }
                        Rectangle {
                            implicitWidth: tabRow.implicitWidth + 6; implicitHeight: 32; radius: app.th.radius; color: "transparent"; border.width: 1; border.color: app.th.line
                            Row {
                                id: tabRow; anchors.centerIn: parent; spacing: 2
                                Repeater {
                                    model: [["all", "All"], ["asked", "Asked you"], ["auto", "Automatic"], ["blocked", "Blocked"]]
                                    delegate: Rectangle {
                                        width: tbl.implicitWidth + 20; height: 26; radius: app.th.radius
                                        color: sf.tab === modelData[0] ? app.th.soft : (tbma.containsMouse ? app.th.hover : "transparent")
                                        Text { textFormat: Text.PlainText; id: tbl; anchors.centerIn: parent; text: modelData[1]; font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: app.th.text }
                                        MouseArea { id: tbma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: sf.tab = modelData[0] }
                                    }
                                }
                            }
                        }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: app.th.line }
                    // the table
                    RowLayout {
                        id: thead
                        Layout.fillWidth: true; Layout.leftMargin: 14; Layout.rightMargin: 14; Layout.topMargin: 6; Layout.bottomMargin: 6; spacing: 10
                        Repeater {
                            model: [["Time", 9, 11], ["Task", 22, 0], ["Action", 36, 50], ["How it was allowed", 23, 27], ["", 10, 12]]
                            delegate: Text { textFormat: Text.PlainText; visible: !tableBox.narrow || modelData[2] > 0; Layout.fillWidth: true
                                             Layout.minimumWidth: index === 4 ? 64 : (index === 0 ? 44 : 0)
                                             Layout.preferredWidth: tableBox.narrow ? modelData[2] : modelData[1]; elide: Text.ElideRight
                                             text: tableBox.narrow && index === 3 ? "Allowed" : modelData[0]
                                             font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.muted }
                        }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: app.th.line }
                    ListView {
                        Layout.fillWidth: true; Layout.fillHeight: true
                        clip: true; boundsBehavior: Flickable.StopAtBounds
                        model: sf.rows
                        ScrollBar.vertical: ScrollBar {}
                        delegate: Item {
                            width: ListView.view.width; height: trow.implicitHeight + 14
                            readonly property string hk: sf.howKind(modelData)
                            RowLayout {
                                id: trow; x: 14; y: 7; width: parent.width - 28; spacing: 10
                                Text { textFormat: Text.PlainText; Layout.fillWidth: true; Layout.minimumWidth: 44; Layout.preferredWidth: tableBox.narrow ? 11 : 9; Layout.alignment: Qt.AlignTop; text: sf.tm(modelData.time); font.family: app.th.mono; font.pixelSize: app.fs(13); color: app.th.muted }
                                Text { textFormat: Text.PlainText; visible: !tableBox.narrow; Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.preferredWidth: 22; Layout.alignment: Qt.AlignTop; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                                       text: modelData.task || ""; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                                Text { Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.preferredWidth: tableBox.narrow ? 50 : 36; Layout.alignment: Qt.AlignTop; wrapMode: Text.Wrap; maximumLineCount: tableBox.narrow ? 4 : 3; elide: Text.ElideRight
                                       textFormat: Text.StyledText
                                       text: sf.escH(modelData.act || "") + (tableBox.narrow && modelData.task ? "<br><font color='" + app.th.muted + "'>" + sf.escH(modelData.task) + "</font>" : "")
                                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                                Text { textFormat: Text.PlainText; Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.preferredWidth: tableBox.narrow ? 27 : 23; Layout.alignment: Qt.AlignTop; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                                       text: modelData.how || ""; font.family: app.th.font; font.pixelSize: app.fs(13)
                                       color: parent.parent.hk === "blocked" ? app.th.danger : parent.parent.hk === "asked" ? app.th.text : app.th.muted }
                                Item {
                                    Layout.fillWidth: true; Layout.preferredWidth: tableBox.narrow ? 12 : 10; Layout.minimumWidth: 64
                                    Layout.alignment: Qt.AlignTop; implicitHeight: 26
                                    Btn { visible: !!modelData.undo_id; small: true; text: "Undo"
                                          onClicked: { sf.undoRow = modelData; undoAsk.open() } }
                                }
                            }
                            Rectangle { anchors.bottom: parent.bottom; x: 14; width: parent.width - 28; height: 1; color: app.th.line; visible: index < sf.rows.length - 1 }
                        }
                        Text { textFormat: Text.PlainText; visible: sf.rows.length === 0; anchors.centerIn: parent; width: parent.width - 40; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                               text: sf.tab === "blocked" ? "Nothing was blocked today." : "No actions yet today."
                               font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                    }
                }
            }
            // right: blocked attempts, permissions
            ScrollView {
                id: rsv
                Layout.preferredWidth: sf.width >= 1600 ? 480 : sf.width >= 1200 ? 400 : sf.width >= 950 ? 320 : 260; Layout.fillHeight: true
                clip: true; contentWidth: availableWidth
                ColumnLayout {
                    width: rsv.availableWidth; spacing: 12
                    // v0.7: the injection guard, always on (its attempts are listed here, not under Blocked attempts)
                    GuardSection { Layout.fillWidth: true; g: sf.d.guard || ({}); visible: !sf.old; showHow: !sf.guardCompact }
                    Card {
                        Layout.fillWidth: true
                        ColumnLayout {
                            width: parent.width; spacing: 0
                            Text { text: "Blocked attempts"; font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.Bold; color: app.th.text; Layout.bottomMargin: 4 }
                            Text {
                                Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.StyledText
                                linkColor: app.th.dark ? app.th.primary : app.th.accent
                                text: "Which commands need your OK: <a href='x'>Terminal commands</a>"
                                font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
                                onLinkActivated: app.openSettings("commands")
                                MouseArea { anchors.fill: parent; acceptedButtons: Qt.NoButton; cursorShape: parent.hoveredLink ? Qt.PointingHandCursor : Qt.ArrowCursor }
                            }
                            Text { visible: !sf.otherBlocked.length; Layout.fillWidth: true; Layout.topMargin: 4; wrapMode: Text.WordWrap
                                   text: "Nothing was blocked today."; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                            Repeater {
                                model: sf.otherBlocked
                                delegate: ColumnLayout {
                                    Layout.fillWidth: true; spacing: 2
                                    readonly property bool open: !!sf.shown[index]
                                    RowLayout {
                                        Layout.fillWidth: true; Layout.topMargin: 8; spacing: 8
                                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap; text: modelData.title || ""; font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.Bold; color: app.th.danger }
                                        Text { textFormat: Text.PlainText; Layout.alignment: Qt.AlignTop; text: sf.tm(modelData.time); font.family: app.th.mono; font.pixelSize: app.fs(13); color: app.th.muted }
                                    }
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap; text: modelData.text || ""; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                                    Text { visible: !!modelData.locked; Layout.fillWidth: true; wrapMode: Text.Wrap
                                           text: "It uses admin rights, which are always blocked for the AI. Run it yourself in a terminal if you need it."
                                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                                    Text {
                                        Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.StyledText
                                        linkColor: app.th.dark ? app.th.primary : app.th.accent
                                        text: (modelData.task ? Esc.esc(modelData.task) + " · " : "")
                                              + (modelData.show_text ? "<a href='x'>" + (parent.open ? "Hide it" : Esc.esc(modelData.show_label || "Show the hidden text")) + "</a>" : "")
                                        font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
                                        onLinkActivated: { var m = sf.shown; m[index] = !m[index]; sf.shown = m; sf.shownChanged() }
                                        MouseArea { anchors.fill: parent; acceptedButtons: Qt.NoButton; cursorShape: parent.hoveredLink ? Qt.PointingHandCursor : Qt.ArrowCursor }
                                    }
                                    Rectangle {
                                        visible: parent.open
                                        Layout.fillWidth: true; Layout.topMargin: 4; implicitHeight: hidden.implicitHeight + 16; radius: app.th.radius; color: app.th.codeBg
                                        Text { textFormat: Text.PlainText; id: hidden; x: 8; y: 8; width: parent.width - 16; wrapMode: Text.WrapAnywhere; text: modelData.show_text || ""
                                               font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.text }
                                    }
                                    // a blocked command: let it run (once, or always for its word), or keep it blocked
                                    ColumnLayout {
                                        visible: !!modelData.offer
                                        Layout.fillWidth: true; Layout.topMargin: 6; spacing: 6
                                        Flow {
                                            Layout.fillWidth: true; spacing: 6
                                            Btn { small: true; kind: "primary"; text: "Allow once"; enabled2: sf.busyId === ""; onClicked: sf.allowBlocked(modelData, "once") }
                                            Btn { visible: !modelData.exact_allowed && modelData.word_state !== "allow"; small: true; text: "Always allow"
                                                  enabled2: sf.busyId === ""; onClicked: { sf.alwaysRow = modelData; sf.alwaysScope = "exact"; alwaysAsk.open() } }
                                            Btn { small: true; kind: "ghost"; text: "Keep blocked"; enabled2: sf.busyId === ""; onClicked: sf.allowBlocked(modelData, "keep") }
                                        }
                                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap
                                               text: "Allow once: ask again within " + (modelData.once_minutes || 30) + " minutes and it runs once, still in the sandbox."
                                                     + (modelData.kind === "sandbox" ? " The sandbox still keeps folders and network to what the card allows, so a command that needs them still asks."
                                                                                       : " Always allow changes your command rules.")
                                               font.family: app.th.font; font.pixelSize: app.fs(11.5); color: app.th.muted }
                                    }
                                    Text { textFormat: Text.PlainText;
                                        visible: !!modelData.handled_label
                                        Layout.fillWidth: true; Layout.topMargin: 4; wrapMode: Text.Wrap
                                        text: (modelData.handled_label || "") + (modelData.handled_time ? " · " + modelData.handled_time : "")
                                              + (modelData.handled === "always" ? "  ·  See it in Terminal commands" : "")
                                        MouseArea { anchors.fill: parent; enabled: modelData.handled === "always"; cursorShape: Qt.PointingHandCursor
                                                    onClicked: app.openSettings("commands") }
                                        font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold
                                        color: modelData.handled === "keep" ? app.th.muted : app.th.good
                                    }
                                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; Layout.topMargin: 8; color: app.th.line; visible: index < sf.otherBlocked.length - 1 }
                                }
                            }
                        }
                    }
                    Card {
                        Layout.fillWidth: true
                        ColumnLayout {
                            width: parent.width; spacing: 0
                            Text { text: "Permissions you gave"; font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.Bold; color: app.th.text; Layout.bottomMargin: 4 }
                            Text { visible: !(sf.d.permissions || []).length; Layout.fillWidth: true; Layout.topMargin: 4; wrapMode: Text.WordWrap
                                   text: "None. Tasks ask you each time."; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                            Repeater {
                                model: sf.d.permissions || []
                                delegate: ColumnLayout {
                                    Layout.fillWidth: true; spacing: 0
                                    RowLayout {
                                        Layout.fillWidth: true; Layout.topMargin: 7; Layout.bottomMargin: 7; spacing: 10
                                        ColumnLayout {
                                            Layout.fillWidth: true; spacing: 0
                                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap; text: modelData.name || ""; font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold
                                                   font.strikeout: !!modelData.off; color: app.th.text }
                                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap; text: modelData.what || ""; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                                        }
                                        Rectangle {
                                            visible: !modelData.off
                                            implicitWidth: pbl.implicitWidth + 20; implicitHeight: 28; radius: app.th.radius
                                            color: pbma.containsMouse ? app.th.hover : app.th.soft; border.width: 1; border.color: app.th.danger
                                            Text { textFormat: Text.PlainText; id: pbl; anchors.centerIn: parent; text: modelData.btn || (modelData.kind === "setting" ? "Turn off" : "Revoke")
                                                   font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: app.th.danger }
                                            MouseArea { id: pbma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                                        onClicked: app.api("POST", modelData.old ? "/api/access/revoke" : "/api/safety/permission", modelData.old ? { id: modelData.id } : { id: modelData.id, kind: modelData.kind }, function(o, code) {
                                                            if (code === 200) app.say(modelData.kind === "setting" ? "Turned off. Tasks will ask again." : "Revoked. Tasks will ask again.")
                                                            sf.load(); app.refresh() }) }
                                        }
                                    }
                                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: app.th.line; visible: index < (sf.d.permissions || []).length - 1 }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
