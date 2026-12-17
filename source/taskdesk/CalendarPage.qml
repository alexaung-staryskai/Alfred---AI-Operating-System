import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Calendar: your events, events the AI added after you said OK, and synced or imported ones.
// Everything is kept on this computer. The AI suggests; it never adds or moves an event
// without an OK card.
Item {
    id: cp
    property string view: "week"            // week | month
    property date anchor: new Date()         // a day inside the shown range
    property var events: []
    property var conns: []
    property var sel: null                   // the event picked on the grid
    readonly property int h0: 7              // first hour shown in week view
    readonly property int h1: 22             // last hour shown
    readonly property int rowH: 40

    function dayStart(d) { var x = new Date(d); x.setHours(0, 0, 0, 0); return x }
    function weekStart(d) { var x = dayStart(d); var wd = (x.getDay() + 6) % 7; x.setDate(x.getDate() - wd); return x }
    function monthStart(d) { var x = dayStart(d); x.setDate(1); return x }
    function rangeStart() { return view === "week" ? weekStart(anchor) : weekStart(monthStart(anchor)) }
    function rangeDays() { return view === "week" ? 7 : 42 }
    function addDays(d, n) { var x = new Date(d); x.setDate(x.getDate() + n); return x }
    function sameDay(a, b) { return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate() }
    function evsOn(day) {
        var s = dayStart(day).getTime() / 1000, e = s + 86400
        return events.filter(function(v) { return v.end > s && v.start < e })
    }
    function hm(ts) { return Qt.formatTime(new Date(ts * 1000), "HH:mm") }
    function kindName(k) { return ({ you: "You", ai: "AI (you said OK)", google: "Google", microsoft: "Outlook", "import": "Imported", planned: "Reminders and repeats (from Tasks)" })[k] || k }
    function title() {
        if (view === "month") return Qt.formatDate(anchor, "MMMM yyyy")
        var a = rangeStart(), b = addDays(a, 6)
        return Qt.formatDate(a, "d MMM") + " – " + Qt.formatDate(b, "d MMM yyyy")
    }
    function load() {
        var a = rangeStart().getTime() / 1000
        app.api("GET", "/api/calendar?start=" + a + "&end=" + (a + rangeDays() * 86400), null, function(o) {
            if (!o) return
            // Reminders and repeating tasks are a read-only layer: change them in the task, not here.
            cp.events = (o.events || []).concat((o.planned || []).map(function(p) {
                return { id: "p-" + p.task + "-" + p.start, title: p.title.split(" · ")[0], start: p.start, end: p.start + 1800, all_day: p.through_day ? 1 : 0,
                         kind: "planned", planned: true, task: p.task, notes: (p.kind === "reminder" ? "Reminder, " : "Repeating task, ") + p.words + (p.through_day ? " (runs through the day)" : "") }
            }))
            cp.conns = o.connectors || []
            if (cp.sel) { var id = cp.sel.id; cp.sel = null; for (var i = 0; i < cp.events.length; i++) if (cp.events[i].id === id) cp.sel = cp.events[i] }
        })
    }
    function step(n) { anchor = view === "week" ? addDays(anchor, 7 * n) : new Date(anchor.getFullYear(), anchor.getMonth() + n, 1); load() }
    function pickDay(d, hour) {
        fDate.value = Qt.formatDate(d, "yyyy-MM-dd")
        if (hour !== undefined) fTime.value = (hour < 10 ? "0" : "") + hour + ":00"
        fTitle.forceActiveFocus()
    }
    onVisibleChanged: if (visible) load()
    onViewChanged: load()
    Timer { interval: 5000; running: cp.visible; repeat: true; onTriggered: cp.load() }

    RowLayout {
        anchors.fill: parent; anchors.margins: 18; spacing: 14

        // ---- grid
        ColumnLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; spacing: 10
            RowLayout {
                Layout.fillWidth: true; spacing: 8
                PageTitle { title: "Calendar"; Layout.fillWidth: true }
                Btn { small: true; text: "‹"; onClicked: cp.step(-1) }
                Btn { small: true; text: "Today"; onClicked: { cp.anchor = new Date(); cp.load() } }
                Btn { small: true; text: "›"; onClicked: cp.step(1) }
                Item { width: 8 }
                Btn { small: true; text: "Week"; kind: cp.view === "week" ? "primary" : "normal"; onClicked: cp.view = "week" }
                Btn { small: true; text: "Month"; kind: cp.view === "month" ? "primary" : "normal"; onClicked: cp.view = "month" }
            }
            Text { textFormat: Text.PlainText; text: cp.title(); font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.DemiBold; color: app.th.text }

            Panel {
                Layout.fillWidth: true; Layout.fillHeight: true; pad: 10
                stripe: app.th.c2

                // Week view
                Item {
                    visible: cp.view === "week"
                    width: parent.width; height: parent.parent.height - 20
                    readonly property real colW: (width - 48) / 7
                    Row {
                        id: wkHead; x: 48; height: 28
                        Repeater {
                            model: 7
                            delegate: Text { textFormat: Text.PlainText;
                                readonly property date d: cp.addDays(cp.rangeStart(), index)
                                width: parent.parent.colW; horizontalAlignment: Text.AlignHCenter
                                text: app.th.up(Qt.formatDate(d, "ddd d"))
                                font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.Bold
                                color: cp.sameDay(d, new Date()) ? app.th.accent : app.th.muted
                            }
                        }
                    }
                    Flickable {
                        id: wkFlick
                        anchors.top: wkHead.bottom; anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
                        contentHeight: (cp.h1 - cp.h0) * cp.rowH; clip: true
                        readonly property real colW: parent.colW
                        Repeater {
                            model: cp.h1 - cp.h0
                            delegate: Item {
                                y: index * cp.rowH; width: wkFlick.width; height: cp.rowH
                                Rectangle { x: 48; width: parent.width - 48; height: 1; color: app.th.line }
                                Text { textFormat: Text.PlainText; text: (cp.h0 + index < 10 ? "0" : "") + (cp.h0 + index) + ":00"; y: 2
                                       font.family: app.th.mono; font.pixelSize: app.fs(11); color: app.th.muted }
                            }
                        }
                        Repeater {
                            model: 7
                            delegate: Item {
                                id: dayCol
                                readonly property date d: cp.addDays(cp.rangeStart(), index)
                                x: 48 + index * wkFlick.colW; width: wkFlick.colW; height: wkFlick.contentHeight
                                Rectangle { width: 1; height: parent.height; color: app.th.line }
                                Rectangle { anchors.fill: parent; visible: cp.sameDay(dayCol.d, new Date()); color: app.th.soft }
                                MouseArea { anchors.fill: parent; onClicked: function(m) { cp.pickDay(dayCol.d, cp.h0 + Math.floor(m.y / cp.rowH)) } }
                                Repeater {
                                    model: cp.evsOn(dayCol.d)
                                    delegate: Rectangle {
                                        readonly property real s0: cp.dayStart(dayCol.d).getTime() / 1000
                                        readonly property real tA: Math.max(0, (modelData.start - s0) / 3600 - cp.h0)
                                        readonly property real tB: Math.min(cp.h1 - cp.h0, (modelData.end - s0) / 3600 - cp.h0)
                                        visible: !modelData.all_day && tB > 0 && tA < cp.h1 - cp.h0
                                        x: 3; width: parent.width - 6
                                        y: tA * cp.rowH + 1; height: Math.max(18, (tB - tA) * cp.rowH - 2)
                                        radius: app.th.radius
                                        color: app.evColor(modelData.kind)
                                        border.width: cp.sel && cp.sel.id === modelData.id ? 2 : 0
                                        border.color: app.th.text
                                        clip: true
                                        Text { textFormat: Text.PlainText;
                                            x: 5; y: 2; width: parent.width - 8; wrapMode: Text.WordWrap; maximumLineCount: 3; elide: Text.ElideRight
                                            text: cp.hm(modelData.start) + " " + modelData.title
                                            font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.DemiBold; color: "#120E0A"
                                        }
                                        MouseArea { anchors.fill: parent; onClicked: cp.sel = modelData }
                                    }
                                }
                            }
                        }
                        Component.onCompleted: contentY = (9 - cp.h0) * cp.rowH
                    }
                }

                // Month view
                Item {
                    visible: cp.view === "month"
                    width: parent.width; height: parent.parent.height - 20
                    readonly property real cw: width / 7
                    readonly property real ch: (height - 24) / 6
                    Repeater {
                        model: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
                        Text { textFormat: Text.PlainText; x: index * parent.cw; width: parent.cw; horizontalAlignment: Text.AlignHCenter; text: app.th.up(modelData)
                               font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.Bold; color: app.th.muted }
                    }
                    Repeater {
                        model: 42
                        delegate: Rectangle {
                            id: cell
                            readonly property date d: cp.addDays(cp.rangeStart(), index)
                            readonly property var evs: cp.evsOn(d)
                            x: (index % 7) * parent.cw; y: 24 + Math.floor(index / 7) * parent.ch
                            width: parent.cw; height: parent.ch
                            color: cp.sameDay(d, new Date()) ? app.th.soft : "transparent"
                            border.width: 1; border.color: app.th.line
                            opacity: d.getMonth() === cp.anchor.getMonth() ? 1 : 0.45
                            MouseArea { anchors.fill: parent; onClicked: cp.pickDay(cell.d) }
                            Column {
                                x: 4; y: 3; width: parent.width - 8; spacing: 2
                                Text { textFormat: Text.PlainText; text: cell.d.getDate(); font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.Bold
                                       color: cp.sameDay(cell.d, new Date()) ? app.th.accent : app.th.text }
                                Repeater {
                                    model: cell.evs.slice(0, 3)
                                    delegate: Rectangle {
                                        width: parent.width; height: 16; radius: 2
                                        color: app.evColor(modelData.kind)
                                        Text { textFormat: Text.PlainText; x: 3; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 6; elide: Text.ElideRight
                                               text: (modelData.all_day ? "" : cp.hm(modelData.start) + " ") + modelData.title
                                               font.family: app.th.font; font.pixelSize: app.fs(10); color: "#120E0A" }
                                        MouseArea { anchors.fill: parent; onClicked: cp.sel = modelData }
                                    }
                                }
                                Text { textFormat: Text.PlainText; visible: cell.evs.length > 3; text: "+" + (cell.evs.length - 3) + " more"
                                       font.family: app.th.font; font.pixelSize: app.fs(10); color: app.th.muted }
                            }
                        }
                    }
                }
            }
            // legend
            Flow {
                Layout.fillWidth: true; spacing: 14
                Repeater {
                    model: ["you", "ai", "google", "microsoft", "import", "planned"]
                    Row { spacing: 5
                        Rectangle { width: 10; height: 10; radius: 2; color: app.evColor(modelData); anchors.verticalCenter: parent.verticalCenter }
                        Text { textFormat: Text.PlainText; text: cp.kindName(modelData); font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted } }
                }
            }
        }

        // ---- side panel
        ColumnLayout {
            Layout.preferredWidth: 320; Layout.fillHeight: true; spacing: 12

            Panel {
                Layout.fillWidth: true; stripe: app.th.c1
                ColumnLayout {
                    width: parent.width; spacing: 8
                    SectionHead { text: "Add an event"; block: app.th.c1 }
                    Field { id: fTitle; Layout.fillWidth: true; placeholder: "What is it?" }
                    RowLayout {
                        spacing: 6
                        Field { id: fDate; Layout.preferredWidth: 118; placeholder: "YYYY-MM-DD"; value: Qt.formatDate(new Date(), "yyyy-MM-dd") }
                        Field { id: fTime; Layout.preferredWidth: 72; placeholder: "HH:MM"; value: "09:00" }
                        Field { id: fMin; Layout.preferredWidth: 60; placeholder: "min"; value: "30" }
                        Text { text: "minutes"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                    }
                    Btn {
                        text: "Add"; kind: "primary"
                        onClicked: {
                            if (!fTitle.value.trim()) { app.say("Give the event a title."); return }
                            app.api("POST", "/api/calendar", { title: fTitle.value, start: fDate.value + " " + fTime.value,
                                                               minutes: parseInt(fMin.value) || 30 },
                                    function(o, code) { if (code === 200) { fTitle.value = ""; app.say("Added to your calendar") } else app.say((o && o.error) || "Couldn't add it"); cp.load() })
                        }
                    }
                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap
                           text: "You can also ask in the bar, like \"find me 30 minutes with the team on Thursday\". The AI shows an OK card before it adds anything."
                           font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                }
            }

            Panel {
                Layout.fillWidth: true; visible: !!cp.sel; stripe: cp.sel ? app.evColor(cp.sel.kind) : app.th.c2
                ColumnLayout {
                    width: parent.width; spacing: 6
                    SectionHead { text: "Event"; block: cp.sel ? app.evColor(cp.sel.kind) : app.th.c2 }
                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: cp.sel ? cp.sel.title : ""
                           font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.DemiBold; color: app.th.text }
                    Text { textFormat: Text.PlainText; text: cp.sel ? (cp.sel.all_day ? Qt.formatDate(new Date(cp.sel.start * 1000), "ddd d MMM") + " · all day"
                                          : Qt.formatDateTime(new Date(cp.sel.start * 1000), "ddd d MMM, HH:mm") + " – " + cp.hm(cp.sel.end)) : ""
                           font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                    Text { textFormat: Text.PlainText; text: cp.sel ? "From: " + cp.kindName(cp.sel.kind) : ""; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                    Text { textFormat: Text.PlainText; visible: !!(cp.sel && cp.sel.notes); Layout.fillWidth: true; wrapMode: Text.WordWrap; text: cp.sel ? cp.sel.notes : ""
                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text }
                    RowLayout {
                        visible: !!(cp.sel && cp.sel.planned)
                        Btn { small: true; text: "Open the task"; onClicked: app.openDetails(cp.sel.task) }
                        Btn { small: true; kind: "ghost"; text: "Close"; onClicked: cp.sel = null }
                    }
                    Text { visible: !!(cp.sel && cp.sel.planned); Layout.fillWidth: true; wrapMode: Text.WordWrap
                           text: "Shown from your tasks. Change the time or stop it in the task's window."
                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                    RowLayout {
                        visible: !(cp.sel && cp.sel.planned)
                        spacing: 6
                        Field { id: mvDate; Layout.preferredWidth: 118; placeholder: "YYYY-MM-DD" }
                        Field { id: mvTime; Layout.preferredWidth: 72; placeholder: "HH:MM" }
                        Btn { small: true; text: "Move"
                              onClicked: app.api("POST", "/api/calendar/" + cp.sel.id, { start: mvDate.value + " " + mvTime.value },
                                                 function(o, code) { app.say(code === 200 ? "Moved" : ((o && o.error) || "Couldn't move it")); cp.load() }) }
                    }
                    RowLayout {
                        visible: !(cp.sel && cp.sel.planned)
                        Btn { small: true; kind: "danger"; text: "Delete"
                              onClicked: app.api("DELETE", "/api/calendar/" + cp.sel.id, null, function() { cp.sel = null; cp.load() }) }
                        Btn { small: true; kind: "ghost"; text: "Close"; onClicked: cp.sel = null }
                    }
                    Text { visible: !!(cp.sel && (cp.sel.kind === "google" || cp.sel.kind === "microsoft")); Layout.fillWidth: true; wrapMode: Text.WordWrap
                           text: "This event came from a sync. Changes here stay on this computer."
                           font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                }
            }
            Connections { target: cp; function onSelChanged() { if (cp.sel) { mvDate.value = Qt.formatDate(new Date(cp.sel.start * 1000), "yyyy-MM-dd"); mvTime.value = cp.hm(cp.sel.start) } } }

            Panel {
                Layout.fillWidth: true; stripe: app.th.c4
                ColumnLayout {
                    width: parent.width; spacing: 8
                    SectionHead { text: "Files and sync"; block: app.th.c4 }
                    Field { id: icsPath; Layout.fillWidth: true; placeholder: app.home + "/calendar.ics"; value: app.home + "/calendar.ics" }
                    RowLayout {
                        spacing: 6
                        Btn { small: true; text: "Import .ics"
                              onClicked: app.api("POST", "/api/calendar/import", { path: icsPath.value }, function(o, code) {
                                  app.say(code === 200 ? ("Imported " + o.added + ", skipped " + o.skipped + " already here") : ((o && o.error) || "Couldn't import")); cp.load() }) }
                        Btn { small: true; text: "Export .ics"
                              onClicked: app.api("POST", "/api/calendar/export", { path: icsPath.value }, function(o, code) {
                                  app.say(code === 200 ? "Saved to " + o.path : ((o && o.error) || "Couldn't export")) }) }
                    }
                    Repeater {
                        model: cp.conns
                        delegate: RowLayout {
                            Layout.fillWidth: true; spacing: 6
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: modelData.name + ": " + modelData.status; elide: Text.ElideRight
                                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                            Btn { small: true; text: "Sync"; enabled2: modelData.status === "Connected"
                                  onClicked: app.api("POST", "/api/calendar/sync", { service: modelData.id }, function(o, code) {
                                      app.say(code === 200 ? ("Synced: " + o.added + " new, " + o.updated + " moved") : ((o && o.error) || "Sync failed")); cp.load() }) }
                        }
                    }
                    Text { visible: cp.conns.length && cp.conns.every(function(c) { return c.status !== "Connected" }); Layout.fillWidth: true; wrapMode: Text.WordWrap
                           text: "Connect Google or Microsoft 365 in Settings to sync. Sync only reads; it never changes your online calendar."
                           font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                }
            }
            Item { Layout.fillHeight: true }
        }
    }
}
