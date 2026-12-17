import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import "askwords.js" as AskWords

// The amber card: a task wants to use something and waits for your OK,
// or the AI asks you something with a small form (an input card).
Rectangle {
    id: card
    property var req: ({})
    property string taskId: ""
    property string taskTitle: ""
    property bool showTask: false
    readonly property bool isForm: req.kind === "card"
    // v0.5: a request with a card object (mail, invite, system) is drawn as the rich card
    readonly property bool rich: !!req.card && ["mail", "invite", "system", "routine", "link"].indexOf(req.card.type) >= 0
    // v0.7: a policy that says "Ask me" gets its own card: the Policy check step and two buttons only you can press
    readonly property bool policyAsk: req.kind === "policy.ask"
    readonly property var opts: req.options || ["task", "once", "deny"]
    color: rich ? app.th.card : app.th.amberSoft
    radius: app.th.cardRadius
    border.width: app.th.hud ? 2 : 1
    border.color: app.th.amber
    implicitHeight: rich ? richCard.implicitHeight + 2 : policyAsk ? polCard.implicitHeight + 28 : col.implicitHeight + 28
    PolicyCheck {
        id: polCard
        visible: card.policyAsk
        x: 14 + (app.th.helm ? 8 : 0); y: 14; width: card.width - 28 - (app.th.helm ? 8 : 0)
        p: card.policyAsk ? (app.taskById(card.taskId).policy || ({ stage: 0, mark: "wait", notes: [] })) : ({})
        req: card.policyAsk ? card.req : ({})
        taskId: card.taskId
    }
    ApprovalCard {
        id: richCard
        visible: card.rich
        x: 1; y: 1; width: card.width - 2
        framed: false
        req: card.rich ? card.req : ({})
        taskId: card.taskId; taskTitle: card.taskTitle
    }

    function heading() { return AskWords.heading(req) }
    // A change card: anything that doesn't only look at things.
    readonly property bool isChange: !isForm && !AskWords.isReadOnly(req.kind)
    readonly property bool money: !isForm && AskWords.money(req)
    readonly property string askedBy: taskTitle !== "" ? taskTitle : (app.taskById(taskId).title || "")
    readonly property bool isDiff: AskWords.isDiff(req)
    // A connected tool's arguments read as "label: value" lines; anything else as it came.
    readonly property var argLines: AskWords.mcpArgs(req)
    readonly property var lines: {
        if (argLines) return argLines
        var p = String(req.preview || "")
        return p.length ? p.replace(/\n+$/, "").split("\n") : []
    }
    // A repeating task keeps "for this task" OKs between its runs, so the button says so.
    readonly property var task: app.taskById(taskId)
    readonly property bool repeating: !!(task.schedule || task.trigger)
    readonly property string taskWords: repeating ? "Allow for every run (until you take it back)" : "Allow for this task"
    // A change: "Just once" is the main button, and the longer OK comes second.
    readonly property bool onceFirst: isChange && opts.indexOf("once") >= 0 && mainLabel() === ""
    readonly property int maxLines: 400     // drawn at most; the rest is counted
    // The main button's words for kinds that are answered once
    function mainLabel() {
        var k = req.kind || ""
        return ({ "calendar.add": "Add to calendar", "calendar.move": "Move it", "disk.install": "Erase and install",
                  "disk.format": "Erase and set up", "gpu.install": "Install", "app.install": "Install",
                  "cloud.send": "Send for this task", "skill.save": "Save skill",
                  "web.act": "Do it", "app.get": "Get it", "mail.open": "Open Thunderbird",
                  "mail.attach": "Attach and open draft", "mail.move": "Move Thunderbird", "memory.save": "Save note" })[k] || ""
    }
    readonly property bool risky: req.kind === "disk.format" || req.kind === "disk.install"

    SequentialAnimation on border.color {
        running: app.th.hud && app.motion
        loops: Animation.Infinite
        ColorAnimation { to: Qt.lighter(app.th.amber, 1.4); duration: 700 }
        ColorAnimation { to: app.th.amber; duration: 700 }
    }
    // Helm: 8 px warning block on the left
    Rectangle { visible: app.th.helm && !card.rich; width: 8; height: parent.height; color: app.th.amber }

    ColumnLayout {
        id: col
        visible: !card.rich && !card.policyAsk
        x: 14 + (app.th.helm ? 8 : 0); y: 14
        width: card.width - 28 - (app.th.helm ? 8 : 0)
        spacing: 8
        RowLayout {
            spacing: 8
            Rectangle { width: 10; height: 10; radius: app.th.helm ? 0 : 5; color: app.th.amber }
            Text { textFormat: Text.PlainText;
                text: (card.isForm ? (card.req.building ? "THE AI IS WRITING A QUESTION" : "THE AI ASKS YOU") : "NEEDS YOUR OK") +
                      (card.showTask ? "  ·  " + card.taskTitle : "")
                font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.Bold
                font.letterSpacing: 1; color: app.th.amberText
                elide: Text.ElideRight; Layout.fillWidth: true
            }
        }
        UnderstoodLine { Layout.fillWidth: true; t: card.task; compact: true }     // v0.8: what the ask was understood as

        // ---------------------------------------------------------------- input card
        InputCard {
            Layout.fillWidth: true
            visible: card.isForm
            req: card.isForm ? card.req : ({})
            taskId: card.taskId
        }

        // ---------------------------------------------------------------- permission card
        // Money: say so first, before anything else on the card.
        Rectangle {
            visible: card.money
            Layout.fillWidth: true
            implicitHeight: moneyText.implicitHeight + 12
            radius: app.th.helm ? 0 : app.th.radius
            color: app.th.amber
            Text {
                id: moneyText
                x: 10; y: 6; width: parent.width - 20
                text: "This involves money. Check the amount and who gets it."
                wrapMode: Text.WordWrap
                font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold
                color: app.th.inkAmber
            }
        }
        Text { textFormat: Text.PlainText;
            visible: !card.isForm
            Layout.fillWidth: true
            text: card.heading()
            wrapMode: Text.WordWrap
            font.family: app.th.font; font.pixelSize: app.fs(17); font.weight: Font.DemiBold
            color: app.th.text
        }
        Text { textFormat: Text.PlainText;
            visible: card.isChange && card.askedBy !== ""
            Layout.fillWidth: true
            text: "Asked by " + card.askedBy
            elide: Text.ElideRight
            font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold
            color: app.th.amberText
        }
        Rectangle {
            visible: !card.isForm
            Layout.fillWidth: true
            implicitHeight: scopeText.implicitHeight + 14
            radius: app.th.radius
            color: app.th.codeBg
            Text { textFormat: Text.PlainText;
                id: scopeText
                x: 8; y: 7; width: parent.width - 16
                text: String(card.req.scope || "").split(app.home + "/").join("~/")
                wrapMode: Text.WrapAnywhere
                font.family: app.th.mono; font.pixelSize: app.fs(13)
                color: app.th.text
            }
        }
        Text { textFormat: Text.PlainText;
            visible: !card.isForm
            Layout.fillWidth: true
            text: (card.req.reason || "") + (card.req.by_user ? "  You asked for this." : "") + (card.req.model ? "  Model: " + card.req.model + (card.req.cloud ? ", in the cloud." : ", on this computer.") : "")
            wrapMode: Text.WordWrap
            font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted
        }
        // What it would do: the change, the command or the file. Scrolls up to about 360 px.
        Rectangle {
            visible: !card.isForm && card.lines.length > 0
            Layout.fillWidth: true
            readonly property bool overflow: prevList.contentHeight + 12 > 360 || card.lines.length > card.maxLines
            implicitHeight: Math.min(prevList.contentHeight + 12, 360) + (overflow ? prevMore.implicitHeight + 6 : 0)
            clip: true; radius: app.th.radius; color: app.th.codeBg
            ListView {
                id: prevList
                x: 8; y: 6; width: parent.width - 16
                height: parent.height - 12 - (parent.overflow ? prevMore.implicitHeight + 6 : 0)
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                model: card.lines.slice(0, card.maxLines)
                cacheBuffer: 4000
                ScrollBar.vertical: ScrollBar { policy: prevList.contentHeight > prevList.height + 1 ? ScrollBar.AlwaysOn : ScrollBar.AsNeeded }
                delegate: Text { textFormat: Text.PlainText;
                    width: prevList.width - 10
                    text: modelData.length ? modelData : " "
                    wrapMode: Text.WrapAnywhere
                    font.family: app.th.mono; font.pixelSize: app.fs(12)
                    color: !card.isDiff ? app.th.text
                         : (modelData.indexOf("+++") === 0 || modelData.indexOf("---") === 0) ? app.th.muted
                         : modelData.charAt(0) === "+" ? app.th.good
                         : modelData.charAt(0) === "-" ? app.th.danger : app.th.text
                }
                // Lines not in view yet (below the fold), plus any not drawn at all
                readonly property int below: {
                    var drawn = count, last = indexAt(4, contentY + height - 2)
                    if (contentHeight <= height + 1) return 0
                    return last < 0 ? 0 : Math.max(0, drawn - 1 - last)
                }
            }
            Text { textFormat: Text.PlainText;
                id: prevMore
                readonly property int n: prevList.below + Math.max(0, card.lines.length - card.maxLines)
                visible: parent.overflow
                x: 8; anchors.bottom: parent.bottom; anchors.bottomMargin: 6
                text: n > 0 ? n + (n === 1 ? " more line" : " more lines") + (prevList.below > 0 ? " (scroll to see)" : "")
                            : "End, " + card.lines.length + " lines"
                font.family: app.th.font; font.pixelSize: app.fs(12); font.italic: true
                color: app.th.muted
            }
        }
        Flow {
            visible: !card.isForm
            Layout.fillWidth: true
            spacing: 8
            Btn {   // a change: just this once comes first, as the main button
                visible: card.onceFirst
                text: "Allow once"
                kind: card.risky ? "danger" : "amber"
                onClicked: app.decide(card.taskId, card.req.id, "once")
            }
            Btn {   // kinds answered once (calendar changes, installs, erasing a disk)
                visible: card.mainLabel() !== "" && card.opts.indexOf("task") < 0
                text: card.mainLabel()
                kind: card.risky ? "danger" : "amber"
                onClicked: app.decide(card.taskId, card.req.id, "once")
            }
            Btn {
                visible: card.opts.indexOf("task") >= 0
                text: card.mainLabel() !== "" ? card.mainLabel() : card.taskWords
                kind: card.onceFirst ? "normal" : (card.risky ? "danger" : "amber")
                onClicked: app.decide(card.taskId, card.req.id, "task")
            }
            Btn {
                visible: !card.onceFirst && card.opts.indexOf("once") >= 0 && card.mainLabel() === ""
                text: card.opts.indexOf("task") >= 0 ? "Just once" : "Allow once"
                kind: card.opts.indexOf("task") >= 0 ? "normal" : (card.risky ? "danger" : "amber")
                onClicked: app.decide(card.taskId, card.req.id, "once")
            }
            Btn {
                visible: card.opts.indexOf("always") >= 0
                text: card.req.kind === "web.read" ? "Always for this site" : card.req.kind === "web.search" ? "Always search" : card.req.kind === "weather.read" ? "Always for weather" : card.req.kind === "file.read" || card.req.kind === "file.list" ? "Always for this folder" : "Always"
                onClicked: app.decide(card.taskId, card.req.id, "always")
            }
            Btn {
                text: card.risky ? "Cancel" : "Don't allow"; kind: "ghost"
                onClicked: app.decide(card.taskId, card.req.id, "deny")
            }
        }
    }
}
