import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import QtQuick.Templates as T

// The "New skill…" wizard: six steps, then POST /api/skills/wizard (preview first, then save).
Popup {
    id: wz
    signal saved(string id)
    parent: T.Overlay.overlay
    modal: true; focus: true
    width: Math.min(860, (parent ? parent.width : 900) - 40)
    height: Math.min(700, (parent ? parent.height : 800) - 90)
    x: ((parent ? parent.width : width) - width) / 2
    y: Math.max(64, ((parent ? parent.height : height) - height) / 2 + 16)
    padding: 0
    closePolicy: Popup.CloseOnEscape
    T.Overlay.modal: Rectangle { color: Qt.rgba(0, 0, 0, 0.35) }
    background: Rectangle { color: app.th.card; radius: app.th.cardRadius; border.width: 1; border.color: app.th.line
        Rectangle { z: -1; anchors.fill: parent; anchors.margins: -1; anchors.topMargin: 4; radius: parent.radius; color: Qt.rgba(0, 0, 0, app.th.dark ? 0.5 : 0.14) } }

    property int step: 0
    property string msg: ""
    property bool busy: false
    property var preview: null          // { text, warnings }
    property var overlap: null          // other skills that match the trigger words
    property var tryHits: null          // other skills that match the example request
    property bool tried: false
    property var tools: ({ read_file: true, ask_user: true })
    readonly property var stepDefs: [
        ["Name and purpose", "What should this skill be called, and what does it do?", "Keep it short. The AI sees only the name and this line until it opens the skill."],
        ["When to use it", "When should the AI pick this skill?", "Give the words you would say, and an example request or two. The AI matches these to your request."],
        ["Steps", "What should the AI do, step by step?", "Write it the way you would explain it to a new colleague. Plain sentences are fine."],
        ["Tools it may ask for", "Which tools may this skill ask to use?", "Ticking a tool lets the skill ask for it. Every use still asks you first; a skill can never give itself permission."],
        ["Try it", "Try the skill before you save it", "Type a request as you would say it. This checks which skill would be picked. Nothing runs and nothing is saved."],
        ["Review and save", "Check the skill, then save it", "It is saved to your skills folder. You can open, edit or delete it in Skills."]]
    readonly property var toolDefs: [
        ["read_file", "Read files", "Only files you allow for the task"],
        ["find_files", "Find files", "Looks for files by name or words in a folder you allow"],
        ["write_file", "Write files", "Saves a new file; asks first"],
        ["edit_file", "Change files", "Shows you the change before it is saved"],
        ["run_command", "Linux commands", "Runs in the sandbox; asks first"],
        ["web_search", "Web search", "Sends only the search words; asks first"],
        ["read_web_page", "Read web pages", "Reads a page as text; asks first"],
        ["calendar_list", "Your calendar", "Looks at your events; asks first"],
        ["call_api", "Your APIs", "The APIs you added in Tools and connections; asks first"],
        ["ask_user", "Ask you a question", "Always allowed"]]

    function start() {
        step = 0; msg = ""; preview = null; overlap = null; tryHits = null; tried = false
        tools = { read_file: true, ask_user: true }
        fName.text = ""; fDesc.text = ""; fKeys.text = ""; fExamples.text = ""; fSteps.text = ""; fResult.text = ""; fAsk.text = ""; fTry.text = ""
        open()
        fName.forceActiveFocus()
    }
    function demo(n) {      // test pictures only: an example skill, opened at step n
        fName.text = "Weekly sales report"; fDesc.text = "Makes the weekly sales report from my sales file."
        fKeys.text = "sales report, weekly sales, sales this week"
        fExamples.text = "Make this week's sales report\nHow did sales go last week?"
        fSteps.text = "1. Ask which week, if I did not say.\n2. Read ~/Documents/sales.csv with read_file.\n3. Total sales by region and by product.\n4. Write a short summary with the top 3 changes from last week."
        fResult.text = "A short summary in the task"
        for (var i = 0; i < n; i++) go(i + 1)
        if (n === 4) runTry()
    }
    function chosen() { return toolDefs.filter(function(t) { return wz.tools[t[0]] }).map(function(t) { return t[0] }) }
    function stepsText() {
        var s = fSteps.text.trim()
        if (fResult.text.trim()) s += "\n\nResult: " + fResult.text.trim()
        return s
    }
    function body(isPreview) {
        var kws = fKeys.text.split(",").map(function(k) { return k.trim() }).filter(function(k) { return k !== "" })
        var b = { name: fName.text.trim(), description: fDesc.text.trim(), keywords: kws, steps: stepsText(), tools: chosen(), preview: isPreview }
        if (fAsk.text.trim()) b.ask = fAsk.text.trim()
        return b
    }
    function canNext() {
        if (step === 0) return fName.text.trim() !== "" && fDesc.text.trim() !== ""
        if (step === 2) return fSteps.text.trim() !== ""
        return true
    }
    // Other skills whose trigger words are the same as, or contain as whole words, one of these.
    function checkOverlap() {
        var mine = fKeys.text.split(",").map(function(k) { return k.trim().toLowerCase() }).filter(function(k) { return k !== "" })
        if (!mine.length) { overlap = null; return }
        var esc = function(x) { return x.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") }
        var within = function(a, b) { return new RegExp("(^|\\W)" + esc(a) + "(\\W|$)").test(b) }
        app.api("GET", "/api/skills", null, function(o, code) {
            if (code !== 200 || !o) return
            var out = []
            ;(o.skills || []).forEach(function(sk) {
                var shared = []
                ;(sk.keywords || []).forEach(function(kw) {
                    kw = String(kw).toLowerCase()
                    mine.forEach(function(t) { if ((within(t, kw) || within(kw, t)) && shared.indexOf(kw) < 0) shared.push(kw) })
                })
                if (shared.length) out.push({ name: sk.name, words: shared })
            })
            wz.overlap = out
        })
    }
    function loadPreview(cb) {
        busy = true
        app.api("POST", "/api/skills/wizard", body(true), function(o, code) {
            wz.busy = false
            if (code === 200 && o) { wz.preview = o; wz.msg = ""; if (cb) cb() }
            else wz.msg = (o && o.error) || "The skill couldn't be checked."
        })
    }
    function runTry() {
        var req = fTry.text.trim()
        if (!req) return
        app.api("POST", "/api/skills/try", { text: req }, function(o, code) {
            wz.tryHits = (code === 200 && o) ? (o.candidates || []).filter(function(c) { return c.hits > 0 }) : []
            wz.tried = true
        })
        loadPreview()
    }
    function keyHits() {
        var r = fTry.text.toLowerCase()
        return fKeys.text.split(",").map(function(k) { return k.trim() }).filter(function(k) { return k !== "" && r.indexOf(k.toLowerCase()) >= 0 })
    }
    function go(n) {
        if (n < 0 || n > 5) return
        if (n > step && !canNext()) return
        step = n; msg = ""
        if (n === 1) checkOverlap()
        if (n === 4 && !fTry.text.trim()) fTry.text = fExamples.text.split("\n")[0].trim()
        if (n === 5) loadPreview()
    }
    function save() {
        busy = true
        app.api("POST", "/api/skills/wizard", body(false), function(o, code) {
            wz.busy = false
            if (code !== 200 || !o) { wz.msg = (o && o.error) || "The skill wasn't saved."; return }
            app.say("Saved the skill " + fName.text.trim() + ((o.warnings || []).length ? ". " + o.warnings.join(" ") : ""))
            wz.saved(o.id || "")
            wz.close()
        })
    }

    component Lbl: Text { textFormat: Text.PlainText;
        Layout.fillWidth: true
        font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.Bold; font.letterSpacing: 0.8
        color: app.th.helm ? app.th.c1 : app.th.muted
    }
    component Hint: Text { textFormat: Text.PlainText;
        Layout.fillWidth: true; wrapMode: Text.WordWrap
        font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
    }
    component Box: Rectangle {          // a framed multi-line text box
        id: bx
        property alias area: ta
        property alias text: ta.text
        property string placeholder: ""
        property bool mono: false
        property bool readOnly: false
        Layout.fillWidth: true
        radius: app.th.radius; color: readOnly ? app.th.codeBg : app.th.card
        border.width: ta.activeFocus ? 2 : 1; border.color: ta.activeFocus ? app.th.accent : app.th.line
        ScrollView {
            anchors.fill: parent; anchors.margins: 2
            TextArea {
                id: ta
                wrapMode: TextArea.Wrap; readOnly: bx.readOnly; selectByMouse: true
                placeholderText: bx.placeholder; placeholderTextColor: app.th.muted
                font.family: bx.mono ? app.th.mono : app.th.font; font.pixelSize: app.fs(bx.mono ? 12 : 14); color: app.th.text
                background: null
            }
        }
    }

    contentItem: RowLayout {
        spacing: 0
        // ---- the steps
        Rectangle {
            Layout.preferredWidth: 220; Layout.fillHeight: true
            color: app.th.soft
            radius: app.th.cardRadius
            Rectangle { anchors.right: parent.right; width: app.th.cardRadius; height: parent.height; color: app.th.soft }
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 12; anchors.topMargin: 16; spacing: 4
                Text { textFormat: Text.PlainText; Layout.leftMargin: 6; Layout.bottomMargin: 8; text: app.th.up("New skill"); font.family: app.th.font; font.pixelSize: app.fs(16)
                       font.weight: Font.Bold; font.letterSpacing: app.th.caps ? 1.5 : 0; color: app.th.text }
                Repeater {
                    model: wz.stepDefs
                    delegate: Rectangle {
                        readonly property bool cur: index === wz.step
                        readonly property bool done: index < wz.step
                        Layout.fillWidth: true; implicitHeight: 38; radius: app.th.radius
                        color: cur ? app.th.card : (sma.containsMouse ? app.th.hover : "transparent")
                        Rectangle { visible: app.th.helm && parent.cur; width: 4; height: parent.height; color: app.th.c5 }
                        Row {
                            anchors.verticalCenter: parent.verticalCenter; x: 8; spacing: 10
                            Rectangle {
                                width: 22; height: 22; radius: app.th.helm ? 3 : 11
                                color: parent.parent.done ? app.th.primary : "transparent"
                                border.width: 2; border.color: index <= wz.step ? app.th.primary : app.th.line
                                Text { textFormat: Text.PlainText; anchors.centerIn: parent; text: parent.parent.parent.done ? "✓" : String(index + 1)
                                       font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.Bold
                                       color: parent.parent.parent.done ? app.th.inkAccent : app.th.text }
                            }
                            Text { textFormat: Text.PlainText; anchors.verticalCenter: parent.verticalCenter; text: modelData[0]; font.family: app.th.font; font.pixelSize: app.fs(13)
                                   font.weight: parent.parent.cur ? Font.Bold : Font.Normal; color: app.th.text }
                        }
                        MouseArea { id: sma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    onClicked: { if (index <= wz.step) wz.go(index); else { for (var i = wz.step; i < index; i++) { if (!wz.canNext()) break; wz.go(i + 1) } } } }
                    }
                }
                Item { Layout.fillHeight: true }
                Hint { Layout.leftMargin: 6; Layout.rightMargin: 6; font.pixelSize: app.fs(11)
                       text: "Saved to your skills folder. A skill only guides the AI: every tool it uses still asks you first." }
            }
        }
        // ---- the current step
        ColumnLayout {
            Layout.fillWidth: true; Layout.fillHeight: true
            Layout.margins: 20; Layout.leftMargin: 24; Layout.rightMargin: 24
            spacing: 10
            Hint { text: "Step " + (wz.step + 1) + " of 6" }
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: wz.stepDefs[wz.step][1]
                   font.family: app.th.font; font.pixelSize: app.fs(20); font.weight: Font.Bold; color: app.th.text }
            Hint { font.pixelSize: app.fs(13); text: wz.stepDefs[wz.step][2] }

            // step 1: name and purpose
            ColumnLayout {
                visible: wz.step === 0; Layout.fillWidth: true; spacing: 4
                Lbl { text: app.th.up("Name") }
                Field { id: fName; Layout.fillWidth: true; placeholder: "Weekly sales report"; maximumLength: 60 }
                Item { implicitHeight: 6 }
                Lbl { text: app.th.up("What it does (one line)") }
                Field { id: fDesc; Layout.fillWidth: true; placeholder: "Makes the weekly sales report from my sales file."; maximumLength: 200 }
                Hint { text: fDesc.text.length + " of 200 characters" }
            }
            // step 2: when to use it
            ColumnLayout {
                visible: wz.step === 1; Layout.fillWidth: true; spacing: 4
                Lbl { text: app.th.up("Trigger words") }
                Field { id: fKeys; Layout.fillWidth: true; placeholder: "sales report, weekly sales, sales this week"; onEditingFinished: wz.checkOverlap() }
                Hint { text: "Separate with commas. Avoid very common words like “today”." }
                Item { implicitHeight: 6 }
                Lbl { text: app.th.up("Example requests") }
                Box { id: fExamples; Layout.preferredHeight: 76; placeholder: "Make this week's sales report\nHow did sales go last week?" }
                Item { implicitHeight: 6 }
                Lbl { text: app.th.up("Check for overlap") }
                Rectangle {
                    Layout.fillWidth: true; implicitHeight: ovl.implicitHeight + 18; radius: app.th.radius
                    color: "transparent"; border.width: 1; border.color: app.th.line
                    Text { textFormat: Text.PlainText;
                        id: ovl; x: 10; y: 9; width: parent.width - 20; wrapMode: Text.WordWrap
                        font.family: app.th.font; font.pixelSize: app.fs(13)
                        readonly property var o: wz.overlap
                        color: o === null ? app.th.muted : o.length ? app.th.amberText : app.th.good
                        text: o === null ? "Add trigger words to check them against your other skills."
                            : o.length ? "⚠ Also used by " + o.slice(0, 4).map(function(c) { return c.name + " (" + c.words.slice(0, 3).join(", ") + ")" }).join("; ") + ". Pick words that set yours apart, or keep them if both skills fit."
                            : "✓ No other skill uses these words."
                    }
                }
            }
            // step 3: steps
            ColumnLayout {
                visible: wz.step === 2; Layout.fillWidth: true; Layout.fillHeight: wz.step === 2; spacing: 4
                Lbl { text: app.th.up("Steps") }
                Box { id: fSteps; Layout.fillHeight: true; Layout.minimumHeight: 120
                      placeholder: "1. Ask which week, if I did not say.\n2. Read ~/Documents/sales.csv.\n3. Total sales by region and by product.\n4. Write a short summary with the top 3 changes from last week." }
                Hint { text: "Words like “without asking” have no effect: every tool still asks you." }
                Item { implicitHeight: 6 }
                Lbl { text: app.th.up("Result (optional)") }
                Field { id: fResult; Layout.fillWidth: true; placeholder: "A short summary in the task, and a file in Documents" }
                Item { implicitHeight: 6 }
                Lbl { text: app.th.up("Always check with you before (optional)") }
                Field { id: fAsk; Layout.fillWidth: true; placeholder: "sending anything or deleting a file" }
            }
            // step 4: tools
            ScrollView {
                visible: wz.step === 3; Layout.fillWidth: true; Layout.fillHeight: wz.step === 3; clip: true
                contentWidth: availableWidth
                ColumnLayout {
                    width: parent.width; spacing: 6
                    Repeater {
                        model: wz.toolDefs
                        delegate: Rectangle {
                            readonly property bool on: !!wz.tools[modelData[0]]
                            Layout.fillWidth: true; implicitHeight: tr.implicitHeight + 16; radius: app.th.radius
                            color: on ? app.th.soft : app.th.card; border.width: 1; border.color: on ? app.th.accent : app.th.line
                            RowLayout {
                                id: tr; x: 10; y: 8; width: parent.width - 20; spacing: 10
                                Rectangle {
                                    implicitWidth: 18; implicitHeight: 18; radius: app.th.helm ? 2 : 4
                                    color: parent.parent.on ? app.th.primary : "transparent"; border.width: 2; border.color: parent.parent.on ? app.th.primary : app.th.line
                                    Text { anchors.centerIn: parent; visible: parent.parent.parent.on; text: "✓"; font.pixelSize: app.fs(12); font.weight: Font.Bold; color: app.th.inkAccent }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 0
                                    Text { textFormat: Text.PlainText; text: modelData[1]; font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: modelData[2]; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                                }
                            }
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                        onClicked: { var t = Object.assign({}, wz.tools); t[modelData[0]] = !t[modelData[0]]; wz.tools = t } }
                        }
                    }
                }
            }
            // step 5: try it
            ColumnLayout {
                visible: wz.step === 4; Layout.fillWidth: true; spacing: 8
                RowLayout {
                    Layout.fillWidth: true; spacing: 8
                    Field { id: fTry; Layout.fillWidth: true; placeholder: "Make this week's sales report"; onAccepted: wz.runTry() }
                    Btn { kind: "primary"; text: "Try it"; enabled2: fTry.text.trim() !== ""; onClicked: wz.runTry() }
                }
                ColumnLayout {
                    visible: wz.tried; Layout.fillWidth: true; spacing: 5
                    readonly property var hits: wz.keyHits()
                    RowLayout { Layout.fillWidth: true; spacing: 8
                        Text { textFormat: Text.PlainText; Layout.preferredWidth: 16; text: parent.parent.hits.length ? "✓" : "⚠"; font.pixelSize: app.fs(13); font.weight: Font.Bold
                               color: parent.parent.hits.length ? app.th.good : app.th.amber }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text
                               text: parent.parent.hits.length ? "Your request uses the trigger words " + parent.parent.hits.map(function(k) { return "“" + k + "”" }).join(", ") + ", so this skill would be picked."
                                                               : "None of the trigger words are in this request, so this skill might not be picked. Add the words you would really say in step 2." } }
                    RowLayout { Layout.fillWidth: true; spacing: 8
                        visible: (wz.tryHits || []).length > 0
                        Text { Layout.preferredWidth: 16; text: "i"; font.pixelSize: app.fs(13); font.weight: Font.Bold; color: app.th.muted }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text
                               text: "Other skills the picker would also look at: " + (wz.tryHits || []).slice(0, 4).map(function(c) { return c.name }).join(", ") + "." } }
                    Repeater {
                        model: wz.preview ? (wz.preview.warnings || []) : []
                        RowLayout { Layout.fillWidth: true; spacing: 8
                            Text { Layout.preferredWidth: 16; text: "⚠"; font.pixelSize: app.fs(13); color: app.th.amber }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: modelData; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.amberText } }
                    }
                    RowLayout { Layout.fillWidth: true; spacing: 8
                        Text { Layout.preferredWidth: 16; text: "i"; font.pixelSize: app.fs(13); font.weight: Font.Bold; color: app.th.muted }
                        Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted
                               text: "Practice check only: nothing ran and nothing was saved. Looks right? Press Next." } }
                }
            }
            // step 6: review and save
            ColumnLayout {
                visible: wz.step === 5; Layout.fillWidth: true; Layout.fillHeight: wz.step === 5; spacing: 4
                Lbl { text: app.th.up("Skill file") }
                Box { Layout.fillHeight: true; Layout.minimumHeight: 160; mono: true; readOnly: true
                      text: wz.preview ? wz.preview.text : (wz.busy ? "Putting the skill together…" : "") }
                Repeater {
                    model: wz.preview ? (wz.preview.warnings || []) : []
                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: "⚠ " + modelData; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.amberText }
                }
                Hint { text: "“permissions” lists the tools the steps name. It only describes the skill: each use still asks you." }
            }
            Item { Layout.fillHeight: wz.step !== 2 && wz.step !== 3 && wz.step !== 5 }
            Text { textFormat: Text.PlainText; visible: wz.msg !== ""; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: wz.msg
                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.danger }
            RowLayout {
                Layout.fillWidth: true; spacing: 8
                Btn { text: "Cancel"; onClicked: wz.close() }
                Item { Layout.fillWidth: true }
                Btn { visible: wz.step > 0; text: "Back"; onClicked: wz.go(wz.step - 1) }
                Btn { kind: "primary"; text: wz.step === 5 ? (wz.busy ? "Saving…" : "Save skill") : "Next"
                      enabled2: !wz.busy && wz.canNext() && (wz.step !== 5 || wz.preview !== null)
                      onClicked: wz.step === 5 ? wz.save() : wz.go(wz.step + 1) }
            }
        }
    }
}
