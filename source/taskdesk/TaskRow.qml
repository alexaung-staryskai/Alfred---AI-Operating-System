import QtQuick
import QtQuick.Layouts

// One task on the desk. List view: a wide row. Board view (board: true): a narrow card.
Rectangle {
    id: r
    property var t: ({})
    property bool board: false
    readonly property bool live: ["thinking", "running", "needs_you"].indexOf(t.status) >= 0
    readonly property bool active: live || t.status === "queued"
    readonly property bool finished: ["done", "failed", "stopped"].indexOf(t.status) >= 0
    readonly property color tint: app.statusColor(t)
    readonly property var ld: t.load || ({})
    readonly property var now: ld.now || ({})
    readonly property var avg: ld.avg || ({})
    color: app.th.card
    radius: app.th.cardRadius
    border.width: 1
    border.color: t.status === "needs_you" ? app.th.amber : app.th.cardLine
    implicitHeight: (board ? bcol.implicitHeight : lrow.implicitHeight) + 24

    // Helm: coloured block on the left edge
    Rectangle { visible: app.th.helm; width: 6; height: parent.height; color: r.tint }

    component Badge: Rectangle {
        property var task: ({})
        radius: app.th.helm ? 2 : 10; implicitHeight: 22; implicitWidth: bt.implicitWidth + 16
        readonly property color c: app.statusColor(task)
        color: Qt.rgba(c.r, c.g, c.b, 0.16)
        border.width: app.th.hud ? 1 : 0; border.color: c
        Text { textFormat: Text.PlainText; id: bt; anchors.centerIn: parent; text: app.th.up(app.statusText(parent.task))
               font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.DemiBold; color: parent.c }
    }
    component CloudMark: Rectangle {
        visible: !!r.t.cloud
        implicitHeight: 20; implicitWidth: cm.implicitWidth + 12; radius: app.th.radius
        color: "transparent"; border.width: 1; border.color: app.th.line
        Text { id: cm; anchors.centerIn: parent; text: "☁ Cloud"; font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
    }
    component Busy: Rectangle {   // the task is working; how long it will take is not known
        Layout.fillWidth: true; Layout.preferredHeight: 4
        radius: 2; color: app.th.soft; clip: true
        visible: r.t.status === "thinking" || r.t.status === "running"
        Rectangle {
            width: parent.width * 0.3; height: parent.height; radius: 2; color: r.tint
            opacity: r.t.paused ? 0.35 : 1
            x: app.motion ? 0 : parent.width * 0.35
            SequentialAnimation on x {
                running: app.motion && !r.t.paused && parent.visible; loops: Animation.Infinite
                NumberAnimation { from: -r.width * 0.3; to: r.width; duration: 1600 }
            }
        }
    }
    component Meters: ColumnLayout {
        spacing: 3
        Meter { Layout.fillWidth: true; k: "CPU"; v: r.now.cpu; tint: app.th.helm ? app.th.c2 : app.th.accent }
        Meter { Layout.fillWidth: true; k: "RAM"; v: r.now.mem; tint: app.th.helm ? app.th.c1 : app.th.amber }
        Meter { Layout.fillWidth: true; k: "GPU"; v: r.now.gpu; tint: app.th.helm ? app.th.c4 : app.th.good }
    }
    component Actions: Flow {
        id: acts
        spacing: 6
        // the width of the buttons in one line, for the list layout
        readonly property real rowW: {
            var w = 0, n = 0
            for (var i = 0; i < children.length; i++) if (children[i].visible) { w += children[i].width; n++ }
            return w + Math.max(0, n - 1) * spacing
        }
        Btn { small: true; visible: r.active && !r.t.paused && r.t.status !== "needs_you"; text: "Pause"
              onClicked: app.api("POST", "/api/tasks/" + r.t.id + "/pause", {}, app.refresh) }
        Btn { small: true; visible: !!r.t.paused; kind: "primary"; text: "Resume"
              onClicked: app.api("POST", "/api/tasks/" + r.t.id + "/resume", {}, app.refresh) }
        Btn { small: true; visible: r.t.status === "needs_you"; kind: "amber"; text: "Review"; onClicked: app.openDetails(r.t.id) }
        Btn { small: true; visible: r.active; text: "Stop"; onClicked: app.api("POST", "/api/tasks/" + r.t.id + "/stop", {}, app.refresh) }
        Btn { small: true; kind: "ghost"; visible: r.t.status !== "needs_you"; text: "Details"; onClicked: app.openDetails(r.t.id) }
        Btn { small: true; kind: "ghost"; visible: r.finished && !r.board; text: "Dismiss"
              onClicked: app.api("POST", "/api/tasks/" + r.t.id + "/dismiss", {}, app.refresh) }
    }
    component Title: Text { textFormat: Text.PlainText;
        text: r.t.title || ""
        font.family: app.th.font; font.pixelSize: app.fs(r.board ? 14 : 15); font.weight: Font.DemiBold
        color: tma.containsMouse ? app.th.accent : app.th.text
        wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight
        MouseArea { id: tma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: app.openDetails(r.t.id) }
    }
    component When: Text { textFormat: Text.PlainText;
        text: app.timeLine(r.t)
        font.family: app.th.font; font.pixelSize: app.fs(12); color: r.t.status === "needs_you" ? app.th.amberText : app.th.muted
        elide: Text.ElideRight
    }
    component Average: Text { textFormat: Text.PlainText;   // after the task: what it used on average
        visible: r.finished && r.avg.cpu !== null && r.avg.cpu !== undefined
        text: "Average CPU " + Math.round(r.avg.cpu || 0) + "% · RAM " + Math.round(r.avg.mem || 0) + "%" +
              (r.avg.gpu !== null && r.avg.gpu !== undefined ? " · GPU " + Math.round(r.avg.gpu) + "%" : "")
        font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted; elide: Text.ElideRight
    }

    // ---- list row
    RowLayout {
        id: lrow
        visible: !r.board
        x: 14 + (app.th.helm ? 6 : 0); y: 12; width: r.width - 28 - (app.th.helm ? 6 : 0)
        spacing: 16
        ColumnLayout {
            Layout.fillWidth: true; spacing: 5
            RowLayout {
                Layout.fillWidth: true; spacing: 8
                Badge { task: r.t }
                Title { Layout.fillWidth: true; maximumLineCount: 1 }
                CloudMark {}
            }
            When { Layout.fillWidth: true }
            Busy {}
        }
        Item {
            Layout.preferredWidth: 200; Layout.preferredHeight: Math.max(mt.implicitHeight, av.implicitHeight)
            Meters { id: mt; width: parent.width; visible: r.live || !!r.t.paused }
            Average { id: av; width: parent.width; anchors.verticalCenter: parent.verticalCenter }
        }
        Item {
            Layout.preferredWidth: 250; Layout.preferredHeight: 28
            Actions { width: Math.min(parent.width, rowW + 1); anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter }
        }
    }

    // ---- board card
    ColumnLayout {
        id: bcol
        visible: r.board
        x: 12 + (app.th.helm ? 6 : 0); y: 12; width: r.width - 24 - (app.th.helm ? 6 : 0)
        spacing: 6
        RowLayout { Layout.fillWidth: true; spacing: 6; Badge { task: r.t } Item { Layout.fillWidth: true } CloudMark {} }
        Title { Layout.fillWidth: true }
        When { Layout.fillWidth: true }
        Busy {}
        Meters { Layout.fillWidth: true; visible: r.live || !!r.t.paused }
        Average { Layout.fillWidth: true }
        Actions { Layout.fillWidth: true }
    }
}
