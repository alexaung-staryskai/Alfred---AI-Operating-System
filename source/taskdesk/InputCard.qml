import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// A small form the AI asked for. The AI sends short lines ("ask", "pick a|b", "date",
// "ok Send"); Svareon turns each line into a native control as it arrives.
// There are no scripts and no password boxes: a card that asks for a secret never
// reaches the screen.
ColumnLayout {
    id: ic
    property var req: ({})
    property string taskId: ""
    readonly property string rid: req.id || ""
    // A string, so the controls are only rebuilt when the card itself changes,
    // not on every refresh of the task list.
    readonly property string wjson: JSON.stringify(req.widgets || [])
    property var ans: ({})
    property int ver: 0
    spacing: 10
    onRidChanged: { ans = {}; ver++ }

    function setAns(i, v) { var a = ans; a[String(i)] = v; ans = a; ver++ }
    function getAns(i) { return ans[String(i)] }
    function toggle(i, o) {
        var cur = (getAns(i) || []).slice()
        var k = cur.indexOf(o)
        if (k >= 0) cur.splice(k, 1); else cur.push(o)
        setAns(i, cur)
    }
    function okLabel() {
        var ws = JSON.parse(wjson)
        for (var i = 0; i < ws.length; i++) if (ws[i].type === "ok") return ws[i].label || "Send"
        return "Send"
    }
    function isoDay(d) { return Qt.formatDate(d, "yyyy-MM-dd") }

    Repeater {
        model: JSON.parse(ic.wjson)
        delegate: Loader {
            Layout.fillWidth: true
            property var w: modelData
            property int wi: index
            sourceComponent: ({ ask: askC, pick: pickC, date: dateC, time: timeC, text: textC })[modelData.type] || null
        }
    }
    Component {
        id: askC
        Text { textFormat: Text.PlainText;
            text: w.text || ""
            wrapMode: Text.WordWrap
            font.family: app.th.font; font.pixelSize: app.fs(17); font.weight: Font.DemiBold; color: app.th.text
        }
    }
    Component {
        id: pickC
        ColumnLayout {
            spacing: 6
            Text { textFormat: Text.PlainText;
                visible: !!w.label
                text: w.label || ""
                font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
            }
            Flow {
                Layout.fillWidth: true
                spacing: 6
                Repeater {
                    model: w.options || []
                    delegate: Rectangle {
                        readonly property bool on: { ic.ver; var v = ic.getAns(wi); return w.multi ? (v || []).indexOf(modelData) >= 0 : v === modelData }
                        height: 32; width: ot.implicitWidth + 26
                        radius: app.th.helm ? 2 : app.th.hud ? 2 : 16
                        color: on ? app.th.amber : (pma.containsMouse ? app.th.hover : app.th.card)
                        border.width: 1; border.color: on ? app.th.amber : app.th.line
                        Text { textFormat: Text.PlainText;
                            id: ot; anchors.centerIn: parent
                            text: (w.multi ? (parent.on ? "✓ " : "") : "") + modelData
                            font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold
                            color: parent.on ? app.th.inkAmber : app.th.text
                        }
                        MouseArea {
                            id: pma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: w.multi ? ic.toggle(wi, modelData) : ic.setAns(wi, modelData)
                        }
                    }
                }
            }
        }
    }
    Component {
        id: dateC
        ColumnLayout {
            spacing: 6
            Text { textFormat: Text.PlainText; text: w.label || "Date"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            RowLayout {
                spacing: 6
                Field { id: df; Layout.preferredWidth: 150; placeholder: "YYYY-MM-DD"; onEdited: function(v) { ic.setAns(wi, v) } }
                Repeater {
                    model: [["Today", 0], ["Tomorrow", 1], ["In a week", 7]]
                    Btn { small: true; text: modelData[0]
                          onClicked: { var d = new Date(); d.setDate(d.getDate() + modelData[1]); df.value = ic.isoDay(d); ic.setAns(wi, df.value) } }
                }
            }
        }
    }
    Component {
        id: timeC
        ColumnLayout {
            spacing: 6
            Text { textFormat: Text.PlainText; text: w.label || "Time"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            RowLayout {
                spacing: 6
                Field { id: tf; Layout.preferredWidth: 110; placeholder: "HH:MM"; onEdited: function(v) { ic.setAns(wi, v) } }
                Repeater {
                    model: ["09:00", "12:00", "15:00", "18:00"]
                    Btn { small: true; text: modelData; onClicked: { tf.value = modelData; ic.setAns(wi, modelData) } }
                }
            }
        }
    }
    Component {
        id: textC
        ColumnLayout {
            spacing: 6
            Text { textFormat: Text.PlainText; text: w.label || "Your answer"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            Field { Layout.fillWidth: true; placeholder: "Type here"; onEdited: function(v) { ic.setAns(wi, v) } }
        }
    }
    Text {
        visible: !!ic.req.building
        text: "Writing the question…"
        font.family: app.th.font; font.pixelSize: app.fs(12); font.italic: true; color: app.th.amberText
        SequentialAnimation on opacity { running: !!ic.req.building && app.motion; loops: Animation.Infinite
            NumberAnimation { to: 0.35; duration: 500 } NumberAnimation { to: 1; duration: 500 } }
    }
    Flow {
        Layout.fillWidth: true
        spacing: 8
        Btn {
            text: ic.okLabel(); kind: "amber"
            enabled2: !ic.req.building
            onClicked: app.decide(ic.taskId, ic.rid, "answer", ic.ans)
        }
        Btn { text: "Skip"; kind: "ghost"; onClicked: app.decide(ic.taskId, ic.rid, "deny") }
    }
    Text {
        Layout.fillWidth: true; wrapMode: Text.WordWrap
        text: "Never type passwords or codes here. The AI can't ask for them."
        font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted
    }
}
