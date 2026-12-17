import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Time zone list with a search box (Welcome's time zone step, Settings > Display > Date and time).
// zones: GET /api/timezone's "zones" ({name, city, country, note, offset_words}); current: the zone in use.
// Type a city, a country, a region or an offset (Berlin, Germany, Asia, +8, UTC-5). Clicking a row sends picked().
ColumnLayout {
    id: tp
    property var zones: []
    property string current: ""
    property string busy: ""             // the zone being set right now
    property int listHeight: 260
    property string query: ""
    signal picked(string zone)
    spacing: 8

    function norm(s) { return String(s || "").toLowerCase().replace(/_/g, " ") }
    // "+8", "utc+8", "gmt-05:30" -> "utc+08" / "utc-05:30", else ""
    function offsetQuery(q) {
        var m = /^(?:utc|gmt)?\s*([+\-−])\s*(\d{1,2})(?::?(\d{2}))?$/.exec(q.trim())
        if (!m) return ""
        var h = ("0" + m[2]).slice(-2)
        return "utc" + (m[1] === "+" ? "+" : "-") + h + (m[3] ? ":" + m[3] : "")
    }
    readonly property var shown: {
        var q = norm(tp.query).trim(), oq = offsetQuery(q)
        if (!q) return tp.zones
        var words = q.split(/\s+/)
        return tp.zones.filter(function(z) {
            if (oq) return norm(z.offset_words).indexOf(oq) === 0
            var hay = norm(z.name + " " + z.city + " " + (z.country || "") + " " + (z.note || "") + " " + (z.offset_words || ""))
            for (var i = 0; i < words.length; i++) if (hay.indexOf(words[i]) < 0) return false
            return true
        })
    }
    function showCurrent() {
        for (var i = 0; i < shown.length; i++) if (shown[i].name === tp.current) { lv.positionViewAtIndex(i, ListView.Center); return }
    }
    onZonesChanged: Qt.callLater(showCurrent)
    function focusSearch() { qf.forceActiveFocus() }
    function search(q) { qf.text = q; tp.query = q }

    Field {
        id: qf
        Layout.fillWidth: true
        placeholder: "Search a city, country or offset (Berlin, Germany, +8)"
        onEdited: function(v) { tp.query = v }
    }
    Rectangle {
        Layout.fillWidth: true; Layout.preferredHeight: tp.listHeight
        radius: app.th.radius; color: app.th.dark ? Qt.darker(app.th.card, 1.15) : Qt.darker(app.th.card, 1.02)
        border.width: 1; border.color: app.th.line
        ListView {
            id: lv
            anchors.fill: parent; anchors.margins: 4
            clip: true; spacing: 1
            boundsBehavior: Flickable.StopAtBounds
            model: tp.shown
            ScrollBar.vertical: ScrollBar { policy: lv.contentHeight > lv.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
            delegate: Rectangle {
                id: zr
                readonly property bool cur: modelData.name === tp.current
                width: lv.width - 12; height: 40; radius: app.th.radius
                color: cur ? app.th.soft : (zma.containsMouse ? app.th.hover : "transparent")
                border.width: cur ? 1 : 0; border.color: app.th.accent
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10; spacing: 10
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 0
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight
                               text: modelData.city + (modelData.country && modelData.country !== modelData.city ? ", " + modelData.country : "")
                               font.family: app.th.font; font.pixelSize: app.fs(13.5); font.weight: zr.cur ? Font.DemiBold : Font.Normal
                               color: app.th.text }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight
                               text: modelData.name + (modelData.note ? " · " + modelData.note : "")
                               font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                    }
                    Text { textFormat: Text.PlainText; text: tp.busy === modelData.name ? "Setting…" : (zr.cur ? "In use · " : "") + modelData.offset_words
                           font.family: app.th.mono; font.pixelSize: app.fs(12); color: zr.cur ? app.th.accent : app.th.muted }
                }
                MouseArea { id: zma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: if (!tp.busy) tp.picked(modelData.name) }
            }
            Text { textFormat: Text.PlainText;
                visible: lv.count === 0
                x: 10; y: 10; width: lv.width - 20; wrapMode: Text.Wrap
                text: tp.zones.length ? "No time zone matches “" + tp.query + "”. Try the nearest big city, or an offset like +8." : "Reading the time zones…"
                font.family: app.th.font; font.pixelSize: app.fs(12.5); color: app.th.muted
            }
        }
    }
}
