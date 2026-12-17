import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import "esc.js" as Esc

// A rich OK card for a request that carries a `card` object: an email to send, an invite to answer,
// a system setting to change, or a routine to save, change or delete. Nothing happens until a button is pressed.
//   card.type: mail | invite | system | routine | link   (fields: see V05-CONTRACT.md; routine: action create|edit|delete|resume,
//   title, rows [{label, to, from?}], what, note, warning; v0.8 link: from, to, reruns, choices [{id, label}])
Rectangle {
    id: ac
    property var req: ({})
    property string taskId: ""
    property string taskTitle: ""
    property bool framed: true          // draw its own frame (false inside an amber AccessCard)
    readonly property var c: req.card || ({})
    readonly property string type: c.type || ""
    readonly property string asker: taskTitle !== "" ? taskTitle : (app.taskById(taskId).title || "A task")
    property bool editing: false
    property bool allowMinor: false
    property bool linkReruns: !!c.reruns       // v0.8 link card: Use its latest result (false) or Run again when it changes
    implicitWidth: type === "mail" || type === "routine" || type === "link" || clashing ? 384 : 344
    implicitHeight: col.implicitHeight
    width: implicitWidth
    radius: app.th.cardRadius
    color: framed ? app.th.card : "transparent"
    border.width: framed ? 1 : 0; border.color: app.th.line
    clip: true

    function list(v) { return !v ? [] : Array.isArray(v) ? v : [v] }
    function size(n) { return typeof n === "number" ? app.human(n) : String(n || "") }
    function esc(s) { return Esc.esc(s) }     // v0.8.2: the shared escape (esc.js)
    readonly property string heading: {
        if (type === "mail") return c.held ? "Send the held mail?" : /^re:/i.test(c.subject || "") ? "Send this reply?" : "Send this email?"
        if (type === "invite") {
            var t = "“" + (c.title || "the invite") + "”"
            return c.answer === "decline" ? "Decline " + t + "?" : c.answer === "tentative" ? "Answer " + t + " with maybe?" : "Accept " + t + "?"
        }
        if (type === "link") return "Link " + (c.from || "this task") + " to " + String(c.to || "that task").replace(/\?+$/, "") + "?"
        if (type === "routine")
            return ({ edit: "Change this routine?", "delete": "Delete this routine?", resume: "Turn this routine back on?" })[c.action] || "Save this routine?"
        return ({ display: "Change the display?", volume: "Change the volume?", brightness: "Change the brightness?",
                  wifi: "Change the Wi-Fi?", app: "Change an app's settings?", clipboard: "Read the clipboard?",
                  screenshot: "Take a screenshot?", app_remove: "Remove this app?" })[c.what] || "Change a setting?"
    }
    readonly property string lead: type === "mail" ? asker + " wants to send an email"
                                  : type === "invite" ? asker + " wants to answer an invite"
                                  : c.what === "app_remove" ? "You pressed Remove on the Apps page"
                                  : type === "link" ? "You asked to link two tasks"
                                  : type === "routine" ? asker + (({ edit: " wants to change a routine", "delete": " wants to delete a routine",
                                                                     resume: " wants to turn a routine back on" })[c.action] || " wants to set up a routine")
                                  : asker + " wants to change a setting"
    function answer(decision, extra) { app.decide(taskId, req.id, decision, extra) }
    property bool changing: false
    function sendChange() { var w = chgField.text.trim(); if (w) { changing = false; answer("deny", { change: w }) } }
    // invite: the proposed answer is the main button, the others come before it.
    // With a clash nothing is proposed: all three answers are plain buttons and you pick.
    readonly property bool clashing: !!c.clash
    readonly property string proposed: clashing ? "" : ["accept", "decline", "tentative"].indexOf(c.answer) >= 0 ? c.answer : "accept"
    function answerWord(a) { return ({ accept: "Accept", decline: "Decline", tentative: "Maybe" })[a] }

    component Kv: RowLayout {           // a muted label and its value on one line
        property string k: ""
        property string v: ""
        property bool rich: false
        Layout.fillWidth: true; spacing: 6
        Text { textFormat: Text.PlainText; text: parent.k; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted; Layout.alignment: Qt.AlignTop }
        Text { Layout.fillWidth: true; text: parent.v; wrapMode: Text.WrapAtWordBoundaryOrAnywhere; maximumLineCount: 3; elide: Text.ElideRight
               textFormat: parent.rich ? Text.StyledText : Text.PlainText
               font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
    }
    component Chip: Rectangle {
        property string text: ""
        property bool warn: false
        implicitWidth: ct.implicitWidth + 12; implicitHeight: ct.implicitHeight + 2; radius: app.th.helm ? 2 : 9
        color: warn ? app.th.amberSoft : app.th.soft; border.width: warn ? 1 : 0; border.color: app.th.amber
        Text { textFormat: Text.PlainText; id: ct; anchors.centerIn: parent; text: parent.text; font.family: app.th.font; font.pixelSize: app.fs(11); color: parent.warn ? app.th.amberText : app.th.text }
    }

    ColumnLayout {
        id: col
        width: parent.width; spacing: 0
        // header
        ColumnLayout {
            Layout.fillWidth: true; Layout.margins: 14; Layout.leftMargin: 16; Layout.rightMargin: 16; spacing: 1
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: app.th.up(ac.lead)
                   font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.DemiBold; font.letterSpacing: app.th.caps ? 1 : 0; color: app.th.muted }
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight; text: ac.heading
                   font.family: app.th.font; font.pixelSize: app.fs(17); font.weight: Font.Bold; color: app.th.text }
        }
        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: app.th.line }

        // ---------------------------------------------------------------- mail
        ColumnLayout {
            visible: ac.type === "mail"
            Layout.fillWidth: true; Layout.margins: 12; Layout.leftMargin: 16; Layout.rightMargin: 16; spacing: 6
            Flow {              // addresses are always shown in full
                Layout.fillWidth: true; spacing: 6
                Text { text: "To"; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                Text { textFormat: Text.PlainText; width: Math.min(implicitWidth, parent.width - 30); wrapMode: Text.WrapAnywhere; text: ac.list(ac.c.to).join(", ")
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                Chip { text: ac.c.to_known === false ? "not in your contacts" : "in your contacts"; warn: ac.c.to_known === false; visible: ac.c.to_known !== undefined }
            }
            Kv { visible: ac.list(ac.c.cc).length > 0; k: "Cc"; v: ac.list(ac.c.cc).join(", ") }
            Kv { k: "From"; v: (ac.c.from || "") + (ac.c.account ? " · " + ac.c.account : "") }
            Kv { visible: !ac.editing; k: "Subject"; v: ac.c.subject || "(no subject)" }
            Field { id: subj; visible: ac.editing; Layout.fillWidth: true; text: ac.c.subject || "" }
            Rectangle {
                Layout.fillWidth: true; implicitHeight: ac.editing ? 150 : Math.min(mbody.implicitHeight + 20, 180)
                radius: app.th.radius; color: app.th.soft; clip: true
                border.width: ac.editing ? 1 : 0; border.color: app.th.accent
                Flickable {
                    visible: !ac.editing; anchors.fill: parent; anchors.margins: 10; contentHeight: mbody.implicitHeight; clip: true
                    Text { textFormat: Text.PlainText; id: mbody; width: parent.width; wrapMode: Text.Wrap; text: ac.c.body || ""; lineHeight: 1.15
                           font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                }
                ScrollView {
                    visible: ac.editing; anchors.fill: parent; anchors.margins: 4
                    TextArea { id: ebody; text: ac.c.body || ""; wrapMode: TextEdit.Wrap; background: null
                               font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                }
            }
            Kv { visible: ac.list(ac.c.attachments).length > 0; k: "Attached"
                 v: ac.list(ac.c.attachments).map(function(f) { return (f.name || f) + (f.size ? " (" + ac.size(f.size) + ")" : "") }).join(", ") }
            Text { textFormat: Text.PlainText; visible: ac.type === "mail" && !!ac.c.once_note; Layout.fillWidth: true; wrapMode: Text.Wrap; text: ac.c.once_note || ""
                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            // Warnings in full: a new address, new bank details, a mail that says "attached" with nothing attached,
            // and a mail held back by Stop.
            Repeater {
                model: [ac.c.held ? (ac.c.note || "Stop held this mail back before it went. Nothing was sent.") : "",
                        ac.c.payee_warning || "", ac.c.warning || "", ac.c.hint || ""].filter(function(x) { return x !== "" })
                delegate: Rectangle {
                    Layout.fillWidth: true; implicitHeight: wtxt.implicitHeight + 14; radius: app.th.radius
                    color: app.th.amberSoft; border.width: 1; border.color: app.th.amber
                    Text { textFormat: Text.PlainText; id: wtxt; x: 10; y: 7; width: parent.width - 20; wrapMode: Text.Wrap; text: modelData
                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.amberText }
                }
            }
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap
                   text: "Nothing is sent until you press Send. You can undo for " + (ac.c.undo_s || 10) + " seconds after."
                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
        }

        // ---------------------------------------------------------------- invite
        ColumnLayout {
            visible: ac.type === "invite"
            Layout.fillWidth: true; Layout.margins: 12; Layout.leftMargin: 16; Layout.rightMargin: 16; spacing: 6
            Kv { visible: !!ac.c.when; k: "When"; v: ac.c.when || "" }
            Kv { visible: !!ac.c.organizer; k: "From"; v: ac.c.organizer || "" }
            Kv { visible: !!ac.c.calendar; k: "Calendar"; v: ac.c.calendar || "" }
            Rectangle {
                visible: !!ac.c.clash
                Layout.fillWidth: true; implicitHeight: clash.implicitHeight + 16; radius: app.th.radius
                color: app.th.amberSoft; border.width: 1; border.color: app.th.amber
                Text { textFormat: Text.PlainText; id: clash; x: 10; y: 8; width: parent.width - 20; wrapMode: Text.Wrap; text: ac.c.clash || ""
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.amberText }
            }
            Text { textFormat: Text.PlainText; visible: !!ac.c.note; Layout.fillWidth: true; wrapMode: Text.Wrap; text: ac.c.note || ""
                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            Text { visible: ac.clashing; Layout.fillWidth: true; wrapMode: Text.Wrap
                   text: "Because of the overlap, nothing is picked for you. Choose an answer, or ask for a new time."
                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
        }

        // ---------------------------------------------------------------- system change
        ColumnLayout {
            visible: ac.type === "system"
            Layout.fillWidth: true; Layout.margins: 12; Layout.leftMargin: 16; Layout.rightMargin: 16; spacing: 6
            ColumnLayout {
                Layout.fillWidth: true; spacing: 4
                Repeater {
                    model: ac.list(ac.c.rows).concat(ac.c.why ? [{ label: "Why", why: ac.c.why }] : [])
                    delegate: Item {
                        Layout.fillWidth: true; implicitHeight: srow.implicitHeight
                        RowLayout {
                            id: srow; width: parent.width; spacing: 8
                            Text { textFormat: Text.PlainText; Layout.preferredWidth: 90; Layout.alignment: Qt.AlignTop; elide: Text.ElideRight; text: modelData.label || ""
                                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                            Text { Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.StyledText
                                   text: modelData.why !== undefined ? ac.esc(modelData.why)
                                       : (modelData.from !== undefined && modelData.from !== "" ? ac.esc(modelData.from) + " → " : "") + "<b>" + ac.esc(modelData.to) + "</b>"
                                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                        }
                    }
                }
            }
            Rectangle {
                visible: !!ac.c.note
                Layout.fillWidth: true; implicitHeight: snote.implicitHeight + 16; radius: app.th.radius; color: app.th.soft
                Text { textFormat: Text.PlainText; id: snote; x: 10; y: 8; width: parent.width - 20; wrapMode: Text.Wrap; text: ac.c.note || ""
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
            }
            RowLayout {
                visible: !!ac.c.allow_minor_box
                Layout.fillWidth: true; spacing: 8
                Rectangle {
                    Layout.preferredWidth: 16; Layout.preferredHeight: 16; radius: 3
                    color: ac.allowMinor ? app.th.primary : app.th.card; border.width: 1.5; border.color: ac.allowMinor ? app.th.primary : app.th.muted
                    Text { anchors.centerIn: parent; visible: ac.allowMinor; text: "✓"; font.pixelSize: app.fs(11); font.weight: Font.Bold; color: app.th.inkAccent }
                    MouseArea { anchors.fill: parent; anchors.margins: -4; cursorShape: Qt.PointingHandCursor; onClicked: ac.allowMinor = !ac.allowMinor }
                }
                Text { Layout.fillWidth: true; wrapMode: Text.Wrap; text: "Let tasks change volume and brightness without asking"
                       font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text
                       MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: ac.allowMinor = !ac.allowMinor } }
            }
            // v0.7: settings never change from an OK card; a hint says where to change them yourself
            Text { textFormat: Text.PlainText; visible: !!ac.c.settings_hint; Layout.fillWidth: true; wrapMode: Text.Wrap; text: ac.c.settings_hint || ""
                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
        }

        // ---------------------------------------------------------------- routine
        ColumnLayout {
            visible: ac.type === "routine"
            Layout.fillWidth: true; Layout.margins: 12; Layout.leftMargin: 16; Layout.rightMargin: 16; spacing: 8
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight; text: ac.c.title || ""
                   font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.DemiBold; color: app.th.text }
            Text { visible: !!ac.c.asked; Layout.fillWidth: true; wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight
                   textFormat: Text.StyledText
                   text: "<font color=\"" + app.th.muted + "\">You asked:</font> “" + ac.esc(ac.c.asked || "") + "”"
                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 4
                Repeater {
                    model: ac.list(ac.c.rows).concat(ac.c.wont ? [{ label: "It won't", to: ac.c.wont, plain: true }] : [])
                                             .concat(ac.c.runs_as ? [{ label: "Runs as", to: ac.c.runs_as, plain: true }] : [])
                    delegate: Item {
                        Layout.fillWidth: true; implicitHeight: rrow.implicitHeight
                        RowLayout {
                            id: rrow; width: parent.width; spacing: 8
                            Text { textFormat: Text.PlainText; Layout.preferredWidth: 80; Layout.alignment: Qt.AlignTop; elide: Text.ElideRight; text: modelData.label || ""
                                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                            Text { Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.StyledText
                                   text: (modelData.from !== undefined && modelData.from !== ""
                                          ? "<font color=\"" + app.th.muted + "\"><s>" + ac.esc(modelData.from) + "</s></font><br>" : "") +
                                         (modelData.plain ? ac.esc(modelData.to) : "<b>" + ac.esc(modelData.to) + "</b>")
                                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                        }
                    }
                }
            }
            // What each run does, in full: the words every run starts with.
            ColumnLayout {
                visible: !!ac.c.what && !ac.list(ac.c.rows).some(function(r) { return r.label === "Each run" })
                Layout.fillWidth: true; spacing: 4
                Text { textFormat: Text.PlainText; text: ac.c.action === "delete" ? "Each time it ran, it would" : "Each time it runs, it will"
                       font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                Rectangle {
                    Layout.fillWidth: true; implicitHeight: Math.min(rwhat.implicitHeight + 16, 150); radius: app.th.radius
                    color: app.th.soft; clip: true
                    Text { textFormat: Text.PlainText; id: rwhat; x: 10; y: 8; width: parent.width - 20; wrapMode: Text.Wrap; text: ac.c.what || ""; lineHeight: 1.15
                           font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                }
            }
            Rectangle {
                visible: !!ac.c.warning
                Layout.fillWidth: true; implicitHeight: rwarn.implicitHeight + 14; radius: app.th.radius
                color: app.th.amberSoft; border.width: 1; border.color: app.th.amber
                Text { textFormat: Text.PlainText; id: rwarn; x: 10; y: 7; width: parent.width - 20; wrapMode: Text.Wrap; text: ac.c.warning || ""
                       font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.amberText }
            }
            Text { textFormat: Text.PlainText; visible: !!ac.c.note; Layout.fillWidth: true; wrapMode: Text.Wrap; text: ac.c.note || ""
                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            // v0.6: Change asks the AI to suggest it again with your words; nothing is saved meanwhile.
            ColumnLayout {
                visible: ac.changing
                Layout.fillWidth: true; spacing: 4
                Text { text: "What to change"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                RowLayout { Layout.fillWidth: true; spacing: 8
                    Field { id: chgField; Layout.fillWidth: true; placeholder: "e.g. make it 7:30, or skip public holidays"
                            onAccepted: ac.sendChange() }
                    Btn { kind: "primary"; text: "Update"; enabled2: chgField.text.trim() !== ""; onClicked: ac.sendChange() } }
            }
            Text { visible: ac.c.action === "create" || !ac.c.action; Layout.fillWidth: true; wrapMode: Text.Wrap
                   text: "Nothing is saved until you press Save routine."
                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
        }

        // ---------------------------------------------------------------- link (v0.8)
        ColumnLayout {
            visible: ac.type === "link"
            Layout.fillWidth: true; Layout.margins: 12; Layout.leftMargin: 16; Layout.rightMargin: 16; spacing: 8
            Text { Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.StyledText
                   text: "<b>" + ac.esc(ac.c.to) + "</b> will use the result of <b>" + ac.esc(ac.c.from) + "</b>."
                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
            Repeater {
                model: ac.type === "link" ? (ac.c.choices || []) : []
                delegate: Rectangle {
                    readonly property bool on: (modelData.id === "reruns") === ac.linkReruns
                    Layout.fillWidth: true; implicitHeight: 36; radius: app.th.radius
                    color: on ? app.th.soft : (lkma.containsMouse ? app.th.hover : "transparent")
                    border.width: 1; border.color: on ? app.th.accent : app.th.line
                    Rectangle { x: 10; anchors.verticalCenter: parent.verticalCenter; width: 14; height: 14; radius: 7
                                color: "transparent"; border.width: 2; border.color: parent.on ? app.th.accent : app.th.muted
                                Rectangle { anchors.centerIn: parent; width: 6; height: 6; radius: 3; visible: parent.parent.on; color: app.th.accent } }
                    Text { textFormat: Text.PlainText; x: 32; anchors.verticalCenter: parent.verticalCenter; text: modelData.label
                           font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                    MouseArea { id: lkma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: ac.linkReruns = modelData.id === "reruns" }
                }
            }
            Text { Layout.fillWidth: true; wrapMode: Text.Wrap; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
                   text: "Nothing is linked until you press Link them. You can remove the link in the task window." }
        }

        // ---------------------------------------------------------------- buttons
        RowLayout {
            Layout.fillWidth: true; Layout.leftMargin: 16; Layout.rightMargin: 16; Layout.bottomMargin: 16; Layout.topMargin: 2; spacing: 8
            // mail
            Btn { visible: ac.type === "mail" && !ac.c.can_draft; text: "Not now"; onClicked: ac.answer("deny") }
            // v0.6 Gmail: "no" keeps it as a draft in Gmail, so nothing you or the AI wrote is lost
            Btn { visible: ac.type === "mail" && !!ac.c.can_draft; text: "Keep as draft"
                  onClicked: {
                      var edited = ac.editing && (ebody.text !== (ac.c.body || "") || subj.text !== (ac.c.subject || ""))
                      ac.answer("deny", edited ? { keep_draft: true, body: ebody.text, subject: subj.text } : { keep_draft: true })
                      app.say("Kept as a draft in Gmail. Nothing was sent.")
                  } }
            Btn { visible: ac.type === "mail"; Layout.fillWidth: true; text: ac.editing ? "Stop editing" : "Edit"; onClicked: ac.editing = !ac.editing }
            Btn { visible: ac.type === "mail"; Layout.fillWidth: true; kind: "primary"; text: "Send"
                  onClicked: {
                      var edited = ac.editing && (ebody.text !== (ac.c.body || "") || subj.text !== (ac.c.subject || ""))
                      ac.answer("once", edited ? { body: ebody.text, subject: subj.text } : undefined)
                      app.say("Sending to " + ac.list(ac.c.to).join(", ") + ". You can undo for " + (ac.c.undo_s || 10) + " seconds.")
                  } }
            // invite: the other answers, New time, then the proposed answer
            Repeater {
                model: ac.type === "invite" ? ["accept", "decline", "tentative"].filter(function(a) {
                    return ac.clashing ? true : a !== ac.proposed && (a !== "tentative" || ac.proposed === "tentative") }) : []
                delegate: Btn { Layout.fillWidth: true; text: ac.answerWord(modelData); onClicked: ac.answer("once", { answer: modelData }) }
            }
            Btn { visible: ac.type === "invite"; Layout.fillWidth: true; text: "New time"
                  onClicked: { apprPop.close(); app.openDetails(ac.taskId) } }
            Btn { visible: ac.type === "invite" && !ac.clashing; Layout.fillWidth: true; kind: "primary"; text: ac.answerWord(ac.proposed) || "Accept"
                  onClicked: ac.answer("once", { answer: ac.proposed }) }
            // system
            Btn { visible: ac.type === "system"; Layout.fillWidth: true; text: "Not now"; onClicked: ac.answer("deny") }
            Btn { visible: ac.type === "system"; Layout.fillWidth: true; kind: "primary"; text: ac.c.what === "app_remove" ? "Remove" : "Allow"
                  onClicked: ac.answer("once", ac.allowMinor ? { allow_minor: true } : undefined) }
            // link (v0.8)
            Btn { visible: ac.type === "link"; Layout.fillWidth: true; text: "Cancel"; onClicked: ac.answer("deny") }
            Btn { visible: ac.type === "link"; Layout.fillWidth: true; kind: "primary"; text: "Link them"
                  onClicked: ac.answer("once", { reruns: ac.linkReruns }) }
            // routine
            Btn { visible: ac.type === "routine"; Layout.fillWidth: true
                  text: (ac.c.action === "create" || !ac.c.action) ? "Don't save" : "Not now"; onClicked: ac.answer("deny") }
            Btn { visible: ac.type === "routine" && (ac.c.action === "create" || !ac.c.action); Layout.fillWidth: true
                  text: "Change"; onClicked: { ac.changing = !ac.changing; if (ac.changing) chgField.forceActiveFocus() } }
            Btn { visible: ac.type === "routine"; Layout.fillWidth: true; kind: ac.c.action === "delete" ? "danger" : "primary"
                  text: ({ edit: "Save changes", "delete": "Delete", resume: "Turn on" })[ac.c.action] || "Save routine"
                  onClicked: ac.answer("once") }
        }
    }
}
