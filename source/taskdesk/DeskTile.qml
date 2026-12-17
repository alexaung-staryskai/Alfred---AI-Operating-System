import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// One tile on My dashboard: a pinned task's latest answer. Shows a chart when the answer
// has one, a big number when the answer starts with one, otherwise its first lines.
Rectangle {
    id: tile
    property var t: ({})
    readonly property bool rep: app.repeats(t)
    readonly property bool busy: t.state === "working" || t.state === "queued"
    readonly property string res: t.last_result || ""
    readonly property var lines: app.plain(res)
    readonly property var charts: t.charts || []
    // "6 unread. Two from the bank" -> 6 / unread / Two from the bank
    readonly property var stat: {
        var l = lines[0] || ""
        if (charts.length || lines.length > 3 || l.length > 90) return null
        var m = /^([-+]?\d[\d.,]*\s?(?:%|GB|MB|KB|TB|°C|°F|°)?)\s+(\S+)\s*(.*)$/.exec(l)
        if (!m) return null
        return { v: m[1].trim(), unit: m[2].replace(/[.,:;]$/, ""), cap: (m[3] + (lines.length > 1 ? " " + lines.slice(1).join(" ") : "")).trim() }
    }
    readonly property string note: {
        if (!t.id) return ""
        var parts = []
        if (t.last_result_at) parts.push((rep ? "Updated " : "Ran ") + app.when(t.last_result_at))
        else parts.push("No answer yet")
        if (rep && t.next_run) parts.push("next " + app.when(t.next_run))
        else if (!rep) parts.push(app.kindWord(t))
        return parts.join(" · ")
    }
    radius: app.th.cardRadius
    color: app.th.card
    border.width: 1; border.color: app.dashEdit ? app.th.primary : app.th.line
    clip: true
    // Helm: a colour block on the left edge
    Rectangle { visible: app.th.helm; width: 6; height: parent.height; color: tile.rep ? app.th.c2 : app.th.c1 }

    ColumnLayout {
        x: 16 + (app.th.helm ? 4 : 0); y: 14; width: parent.width - 32 - (app.th.helm ? 4 : 0); height: parent.height - 28
        spacing: 8
        RowLayout {
            Layout.fillWidth: true; spacing: 8
            ColumnLayout {
                Layout.fillWidth: true; spacing: 0
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: tile.t.title || ""; elide: Text.ElideRight
                       font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.Bold; color: app.th.text }
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: tile.note; elide: Text.ElideRight
                       font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            }
            Rectangle {     // repeats: how often, or that it is refreshing now
                visible: tile.rep
                Layout.alignment: Qt.AlignTop
                implicitWidth: lvt.implicitWidth + 16; implicitHeight: 22; radius: app.th.helm ? 2 : 11
                color: app.th.soft
                Text { textFormat: Text.PlainText; id: lvt; anchors.centerIn: parent; text: "↻ " + (tile.busy ? "Refreshing" : app.everyWord(tile.t))
                       font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: tile.busy ? app.th.primary : app.th.good }
            }
            Rectangle {     // run it again now
                visible: tile.rep && !tile.busy && !app.dashEdit
                Layout.alignment: Qt.AlignTop
                implicitWidth: 24; implicitHeight: 22; radius: app.th.radius
                color: rnma.containsMouse ? app.th.hover : "transparent"; border.width: 1; border.color: app.th.line
                Text { anchors.centerIn: parent; text: "▸"; font.pixelSize: app.fs(13); color: app.th.text }
                MouseArea { id: rnma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: app.runNow(tile.t) }
                ToolTip.visible: rnma.containsMouse; ToolTip.text: "Run it again now"; ToolTip.delay: 400
            }
        }

        // ---- the answer
        Item {
            Layout.fillWidth: true; Layout.fillHeight: true
            clip: true
            // nothing yet
            Text { textFormat: Text.PlainText;
                visible: tile.res === "" && !tile.charts.length
                width: parent.width; wrapMode: Text.WordWrap
                text: tile.t.state === "needs_you" ? "Waiting for you. Its answer shows here when it is done."
                    : tile.t.state === "queued" ? "Waiting for its turn."
                    : tile.t.state === "working" ? "Working on the first answer…"
                    : tile.t.state === "failed" || tile.t.state === "stopped" ? "It stopped before it had an answer."
                    : "No answer yet."
                font.family: app.th.font; font.pixelSize: app.fs(13); color: tile.t.state === "needs_you" ? app.th.amberText : app.th.muted
            }
            // a chart, drawn small: the answer's first chart as bars
            Item {
                id: mini
                visible: tile.charts.length > 0
                width: parent.width; height: parent.height
                readonly property var c: tile.charts.length ? tile.charts[0] : ({ title: "", labels: [], values: [] })
                readonly property var vals: (c.values || []).map(function(v) { return Number(v) || 0 })
                readonly property real mx: Math.max.apply(null, vals.map(function(v) { return Math.abs(v) }).concat([1e-9]))
                function fmt(v) { return Math.abs(v) >= 1000 ? Math.round(v).toLocaleString(Qt.locale(), "f", 0) : String(Math.round(v * 100) / 100) }
                Text { textFormat: Text.PlainText; id: mct; width: parent.width; text: mini.c.title || ""; elide: Text.ElideRight
                       font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: app.th.muted }
                Row {
                    id: bars
                    y: mct.height + 4; width: parent.width; height: parent.height - y
                    spacing: Math.max(3, Math.min(10, width / Math.max(1, mini.vals.length) * 0.2))
                    Repeater {
                        model: mini.vals.length
                        delegate: Item {
                            width: (bars.width - bars.spacing * (mini.vals.length - 1)) / Math.max(1, mini.vals.length); height: bars.height
                            readonly property real area: height - 34
                            Rectangle {
                                width: parent.width; y: 16 + parent.area - height; height: Math.max(2, parent.area * Math.abs(mini.vals[index]) / mini.mx)
                                radius: app.th.helm ? 0 : 3; color: app.th.series[0]
                                Rectangle { width: parent.width; height: parent.radius; anchors.bottom: parent.bottom; color: parent.color }
                            }
                            Text { textFormat: Text.PlainText; y: 16 + parent.area - Math.max(2, parent.area * Math.abs(mini.vals[index]) / mini.mx) - height - 1; width: parent.width
                                   horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight; visible: parent.width > 26
                                   text: mini.fmt(mini.vals[index]); font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                            Text { textFormat: Text.PlainText; anchors.bottom: parent.bottom; width: parent.width; horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight
                                   text: (mini.c.labels || [])[index] || ""; font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                        }
                    }
                }
            }
            // a big number
            ColumnLayout {
                visible: !!tile.stat
                width: parent.width; spacing: 2
                RowLayout {
                    spacing: 8
                    Text { textFormat: Text.PlainText; text: tile.stat ? tile.stat.v : ""; font.family: app.th.font; font.pixelSize: app.fs(38); font.weight: Font.Bold; color: app.th.text }
                    Text { textFormat: Text.PlainText; Layout.alignment: Qt.AlignBaseline; text: tile.stat ? tile.stat.unit : ""; font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.muted }
                }
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; maximumLineCount: 3; elide: Text.ElideRight
                       text: tile.stat ? tile.stat.cap : ""; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
            }
            // its first lines
            Column {
                visible: tile.res !== "" && !tile.stat && !tile.charts.length
                width: parent.width; spacing: 4
                Repeater {
                    model: tile.lines.slice(0, 8)
                    delegate: Row {
                        spacing: 8; width: parent.width
                        Rectangle { width: 6; height: 6; radius: app.th.helm ? 0 : 3; y: 7; color: app.th.primary }
                        Text { textFormat: Text.PlainText; width: parent.width - 14; text: modelData; wrapMode: Text.WordWrap; maximumLineCount: 3; elide: Text.ElideRight
                               font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                    }
                }
            }
        }

        // ---- what you can do with it
        RowLayout {
            Layout.fillWidth: true; spacing: 6
            Btn { visible: !app.dashEdit; small: true; text: "Open task"; onClicked: app.openDetails(tile.t.id) }
            Btn { visible: app.dashEdit; small: true
                  text: tile.t.tile === "wide" ? "Make tall" : tile.t.tile === "tall" ? "Make narrow" : "Make wide"
                  onClicked: app.api("POST", "/api/tasks/" + tile.t.id + "/settings",
                                     { tile: tile.t.tile === "wide" ? "tall" : tile.t.tile === "tall" ? "narrow" : "wide" }, function() { app.refresh() }) }
            Item { Layout.fillWidth: true }
            Btn { visible: app.dashEdit; small: true; text: "Unpin"; onClicked: app.pin(tile.t.id, false) }
        }
    }
}
