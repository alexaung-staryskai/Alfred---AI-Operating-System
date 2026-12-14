import QtQuick
import "askwords.js" as AskWords

// The quick answer to what a task waits for, in lists (desk rows, the deck).
// Only a request that just looks at something (reading a file, the calendar, the weather, a read-only check)
// gets a one-click "Allow", with the same words and the same answer as the card's main button
// ("Allow for this task"), so the list and the card never disagree. A repeating task opens the card instead. Anything that changes, moves, sends or spends
// opens the task's details first ("Review"), so you see the full card before you say yes.
// "Don't allow" is always there.
Flow {
    id: na
    property var req: ({})
    property string taskId: ""
    property bool small: true
    readonly property var opts: req.options || ["task", "once", "deny"]
    readonly property bool isForm: req.kind === "card"
    readonly property var task: app.taskById(taskId)
    readonly property bool forTask: opts.indexOf("task") >= 0
    readonly property bool quick: !isForm && AskWords.isReadOnly(req.kind) && (forTask || opts.indexOf("once") >= 0)
                                  && !(task && app.repeats(task))
    spacing: 6
    Btn { visible: na.quick; small: na.small; kind: "amber"; text: na.forTask ? "Allow for this task" : "Allow once"
          onClicked: app.decide(na.taskId, na.req.id, na.forTask ? "task" : "once") }
    Btn { visible: !na.quick; small: na.small; kind: "amber"; text: na.isForm ? "Answer" : "Review"
          onClicked: app.openDetails(na.taskId) }
    Btn { visible: !na.isForm; small: na.small; text: na.req.kind === "policy.ask" ? "Don't run" : "Don't allow"
          onClicked: app.decide(na.taskId, na.req.id, "deny") }
}
