import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import "taskwords.js" as Words
import "askwords.js" as AskWords
import "copytext.js" as CopyText
import "mdsafe.js" as MdSafe
import "esc.js" as Esc

// The task window (v0.4). A task is a conversation you continue: your messages, the AI's
// answers with their steps, charts and cards, and a reply box. Mark done closes one (v0.8: a
// finished one-off task also closes itself after Settings > Home > Close finished tasks after), Reopen (or a reply) opens it again. "This task" holds the kind, the
// schedule or trigger, which results it uses, the dashboard tile and notices. "What it did"
// lists the task's actions with Undo.
Rectangle {
    id: d
    property var t: ({})
    signal closed()
    property string tab: "conv"            // conv | task | did | skills | apps | tools (v0.8: TaskUsed.qml)
    property bool inWindow: false          // v0.8: in its own window (TaskWindow.qml), which has labwc's own close button
    property bool showLoad: false

    readonly property string tid: t.id || ""
    readonly property bool live: ["thinking", "running", "needs_you"].indexOf(t.status) >= 0
    readonly property bool active: live || t.status === "queued"
    readonly property var ld: t.load || ({})
    readonly property var now: ld.now || ({})
    readonly property var peak: ld.peak || ({})
    readonly property var turns: t.turns || []
    readonly property var allSteps: t.steps || []
    readonly property bool pendingTurn: turns.length > 0 && turns[turns.length - 1].role === "user" && active
    readonly property string ttype: t.ttype || "oneoff"
    readonly property bool recurring: Words.kindKey(t) === "recurring"
    readonly property color tint: stateColor()

    color: app.th.card; radius: app.th.cardRadius
    border.width: 1; border.color: app.th.line
    // The window keeps the height of the conversation when you switch tabs, so it doesn't jump.
    property real convH: 0
    implicitHeight: Math.min(app.height - 100, Math.max(480, head.height + tabBar.height + 40 + foot.height
                                                        + (tab === "conv" ? col.implicitHeight : Math.max(convH, col.implicitHeight))))
    clip: true

    // ------------------------------------------------------------------ words and helpers
    function stateText() {
        var s = t.state || ""
        if (s === "working" || s === "queued" || s === "needs_you") return app.statusText(t)
        return ({ ready: "Ready for you", done: "Done",
                  scheduled: t.last_run === "stopped" ? "Last run stopped · it still repeats" : t.last_run === "failed" ? "Last run didn't finish · it still repeats"
                           : t.schedule && t.schedule.every === "once" ? "Reminder set"
                           : !t.trigger ? "Waiting for its next run" : t.trigger.type === "file" ? "Waiting for a new file" : "Waiting for new mail",
                  failed: "Didn't finish", stopped: "Stopped" })[s] || app.statusText(t)
    }
    function stateColor() {
        var s = t.state || ""
        if (t.paused) return app.th.muted
        if (s === "needs_you") return app.th.amber
        if (s === "working") return app.th.primary
        if (s === "ready") return app.th.good
        if (s === "scheduled") return app.th.accent
        if (s === "failed") return app.th.danger
        return app.th.muted
    }
    function schedText(s, tr) {   // "every Monday at 08:30", in the middle of a sentence
        var x = Words.everyLong(s, tr, app.home)
        return x.charAt(0).toLowerCase() + x.slice(1)
    }
    function kindLabel() {
        var k = Words.kindKey(t)
        if (k === "recurring") return Words.kindWord(k) + " · " + Words.everyLong(t.schedule, t.trigger, app.home)
        if (k === "project") return Words.kindWord(k) + (t.project ? " · " + t.project : "")
        return Words.kindWord(k)
    }
    readonly property int answerCount: turns.filter(function(x) { return x.role === "assistant" }).length
    readonly property int lastAnswerIndex: { for (var i = turns.length - 1; i >= 0; i--) if (turns[i].role !== "user") return i; return -1 }
    property int copiedAt: -1
    function copyText(v) { clip.text = CopyText.hide(plainCopy(v)); clip.selectAll(); clip.copy(); clip.text = "" }
    // An email draft: from its Subject line (or greeting) on, without Markdown marks or a closing note about sending.
    function isDraft(v) { return /^\s*(\*\*)?subject\s*:/im.test(v || "") }
    function plainCopy(v) {
        var t = (v || "").replace(/\*\*|__/g, "").replace(/^#{1,6}\s+/gm, "").replace(/^\s*[-*]\s+(?=\S)/gm, "- ")
        var m = t.match(/^\s*subject\s*:/im)
        if (m) t = t.substring(t.search(/^\s*subject\s*:/im))
        t = t.replace(/\n+\s*(nothing (was|has been) sent|this is (only )?a draft|i (haven't|have not|didn't) sent?)[^\n]*$/i, "")
        return t.trim()
    }
    TextEdit { id: clip; visible: false }
    // v0.8: your own message, or the whole conversation, as plain text; keys and tokens become [hidden] (copytext.js)
    function copyPlain(v) { clip.text = CopyText.hide(v || ""); clip.selectAll(); clip.copy(); clip.text = "" }
    function copyConversation() { copyPlain(CopyText.conversation(d.turns, function(ts) { return d.when(ts) })); app.say("Copied the conversation.") }
    function when(ts) {   // a date and time in words
        if (!ts) return "–"
        var dt = new Date(ts * 1000), today = new Date()
        if (dt.toDateString() === today.toDateString()) return "Today " + Qt.formatTime(dt, "hh:mm")
        return Qt.formatDateTime(dt, "ddd d MMM hh:mm")
    }
    function timeText() {
        if (t.next_run && !active && !t.closed) return "Next run " + when(t.next_run)
        if (t.closed) return "Marked done " + when(t.closed_at)
        return app.timeLine(t)
    }
    function stepsFor(i) {   // the steps of the answer turn i: between the message before it and it
        var hi = i < turns.length ? turns[i].t : 1e12
        var lo = 0
        for (var j = i - 1; j >= 0; j--) if (turns[j].role === "user") { lo = turns[j].t; break }
        return allSteps.filter(function(s) { return s.t >= lo - 0.001 && s.t <= hi + 0.001 && s.text.indexOf("──") !== 0 })
    }
    function taskTitle(id) { var x = app.taskById(id); return x.title || "a removed task" }
    readonly property var usedBy: (app.st.tasks || []).filter(function(x) {
        return (x.uses || []).some(function(u) { return u.id === d.tid }) })
    readonly property var useCandidates: (app.st.tasks || []).filter(function(x) {
        return x.id !== d.tid && x.kind === "ask" && ["ready", "done", "scheduled"].indexOf(x.state) >= 0
               && !(d.t.uses || []).some(function(u) { return u.id === x.id }) })

    function post(path, body, after) {
        app.api("POST", "/api/tasks/" + tid + path, body, function(o, code) {
            if (code >= 400) d.err = (o && o.error) || "That didn't work."
            else d.err = ""
            app.refresh()
            if (after) after(o, code)
        })
    }
    property string err: ""
    function send(text) {   // the reply box's text, or the text given
        var s = (text !== undefined ? String(text) : reply.text).trim()
        if (!s || active) return
        app.api("POST", "/api/tasks/" + tid + "/reply", { text: s }, function(o, code) {
            if (code === 200) { reply.text = ""; d.tab = "conv"; body.stick = true; d.err = "" }
            else d.err = (o && o.error) || "The reply didn't go through."
            app.refresh()
        })
    }
    function scrollTo(y) { body.stick = false; body.contentY = Math.min(y, Math.max(0, body.contentHeight - body.height)) }

    // ------------------------------------------------------------------ schedule editor state
    property string kindEdit: ""           // "" shows the task's own kind
    readonly property string kindShown: kindEdit || Words.kindKey(t)
    property string eStart: "time"         // time | file | mail
    property string eEvery: "day"
    property string eAt: "08:00"
    property var eWeekdays: [0]           // weekly: one or more days, 0 = Monday
    property int eMonthday: 1              // 31 = the last day of the month
    property int eMonth: 1                 // quarter: 1-3, which month of the quarter; year: 1-12
    property int eN: 3
    property string eDate: ""              // once: YYYY-MM-DD
    property string eFolder: "~/Downloads"
    property string eMatch: "*"
    property string eService: "thunderbird"   // v0.7: all mail comes through Thunderbird
    property string eWords: ""
    property string ePrompt: ""
    property string eProject: ""
    property string schedErr: ""
    property bool pickUses: false
    function initEdit() {
        var s = t.schedule || {}, tr = t.trigger || {}
        kindEdit = ""; schedErr = ""; err = ""; pickUses = false
        eStart = t.trigger ? tr.type : "time"
        eEvery = s.every || "day"; eAt = s.at || "08:00"
        eWeekdays = Words.weekdays(s); eMonthday = s.monthday || 1; eN = s.n || 3
        eDate = s.date || Qt.formatDate(new Date(Date.now() + 86400000), "yyyy-MM-dd")
        eMonth = s.month || (s.every === "year" ? new Date().getMonth() + 1 : 1)
        eFolder = tr.type === "file" ? String(tr.folder || "~/Downloads").replace(app.home, "~") : "~/Downloads"
        eMatch = tr.type === "file" ? (tr.match || "*") : "*"
        eService = "thunderbird"
        eWords = tr.type === "mail" ? (tr.match || "") : ""
        ePrompt = (t.trigger ? tr.prompt : s.prompt) || ""
        eProject = t.project || ""
        // the boxes stop following these once you type in them, so set them again
        fProject.text = eProject; fAt.text = eAt; fDate.text = eDate; fFolder.text = eFolder; fMatch.text = eMatch
        fWords.text = eWords; fPrompt.text = ePrompt
    }
    function editSchedule() {
        var s = { every: eEvery, at: eAt }
        if (eEvery === "week") s.weekday = eWeekdays.length > 1 ? eWeekdays : (eWeekdays[0] || 0)
        if (eEvery === "month" || eEvery === "quarter" || eEvery === "year") s.monthday = eMonthday
        if (eEvery === "quarter") s.month = Math.max(1, Math.min(3, eMonth))
        if (eEvery === "year") s.month = eMonth
        if (eEvery === "hours") s.n = eN
        if (eEvery === "once") s.date = eDate
        if (ePrompt.trim()) s.prompt = ePrompt.trim()
        return s
    }
    function toggleDay(i) {   // a weekly task runs on at least one day
        var l = eWeekdays.slice(), k = l.indexOf(i)
        if (k >= 0) { if (l.length > 1) l.splice(k, 1) } else l.push(i)
        eWeekdays = l.sort()
    }
    function setEvery(v) {
        eEvery = v
        if (v === "quarter" && eMonth > 3) eMonth = 1
    }
    readonly property bool atOk: /^([01]?\d|2[0-3]):[0-5]\d$/.test(eAt)
    readonly property bool dateOk: /^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$/.test(eDate)
    function nextRunsText() {
        if (eStart === "file") return "when a new file like " + (eMatch || "*") + " lands in " + (eFolder || "~/Downloads") +
                                      ". The file is read as outside text: it can't give the AI orders."
        if (eStart === "mail") return "when new mail" + (eWords ? " about " + eWords : "") + " arrives. Mail is read as outside text: it can't give the AI orders, and nothing is sent."
        if (!atOk && eEvery !== "hours") return "give the time as HH:MM, for example 07:30."
        var s = editSchedule(), x = Date.now() / 1000, out = []
        if (eEvery === "once") {
            if (!dateOk) return "give the day as YYYY-MM-DD, for example 2026-12-24."
            x = Words.nextRun(s, x)
            return x ? Qt.formatDateTime(new Date(x * 1000), "ddd d MMM yyyy hh:mm") + ", once" : "that time has already passed."
        }
        for (var i = 0; i < 3; i++) { x = Words.nextRun(s, x); out.push(Qt.formatDateTime(new Date(x * 1000), "ddd d MMM hh:mm")) }
        return out.join(", ")
    }
    function saveSchedule() {
        var b
        if (eStart === "time") {
            if (!atOk && eEvery !== "hours") { schedErr = "Give the time as HH:MM, for example 07:30."; return }
            if (eEvery === "once" && !dateOk) { schedErr = "Give the day as YYYY-MM-DD, for example 2026-12-24."; return }
            b = { schedule: editSchedule(), trigger: null, ttype: "recurring" }
        } else if (eStart === "file") {
            b = { trigger: { type: "file", folder: eFolder || "~/Downloads", match: eMatch || "*", prompt: ePrompt.trim() }, schedule: null, ttype: "recurring" }
        } else {
            b = { trigger: { type: "mail", service: eService, match: eWords, prompt: ePrompt.trim() }, schedule: null, ttype: "recurring" }
        }
        app.api("POST", "/api/tasks/" + tid + "/settings", b, function(o, code) {
            if (code >= 400) { d.schedErr = (o && o.error) || "That didn't save. Check the time and days, and try again."; return }
            d.schedErr = ""; d.kindEdit = ""; app.say("Schedule saved"); app.refresh()
        })
    }
    function setKind(k) {
        schedErr = ""
        if (k === "oneoff") { kindEdit = ""; post("/settings", { ttype: "oneoff", schedule: null, trigger: null }) }
        else if (k === "project") kindEdit = "project"
        else kindEdit = "recurring"
    }
    function setUses(list) { post("/settings", { uses: list }) }
    // What you allowed this task to keep using (the same rows as the Access page). Taking one back stops the
    // task if it is working, as on the Access page.
    readonly property var grants: (app.st.grants || []).filter(function(g) { return g.task_id === d.tid && d.tid !== "" })
    function revoke(id) { app.api("POST", "/api/access/revoke", { id: id }, function() { app.refresh() }) }

    // ------------------------------------------------------------------ the action log of this task
    property var actions: []
    property bool actionsLoaded: false
    property string undoMsg: ""
    function loadActions() {
        if (!tid) return
        var want = tid
        app.api("GET", "/api/tasks/" + tid + "/actions", null, function(o, code) {
            if (code === 200 && o && want === d.tid) { d.actions = o.actions || []; d.actionsLoaded = true }
        })
    }
    function undo(aid) {
        app.api("POST", "/api/actions/" + aid + "/undo", {}, function(o, code) {
            d.undoMsg = code === 200 ? ((o && o.message) || "Undone.") : ((o && o.error) || "Undo didn't work.")
            d.loadActions(); app.refresh()
        })
    }
    Timer { interval: 3000; repeat: true; running: d.tab === "did" && d.active; onTriggered: d.loadActions() }
    onTidChanged: {
        reply.text = ""; err = ""
        tab = "conv"; showLoad = false; actions = []; actionsLoaded = false; undoMsg = ""; convH = 0
        initEdit(); loadActions(); body.stick = true; Qt.callLater(body.toEnd)
    }
    onShowLoadChanged: if (showLoad) { tab = "conv"; body.stick = false; Qt.callLater(function() { body.contentY = 0 }) }
    onLiveChanged: loadActions()
    onTabChanged: { err = ""; if (tab === "did") loadActions(); if (tab === "conv") { body.stick = true; Qt.callLater(body.toEnd) } }

    // ------------------------------------------------------------------ small parts
    component Seg: Rectangle {          // a choice button in a row of choices
        id: sg
        property string text: ""
        property bool on: false
        property bool tiny: false
        signal clicked()
        implicitHeight: tiny ? 28 : 32; implicitWidth: sgt.implicitWidth + (tiny ? 16 : 24)
        radius: app.th.radius
        color: on ? app.th.primary : (sgm.containsMouse ? app.th.hover : app.th.card)
        border.width: 1; border.color: on ? app.th.primary : app.th.line
        Text { textFormat: Text.PlainText; id: sgt; anchors.centerIn: parent; text: app.th.helm ? sg.text.toUpperCase() : sg.text
               font.family: app.th.font; font.pixelSize: app.fs(sg.tiny ? 12 : 13); font.weight: Font.DemiBold
               font.letterSpacing: app.th.helm ? 0.8 : 0; color: sg.on ? app.th.inkAccent : app.th.text }
        MouseArea { id: sgm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: sg.clicked() }
    }
    component Sw: Rectangle {           // on/off switch
        id: sw
        property bool on: false
        signal toggled()
        implicitWidth: 40; implicitHeight: 22; radius: 11
        color: on ? app.th.good : app.th.line
        Rectangle { width: 18; height: 18; radius: 9; y: 2; x: sw.on ? 20 : 2; color: "#ffffff"
                    Behavior on x { enabled: app.motion; NumberAnimation { duration: 120 } } }
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: sw.toggled() }
    }
    component Cap: Text {               // a small capital heading
        textFormat: Text.PlainText      // v0.8.2: names and outside text show as written
        font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.Bold; font.letterSpacing: 0.7
        color: app.th.helm ? app.th.c1 : app.th.muted
    }
    component Note: Text {
        textFormat: Text.PlainText      // v0.8.2: names and outside text show as written
        Layout.fillWidth: true; wrapMode: Text.WordWrap
        font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
    }
    component Step: RowLayout {         // one step, small
        id: sp
        property string text: ""
        property bool current: false
        readonly property bool warn: text.indexOf("⚠") === 0
        Layout.fillWidth: true; spacing: 6
        Text { textFormat: Text.PlainText; Layout.preferredWidth: 14; Layout.alignment: Qt.AlignTop
               text: sp.current ? "◌" : sp.warn ? "⚠" : "✓"
               font.pixelSize: app.fs(12); font.weight: Font.Bold
               color: sp.current ? d.tint : sp.warn ? app.th.amber : app.th.good }
        Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: sp.warn ? sp.text.substring(1).trim() : sp.text; wrapMode: Text.WordWrap
               font.family: app.th.font; font.pixelSize: app.fs(12)
               color: sp.current ? app.th.text : sp.warn ? app.th.amberText : app.th.muted }
    }
    component StepList: ColumnLayout {  // the steps of one answer: the last three, or all when opened
        id: sl
        property var items: []
        property bool liveTurn: false
        property bool open: false
        readonly property int shown: open || liveTurn ? Math.min(items.length, 8) : Math.min(items.length, 3)
        Layout.fillWidth: true; spacing: 2
        visible: items.length > 0
        Text { textFormat: Text.PlainText;
            visible: sl.items.length > sl.shown
            text: (sl.open ? "▾ " : "▸ ") + (sl.items.length - sl.shown) + " earlier step" + (sl.items.length - sl.shown > 1 ? "s" : "")
            font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.accent
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: sl.open = true }
        }
        Repeater {
            model: sl.shown
            delegate: Step {
                readonly property int k: sl.items.length - sl.shown + index
                text: (sl.items[k] || {}).text || ""
                current: sl.liveTurn && k === sl.items.length - 1
            }
        }
    }
    component Answer: TextEdit {        // an answer, drawn as Markdown (or plain in the plain style)
        property string src: ""
        Layout.fillWidth: true
        readOnly: true; selectByMouse: true
        textFormat: app.st.style === "plain" ? TextEdit.PlainText : TextEdit.MarkdownText
        text: app.st.style === "plain" ? MdSafe.inert(src.trim())     // v0.8.2: through the shared filter, no pictures or raw HTML
                                       : MdSafe.safe(src.trim(), String(app.th.dark ? app.th.primary : app.th.accent))
        wrapMode: Text.Wrap
        font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text
        selectionColor: app.th.accent; selectedTextColor: app.th.inkAccent
    }

    // ------------------------------------------------------------------ header
    Rectangle { width: parent.width; height: 3; color: d.tint; radius: app.th.cardRadius; z: 3 }
    Rectangle {
        id: head
        // The title has a line of its own, so the buttons never cut it short (Helm's capitals are wide).
        width: parent.width; height: hcol.implicitHeight + 22; color: app.th.topBar; radius: app.th.cardRadius
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: parent.radius; color: parent.color }
        ColumnLayout {
            id: hcol
            x: 18; y: 12; width: parent.width - 30
            spacing: 6
            RowLayout {
                Layout.fillWidth: true; spacing: 8
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: d.t.title || ""; wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight
                       font.family: app.th.font; font.pixelSize: app.fs(17); font.weight: Font.Bold; color: app.th.text }
                CopyMenu { Layout.alignment: Qt.AlignTop; onCopyAll: d.copyConversation() }      // v0.8: ⋯ Copy conversation
                Btn { Layout.alignment: Qt.AlignTop; small: true; kind: "ghost"; text: "×"; visible: !d.inWindow; onClicked: d.closed() }
            }
            Text { Layout.fillWidth: true; textFormat: Text.StyledText; wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight
                   text: "<font color='" + d.tint + "'><b>" + app.th.up(d.stateText()) + "</b></font>  ·  "
                         + Esc.esc(d.kindLabel() + "  ·  " + d.timeText())
                   font.family: app.th.font; font.pixelSize: app.fs(13); font.letterSpacing: 0; color: app.th.muted }
            UnderstoodLine { Layout.fillWidth: true; t: d.t }      // v0.8: the kind of ask, with Change
            RowLayout {
                Layout.fillWidth: true; spacing: 8
                Btn { small: true
                      text: d.t.closed ? "Reopen" : d.recurring ? "Stop and mark done" : "Mark done"
                      kind: !d.t.closed && d.t.state === "ready" ? "primary" : "normal"
                      enabled2: !d.active
                      onClicked: d.post(d.t.closed ? "/reopen" : "/done", {}, function(o, code) {
                          if (code === 200 && o && o.ended_grants)
                              app.say("Marked done. Ended " + o.ended_grants + (o.ended_grants === 1 ? " OK" : " OKs") +
                                      " given for this task; Reopen brings them back. " + (o.kept_note || ""))
                      }) }
                Btn { small: true; text: "Load"; kind: d.showLoad ? "primary" : "normal"
                      onClicked: d.showLoad = !d.showLoad }
                // v0.8: when a finished task closes by itself (Settings > Home > Close finished tasks after)
                Text { textFormat: Text.PlainText; objectName: "closesWords"; visible: !!d.t.closes_words && !d.t.closed; Layout.fillWidth: true; elide: Text.ElideRight
                       text: d.t.closes_words || ""; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                Item { Layout.fillWidth: true }
            }
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: app.th.line }
    }

    // ------------------------------------------------------------------ tabs
    Rectangle {
        id: tabBar
        anchors.top: head.bottom; width: parent.width; height: 38; color: "transparent"
        Row {
            x: 12; height: parent.height; spacing: 4
            Repeater {
                model: [["conv", "Conversation"], ["task", "This task"],
                        ["did", "What it did" + (d.actionsLoaded && d.actions.length ? " · " + d.actions.length : "")]].concat(used.tabs)
                delegate: Item {
                    width: tl.implicitWidth + 20; height: tabBar.height
                    readonly property bool on: d.tab === modelData[0]
                    Text { textFormat: Text.PlainText; id: tl; anchors.centerIn: parent; text: app.th.up(modelData[1])
                           font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: parent.on ? Font.Bold : Font.DemiBold
                           font.letterSpacing: app.th.caps ? 0.8 : 0; color: parent.on ? app.th.text : app.th.muted }
                    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 2; visible: parent.on
                                color: app.th.helm ? app.th.c1 : app.th.primary }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: d.tab = modelData[0] }
                }
            }
        }
        Rectangle {        // the task read outside text
            visible: !!d.t.tainted
            anchors.right: parent.right; anchors.rightMargin: 14; anchors.verticalCenter: parent.verticalCenter
            height: 22; width: tw.implicitWidth + 16; radius: app.th.helm ? 2 : 11
            color: app.th.amberSoft; border.width: 1; border.color: app.th.amber
            Text { textFormat: Text.PlainText; id: tw; anchors.centerIn: parent; text: app.th.up("Read outside text"); font.family: app.th.font
                   font.pixelSize: app.fs(11); font.weight: Font.Bold; color: app.th.amberText }
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: d.tab = "did" }
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: app.th.line }
    }

    // ------------------------------------------------------------------ body
    Flickable {
        id: body
        property bool stick: true
        function toEnd() { contentY = Math.max(0, contentHeight - height) }
        anchors.top: tabBar.bottom; anchors.bottom: foot.top; anchors.left: parent.left; anchors.right: parent.right
        anchors.leftMargin: 1; anchors.rightMargin: 1
        contentHeight: col.implicitHeight + 30; clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}
        onContentHeightChanged: if (stick && d.tab === "conv") Qt.callLater(toEnd)
        onHeightChanged: if (stick && d.tab === "conv") Qt.callLater(toEnd)
        onMovementEnded: stick = contentY >= contentHeight - height - 24
        WheelHandler { onWheel: body.stick = false }

        ColumnLayout {
            id: col
            x: 18; y: 14; width: body.width - 36
            spacing: 12

            // ============================================================ conversation
            ColumnLayout {
                Layout.fillWidth: true; spacing: 12
                visible: d.tab === "conv"
                onImplicitHeightChanged: if (d.tab === "conv" && implicitHeight > 0) d.convH = implicitHeight

                // Details: time, load, memory, access
                Rectangle {
                    Layout.fillWidth: true; visible: d.showLoad
                    implicitHeight: det.implicitHeight + 24; radius: app.th.radius; color: app.th.soft
                    ColumnLayout {
                        id: det; x: 12; y: 12; width: parent.width - 24; spacing: 8
                        GridLayout {
                            Layout.fillWidth: true; columns: 4; columnSpacing: 8; rowSpacing: 8
                            Repeater {
                                model: [
                                    ["Started", d.t.started ? d.when(d.t.started) : (d.t.status === "queued" ? "Not yet" : d.when(d.t.created))],
                                    [d.t.finished ? "Took" : "Elapsed", d.t.started ? app.dur(d.t.elapsed) : "–"],
                                    d.recurring ? ["Runs", String(d.t.runs || 0)] : ["Turns", String(d.answerCount)],
                                    ["Model", d.t.model || "–"]
                                ]
                                delegate: Rectangle {
                                    Layout.fillWidth: true; Layout.preferredWidth: 1; implicitHeight: 46
                                    radius: app.th.radius; color: app.th.card
                                    Column {
                                        x: 10; y: 6; width: parent.width - 20; spacing: 2
                                        Text { textFormat: Text.PlainText; text: modelData[0].toUpperCase(); font.family: app.th.font; font.pixelSize: app.fs(10); font.letterSpacing: 0.6; color: app.th.muted }
                                        Text { textFormat: Text.PlainText; width: parent.width; text: modelData[1]; elide: Text.ElideRight
                                               font.family: index < 2 ? app.th.mono : app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
                                    }
                                }
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Cap { Layout.fillWidth: true; text: d.live ? "LOAD FROM THIS TASK NOW" : "LOAD FROM THIS TASK (PEAK)" }
                            Text { textFormat: Text.PlainText; text: d.ld.mem_bytes ? app.human(d.ld.mem_bytes) + " of memory, plus the shared model" : ""
                                   font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                        }
                        Meter { Layout.fillWidth: true; labelWidth: 40; valueWidth: 44; k: "CPU"; v: d.live ? d.now.cpu : d.peak.cpu; tint: d.tint }
                        Meter { Layout.fillWidth: true; labelWidth: 40; valueWidth: 44; k: "RAM"; v: d.live ? d.now.mem : d.peak.mem; tint: d.tint }
                        Meter { Layout.fillWidth: true; labelWidth: 40; valueWidth: 44; k: "GPU"; v: d.live ? d.now.gpu : d.peak.gpu; tint: d.tint }
                        Sparkline { Layout.fillWidth: true; Layout.preferredHeight: 40; visible: (d.ld.cpu_hist || []).length > 1
                                    values: d.ld.cpu_hist || []; tint: d.tint }
                        Note { text: "Shares of the whole computer, CPU over the last 60 seconds. The model's work counts for the task using it. GPU shows only with an NVIDIA card and its driver." }
                        Cap { text: "MODEL MEMORY FOR THIS TASK" }
                        Rectangle {
                            Layout.fillWidth: true; implicitHeight: 6; radius: 3; color: app.th.card
                            Rectangle { height: parent.height; radius: 3; color: app.th.accent
                                        width: parent.width * Math.min(100, d.t.ctx_pct || 0) / 100 }
                        }
                        Note { text: (d.t.ctx_pct || 0) + "% in use. When it fills up, older turns are summarised, so the task can go on for weeks." }
                        Note { visible: (d.t.folders || []).length > 0
                               text: "Access: " + (d.t.folders || []).map(function(f) { return f.replace(app.home, "~") }).join(", ") }
                    }
                }

                // v0.8: the plan, ticked off as it goes; then results it uses and tasks that use it, in plain words
                PlanSteps { Layout.fillWidth: true; plan: (d.t.think || {}).plan || null }
                TaskUses { Layout.fillWidth: true; t: d.t }

                // The turns
                Repeater {
                    model: d.turns.length
                    delegate: ColumnLayout {
                        id: turn
                        readonly property var m: d.turns[index] || ({})
                        readonly property bool you: m.role === "user"
                        readonly property bool run: you && !!m.label
                        Layout.fillWidth: true; spacing: 4

                        // a scheduled or triggered run starts with a divider, not a message from you
                        RowLayout {
                            Layout.fillWidth: true; Layout.topMargin: 4; visible: turn.run; spacing: 10
                            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: app.th.line }
                            Text { textFormat: Text.PlainText; text: turn.m.label || ""; font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold
                                   color: app.th.helm ? app.th.c1 : app.th.muted }
                            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: app.th.line }
                        }
                        // your message
                        Rectangle {
                            visible: turn.you && !turn.run
                            Layout.alignment: Qt.AlignRight
                            Layout.maximumWidth: col.width * 0.78
                            implicitWidth: Math.min(yt.implicitWidth + 26, col.width * 0.78)
                            implicitHeight: yt.implicitHeight + 18
                            radius: app.th.cardRadius; color: app.th.accent
                            TextEdit { id: yt; x: 13; y: 9; width: parent.width - 26; text: turn.m.text || ""; wrapMode: Text.Wrap
                                       readOnly: true; selectByMouse: true; textFormat: TextEdit.PlainText   // v0.8: select and Ctrl+C
                                       selectionColor: app.th.inkAccent; selectedTextColor: app.th.accent
                                       font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.inkAccent }
                        }
                        RowLayout {
                            visible: turn.you && !turn.run; Layout.alignment: Qt.AlignRight; spacing: 8
                            // v0.8: Copy on your own messages too
                            Btn { small: true; kind: "ghost"; text: d.copiedAt === index ? "Copied" : "Copy"
                                  onClicked: { d.copyPlain(turn.m.text || ""); d.copiedAt = index } }
                            Text { textFormat: Text.PlainText; text: "You · " + app.hm(turn.m.t)
                                   font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                        }
                        // the AI's answer
                        Rectangle {
                            visible: !turn.you
                            Layout.fillWidth: true
                            implicitHeight: ai.implicitHeight + 22
                            radius: app.th.cardRadius; color: app.th.helm ? app.th.soft : "transparent"
                            border.width: app.th.helm ? 0 : 1; border.color: app.th.line
                            Rectangle { visible: app.th.helm; width: 3; height: parent.height; color: app.th.c2 }
                            ColumnLayout {
                                id: ai; x: 14; y: 11; width: parent.width - 28; spacing: 8
                                StepList { items: turn.you ? [] : d.stepsFor(index) }
                                Answer { src: turn.m.text || ""; visible: (turn.m.text || "").length > 0 }
                                Repeater { model: turn.you ? [] : (turn.m.charts || []); delegate: ChartView { c: modelData } }
                                Text { Layout.fillWidth: true; visible: !turn.you && d.isDraft(turn.m.text); wrapMode: Text.WordWrap
                                       text: "Draft only. Svareon can't send email: Copy puts just the email on the clipboard for your mail app."
                                       font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: app.th.amberText }
                                RowLayout {
                                    Layout.fillWidth: true; spacing: 8
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true
                                           text: "Svareon · " + app.hm(turn.m.t)
                                                 + (turn.m.status === "failed" ? " · didn't finish" : turn.m.status === "stopped" ? " · stopped" : "")
                                           font.family: app.th.font; font.pixelSize: app.fs(11)
                                           color: turn.m.status === "failed" ? app.th.danger : app.th.muted }
                                    // Copy the answer as plain text, to paste into a mail or a document
                                    Btn { small: true; visible: (turn.m.text || "").length > 0
                                          text: d.copiedAt === index ? "Copied" : "Copy"
                                          onClicked: { d.copyText(turn.m.text || ""); d.copiedAt = index } }
                                    // The newest answer can go on My dashboard as a tile
                                    Btn { small: true; visible: !d.t.pinned && !d.t.reminder && index === d.lastAnswerIndex && (turn.m.text || "").length > 0
                                          text: "Pin to dashboard"
                                          onClicked: d.post("/settings", { pinned: true }) }
                                }
                            }
                        }
                    }
                }

                // The turn that is running now
                Rectangle {
                    visible: d.pendingTurn
                    Layout.fillWidth: true
                    implicitHeight: lv.implicitHeight + 22
                    radius: app.th.cardRadius; color: app.th.helm ? app.th.soft : "transparent"
                    border.width: app.th.helm ? 0 : 1; border.color: app.th.line
                    Rectangle { visible: app.th.helm; width: 3; height: parent.height; color: d.tint }
                    ColumnLayout {
                        id: lv; x: 14; y: 11; width: parent.width - 28; spacing: 8
                        StepList { items: d.pendingTurn ? d.stepsFor(d.turns.length) : []; liveTurn: d.live }
                        Answer { src: d.pendingTurn ? (d.t.output || "") : ""; visible: d.pendingTurn && (d.t.output || "").length > 0 }
                        Repeater { model: d.pendingTurn ? (d.t.charts || []) : []; delegate: ChartView { c: modelData } }
                        Text { textFormat: Text.PlainText;
                            Layout.fillWidth: true; wrapMode: Text.WordWrap
                            visible: !!d.t.waiting || !!d.t.paused
                            text: d.t.paused ? "Paused. It uses no CPU while paused, and the clock stops. Press Resume to carry on from where it stopped."
                                 : d.t.waiting === "model" ? "Waiting for its turn with the model. The model answers one task at a time." + (d.t.ahead ? " " + d.t.ahead + " ahead." : "")
                                 : "Waiting for a free slot. " + (app.st.max_tasks || 3) + " tasks run at once; change this in Settings." + (d.t.ahead ? " " + d.t.ahead + " ahead." : "")
                            font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted
                        }
                        RowLayout {
                            visible: d.pendingTurn && !d.t.request && !d.t.paused && !d.t.waiting
                            spacing: 8
                            Rectangle {
                                width: 14; height: 14; radius: 7; color: "transparent"; border.width: 2; border.color: app.th.line
                                Rectangle { width: 6; height: 6; radius: 3; color: app.th.primary; x: 4; y: -1 }
                                RotationAnimation on rotation { from: 0; to: 360; duration: 1000; loops: Animation.Infinite; running: parent.visible && app.motion }
                            }
                            Text { textFormat: Text.PlainText; text: d.turns.length > 1 ? "Working on your reply…" : "Working on it…"
                                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                        }
                    }
                }
                // v0.7: the Policy check step, before the AI read the request (its Ask me buttons are on the AccessCard)
                Rectangle {
                    visible: !!d.t.policy && !(d.t.request && d.t.request.kind === "policy.ask")
                    Layout.fillWidth: true; implicitHeight: pcx.implicitHeight + 22
                    radius: app.th.cardRadius; color: "transparent"; border.width: 1; border.color: app.th.line
                    PolicyCheck { id: pcx; x: 14; y: 11; width: parent.width - 28; p: d.t.policy || ({}); taskId: d.tid }
                }
                BrowserStrip { Layout.fillWidth: true; t: d.t }      // v0.7: the AI's tab in Firefox
                AccessCard {
                    Layout.fillWidth: true
                    visible: !!d.t.request
                    req: d.t.request || ({})
                    taskId: d.tid
                }

                // A request to change bank or payment details was read: shown until the task is done
                Rectangle {
                    Layout.fillWidth: true; visible: !!d.t.fraud_warning
                    implicitHeight: fraudText.implicitHeight + 16; color: Qt.rgba(0.85, 0.25, 0.2, 0.14); radius: app.th.helm ? 0 : 4
                    border.color: app.th.danger; border.width: 1
                    Text { textFormat: Text.PlainText; id: fraudText; x: 12; y: 8; width: parent.width - 24; wrapMode: Text.WordWrap
                           text: "Possible payment fraud. " + String(d.t.fraud_warning || "")
                           font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
                }
                // Safety line: the task read outside text
                Rectangle {
                    Layout.fillWidth: true; visible: !!d.t.tainted
                    implicitHeight: sf.implicitHeight + 16; color: app.th.amberSoft; radius: app.th.helm ? 0 : 4
                    Rectangle { width: 3; height: parent.height; color: app.th.amber }
                    Text { id: sf; x: 14; y: 8; width: parent.width - 24; wrapMode: Text.WordWrap
                           text: "This task read text from outside: a web page, mail or a file someone else wrote. That text can't give the AI orders, and from now on every save, change or web use in this task asks you first."
                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.amberText }
                }

                Text { textFormat: Text.PlainText; Layout.fillWidth: true; visible: d.err !== ""; text: d.err; wrapMode: Text.WordWrap
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.danger }

                // Where the task stands
                Rectangle {
                    Layout.fillWidth: true; implicitHeight: ft.implicitHeight + 16
                    radius: app.th.radius; color: app.th.soft
                    Text { textFormat: Text.PlainText;
                        id: ft; x: 12; y: 8; width: parent.width - 24; wrapMode: Text.WordWrap
                        font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
                        text: d.t.closed ? "You marked this task done. Reply below to open it again."
                            : d.t.status === "needs_you" ? "Waiting for your answer above."
                            : d.t.status === "queued" ? "Waiting for a free slot. It starts when a running task finishes, or you can Stop it."
                            : d.active ? "Working. You can reply when this turn is finished, or Stop it."
                            : d.t.next_run ? "Next run " + d.when(d.t.next_run) + ". Reply to change what it does; it stays open until you stop it and mark it done."
                            : d.t.trigger ? "It runs " + d.schedText(null, d.t.trigger) + ". Reply to change what it does; it stays open until you stop it and mark it done."
                            : d.t.closes_words ? "Svareon finished this turn. Reply to keep going, or press Mark done. " + d.t.closes_words
                            : "Svareon finished this turn. Reply to keep going, or press Mark done."
                    }
                }
            }

            // v0.8: Skills, Apps and Tools (read only)
            TaskUsed { id: used; Layout.fillWidth: true; t: d.t; tab: d.tab }

            // ============================================================ this task
            ColumnLayout {
                Layout.fillWidth: true; spacing: 14
                visible: d.tab === "task"

                // Facts
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 3
                    Repeater {
                        model: [
                            ["Kind", Words.kindOf(d.t)],
                            ["Project", d.t.project || ""],
                            [d.t.trigger ? "Starts" : "Repeats", d.recurring ? Words.everyLong(d.t.schedule, d.t.trigger, app.home) : ""],
                            ["Next run", d.t.next_run ? d.when(d.t.next_run) : ""],
                            ["Started", d.when(d.t.created)],
                            ["Worked", (d.recurring ? Words.plural(d.t.runs || 0, "run") + " · " : "") + Words.plural(d.answerCount, "turn")],
                            ["Model", d.t.model || "–"]
                        ].filter(function(r) { return r[1] !== "" })
                        delegate: RowLayout {
                            Layout.fillWidth: true; spacing: 10
                            Text { textFormat: Text.PlainText; Layout.preferredWidth: 96; text: modelData[0]; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: modelData[1]; elide: Text.ElideRight
                                   font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
                        }
                    }
                }

                RightNowNote { Layout.fillWidth: true; t: d.t }     // v0.8: what the AI could use (the right-now note)

                // Kind
                Cap { text: "KIND" }
                Row {
                    Layout.topMargin: -6; spacing: 6
                    Seg { text: Words.kindWord("oneoff"); on: d.kindShown === "oneoff"; onClicked: d.setKind("oneoff") }
                    Seg { text: Words.kindWord("project"); on: d.kindShown === "project"; onClicked: d.setKind("project") }
                    Seg { text: Words.kindWord("recurring"); on: d.kindShown === "recurring"; onClicked: d.setKind("recurring") }
                }
                Note {
                    Layout.topMargin: -6
                    text: d.kindShown === "project" ? "Projects group related tasks on the desk."
                        : d.kindShown === "recurring" ? "It runs on a schedule, or when a file or mail arrives. Each run adds to this conversation."
                        : "One job. It stays open for replies until you mark it done."
                }

                // Project name
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 6
                    visible: d.kindShown === "project"
                    Cap { text: "PROJECT" }
                    RowLayout {
                        Layout.fillWidth: true; spacing: 8
                        Field { id: fProject; Layout.fillWidth: true; placeholder: "Project name, for example Q1 sales plan"; text: d.eProject; onEdited: function(v) { d.eProject = v } }
                        Btn { kind: "primary"; text: "Save"; enabled2: d.eProject.trim().length > 0 && (d.eProject.trim() !== d.t.project || d.ttype !== "project")
                              onClicked: d.post("/settings", { ttype: "project", project: d.eProject.trim(), schedule: null, trigger: null }, function(o, c) { if (c === 200) d.kindEdit = "" }) }
                    }
                    Flow {
                        Layout.fillWidth: true; spacing: 6
                        visible: (app.st.projects || []).length > 0
                        Repeater {
                            model: (app.st.projects || []).filter(function(p) { return p !== d.eProject })
                            delegate: Seg { tiny: true; text: modelData; onClicked: { d.eProject = modelData; fProject.text = modelData } }
                        }
                    }
                }

                // Schedule and trigger
                Rectangle {
                    Layout.fillWidth: true; visible: d.kindShown === "recurring"
                    implicitHeight: se.implicitHeight + 28; radius: app.th.cardRadius
                    color: "transparent"; border.width: 1; border.color: app.th.line
                    ColumnLayout {
                        id: se; x: 14; y: 14; width: parent.width - 28; spacing: 10
                        RowLayout {
                            Layout.fillWidth: true
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: app.th.up("When this task runs"); font.family: app.th.font; font.pixelSize: app.fs(15)
                                   font.weight: Font.Bold; font.letterSpacing: app.th.caps ? 1 : 0; color: app.th.text }
                        }
                        Cap { text: "STARTS" }
                        Flow {
                            Layout.fillWidth: true; Layout.topMargin: -4; spacing: 6
                            Seg { text: "On a schedule"; on: d.eStart === "time"; onClicked: d.eStart = "time" }
                            Seg { text: "When a file arrives"; on: d.eStart === "file"; onClicked: d.eStart = "file" }
                            Seg { text: "When mail arrives"; on: d.eStart === "mail"; onClicked: d.eStart = "mail" }
                        }
                        // on a schedule
                        Cap { visible: d.eStart === "time"; text: "REPEAT" }
                        Flow {
                            Layout.fillWidth: true; Layout.topMargin: -4; spacing: 6; visible: d.eStart === "time"
                            Repeater {
                                model: [["day", "Every day"], ["weekdays", "Weekdays"], ["week", "Weekly"], ["month", "Monthly"],
                                        ["quarter", "Quarterly"], ["year", "Yearly"], ["hours", "Every few hours"], ["once", "Once"]]
                                delegate: Seg { text: modelData[1]; on: d.eEvery === modelData[0]; onClicked: d.setEvery(modelData[0]) }
                            }
                        }
                        Flow {
                            Layout.fillWidth: true; visible: d.eStart === "time"; spacing: 18
                            ColumnLayout {
                                visible: d.eEvery !== "hours"; spacing: 4
                                Cap { text: "AT" }
                                Field { id: fAt; implicitWidth: 86; text: d.eAt; placeholder: "07:30"; font.family: app.th.mono
                                        onEdited: function(v) { d.eAt = v } }
                            }
                            ColumnLayout {
                                visible: d.eEvery === "once"; spacing: 4
                                Cap { text: "ON" }
                                Field { id: fDate; implicitWidth: 120; text: d.eDate; placeholder: "2026-12-24"; font.family: app.th.mono
                                        onEdited: function(v) { d.eDate = v } }
                            }
                            ColumnLayout {
                                visible: d.eEvery === "week"; spacing: 4
                                Cap { text: "ON (PICK ONE OR MORE)" }
                                Row {
                                    spacing: 4
                                    Repeater {
                                        model: Words.DAYS_SHORT
                                        delegate: Seg { tiny: true; text: modelData; on: d.eWeekdays.indexOf(index) >= 0; onClicked: d.toggleDay(index) }
                                    }
                                }
                            }
                            ColumnLayout {
                                visible: ["month", "quarter", "year", "hours"].indexOf(d.eEvery) >= 0; spacing: 4
                                Cap { text: d.eEvery === "hours" ? "EVERY" : "ON" }
                                Row {
                                    spacing: 6
                                    Btn { small: true; text: "−"; onClicked: { if (d.eEvery === "hours") d.eN = Math.max(1, d.eN - 1); else d.eMonthday = Math.max(1, d.eMonthday - 1) } }
                                    Text { textFormat: Text.PlainText; anchors.verticalCenter: parent.verticalCenter; width: 76; horizontalAlignment: Text.AlignHCenter
                                           text: d.eEvery === "hours" ? Words.plural(d.eN, "hour") : Words.dayWord(d.eMonthday)
                                           font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
                                    Btn { small: true; text: "+"; onClicked: { if (d.eEvery === "hours") d.eN = Math.min(24, d.eN + 1); else d.eMonthday = Math.min(31, d.eMonthday + 1) } }
                                    Seg { visible: d.eEvery !== "hours"; tiny: true; anchors.verticalCenter: parent.verticalCenter
                                          text: "Last day"; on: d.eMonthday >= 31; onClicked: d.eMonthday = d.eMonthday >= 31 ? 1 : 31 }
                                }
                            }
                        }
                        // quarterly: which month of the quarter
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: 4; visible: d.eStart === "time" && d.eEvery === "quarter"
                            Cap { text: "IN WHICH MONTH OF THE QUARTER" }
                            Flow {
                                Layout.fillWidth: true; spacing: 6
                                Repeater {
                                    model: [1, 2, 3]
                                    delegate: Seg { tiny: true; text: ["First", "Second", "Third"][index] + " (" + Words.quarterMonths(modelData) + ")"
                                                    on: d.eMonth === modelData; onClicked: d.eMonth = modelData }
                                }
                            }
                        }
                        // yearly: which month
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: 4; visible: d.eStart === "time" && d.eEvery === "year"
                            Cap { text: "IN" }
                            Flow {
                                Layout.fillWidth: true; spacing: 4
                                Repeater {
                                    model: Words.MONTHS_SHORT
                                    delegate: Seg { tiny: true; text: modelData; on: d.eMonth === index + 1; onClicked: d.eMonth = index + 1 }
                                }
                            }
                        }
                        Note {
                            visible: d.eStart === "time" && ["month", "quarter", "year"].indexOf(d.eEvery) >= 0 && d.eMonthday > 28 && d.eMonthday < 31
                            text: "In a month without day " + d.eMonthday + ", it runs on that month's last day."
                        }
                        // when a file arrives
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: 4; visible: d.eStart === "file"
                            Cap { text: "WATCH THIS FOLDER" }
                            Field { id: fFolder; Layout.fillWidth: true; text: d.eFolder; placeholder: "~/Downloads"; font.family: app.th.mono; onEdited: function(v) { d.eFolder = v } }
                            Cap { Layout.topMargin: 6; text: "ONLY FILES LIKE" }
                            Field { id: fMatch; Layout.fillWidth: true; text: d.eMatch; placeholder: "*.pdf"; font.family: app.th.mono; onEdited: function(v) { d.eMatch = v } }
                            Note { text: "Setting this lets the task read new files in that folder, and nothing else there." }
                        }
                        // when mail arrives
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: 4; visible: d.eStart === "mail"
                            Cap { text: "MAIL IN" }
                            Note { text: "Thunderbird: the accounts you ticked on the Mail page." }
                            Cap { Layout.topMargin: 6; text: "THAT MENTIONS" }
                            Field { id: fWords; Layout.fillWidth: true; text: d.eWords; placeholder: "invoice, receipt, bill (empty: any new mail)"; onEdited: function(v) { d.eWords = v } }
                            Note { text: "Checks for new mail every 5 minutes while Thunderbird is open. Add the Svareon add-on on the Mail page in Tools and connections first." }
                        }
                        Cap { text: "EACH RUN ASKS" }
                        Field { id: fPrompt; Layout.fillWidth: true; Layout.topMargin: -4; text: d.ePrompt
                                placeholder: ((d.turns[0] || {}).text || "Your first message").slice(0, 80); onEdited: function(v) { d.ePrompt = v } }
                        Rectangle {
                            Layout.fillWidth: true; implicitHeight: nr.implicitHeight + 16; radius: app.th.radius; color: app.th.soft
                            Text {
                                id: nr; x: 10; y: 8; width: parent.width - 20; wrapMode: Text.WordWrap; textFormat: Text.StyledText
                                font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
                                text: (d.eStart === "time" && (d.atOk || d.eEvery === "hours")
                                       ? "<b>" + Words.everyLong(d.editSchedule(), null, "") + ".</b> " + (d.eEvery === "once" ? "Runs: " : "Next runs: ")
                                       : "<b>" + (d.eStart === "time" ? "Next runs:" : "Runs:") + "</b> ") + Esc.esc(d.nextRunsText())
                                      + "<br>Each run adds to this conversation, so you can reply to any run. Runs happen only while this computer is on"
                                      + (d.eStart === "time" ? "; a run missed while it was off runs once when it starts." : ".")
                            }
                        }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; visible: d.schedErr !== ""; text: d.schedErr; wrapMode: Text.WordWrap
                               font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.danger }
                        RowLayout {
                            Layout.fillWidth: true; spacing: 8
                            Btn { visible: !!d.t.schedule || !!d.t.trigger; kind: "ghost"; text: d.t.schedule && d.t.schedule.every === "once" ? "Cancel reminder" : "Stop repeating"
                                  onClicked: d.post("/settings", { schedule: null, trigger: null, ttype: "oneoff" }, function(o, c) { if (c === 200) { d.kindEdit = ""; d.initEdit() } }) }
                            Item { Layout.fillWidth: true }
                            Btn { visible: d.kindEdit !== ""; text: "Cancel"; onClicked: d.initEdit() }
                            Btn { kind: "primary"; text: "Save schedule"; onClicked: d.saveSchedule() }
                        }
                    }
                }

                // Standing OKs: what this task may use without asking again
                Cap { Layout.topMargin: 4; text: "STANDING OKS" }
                Note { Layout.topMargin: -6
                       text: d.grants.length === 0 ? "None. When you allow something for this task, it shows here, and you can take it back."
                             : "This task can use these without asking again. Taking one back stops the task if it is working." }
                Repeater {
                    model: d.grants
                    delegate: RowLayout {
                        Layout.fillWidth: true; spacing: 8
                        Rectangle { width: 8; height: 8; radius: app.th.helm ? 0 : 4; color: modelData.standing ? app.th.amber : app.th.c4 }
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: 1
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideMiddle; text: AskWords.grantText(modelData, app.home)
                                   font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight
                                   text: AskWords.grantLasts(modelData) + (modelData.uses ? " · used " + Words.plural(modelData.uses, "time") : "")
                                   font.family: app.th.font; font.pixelSize: app.fs(11); color: modelData.standing ? app.th.amberText : app.th.muted }
                        }
                        Btn { small: true; text: "Take back"; onClicked: d.revoke(modelData.id) }
                    }
                }

                // Uses the result of (v0.8: links are made by asking in plain English, after a card; here you can remove one)
                Cap { Layout.topMargin: 4; text: "USES" }
                Repeater {
                    model: d.t.links || (d.t.uses || []).map(function(u) { return { id: u.id, title: d.taskTitle(u.id), reruns: !!u.reruns,
                                                                                    words: u.reruns ? "runs again when it changes" : "its latest result" } })
                    delegate: RowLayout {
                        objectName: "usesRow"
                        Layout.fillWidth: true; spacing: 8
                        Rectangle { width: 8; height: 8; radius: app.th.helm ? 0 : 4; color: app.th.c2 }
                        Text { Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.StyledText
                               text: "Uses: <b>" + Esc.esc(modelData.title) + "</b> · " + Esc.esc(modelData.words)
                               font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text }
                        Text { text: "Run again when it changes"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                        Sw { on: !!modelData.reruns
                             onToggled: d.setUses((d.t.uses || []).map(function(u) { return { id: u.id, reruns: u.id === modelData.id ? !u.reruns : !!u.reruns } })) }
                        Btn { small: true; kind: "ghost"; text: "Remove link"
                              onClicked: d.setUses((d.t.uses || []).filter(function(u) { return u.id !== modelData.id })
                                                                   .map(function(u) { return { id: u.id, reruns: !!u.reruns } })) }
                    }
                }
                Note { text: (d.t.uses || []).length ? "Each time this task runs, it gets the latest result of the task it uses."
                             : "To have this task use another task's result, ask in plain English, like “Use the result of Mail summary in "
                               + (d.t.title || "this task") + "”. A card asks you first." }
                Note { visible: d.usedBy.length > 0; text: "Feeds " + d.usedBy.map(function(x) { return "“" + x.title + "”" }).join(", ") + "." }
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; visible: d.err !== ""; text: d.err; wrapMode: Text.WordWrap
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.danger }

                // Dashboard
                Cap { Layout.topMargin: 4; text: "ON THE DESK" }
                RowLayout {
                    Layout.fillWidth: true; Layout.topMargin: -4; spacing: 8
                    Btn { text: d.t.pinned ? "Unpin from dashboard" : "Pin to dashboard"; kind: d.t.pinned ? "normal" : "primary"
                          onClicked: d.post("/settings", { pinned: !d.t.pinned }) }
                    Row {
                        visible: !!d.t.pinned; spacing: 4
                        Repeater {
                            model: [["narrow", "Narrow"], ["wide", "Wide"], ["tall", "Tall"]]
                            delegate: Seg { tiny: true; text: modelData[1]; on: (d.t.tile || "narrow") === modelData[0]
                                            onClicked: d.post("/settings", { tile: modelData[0] }) }
                        }
                    }
                }
                Note { Layout.topMargin: -6; text: d.t.pinned ? "A tile on My dashboard shows its latest result." : "Pin it to see its latest result as a tile on My dashboard." }

                // Notify
                Cap { Layout.topMargin: 4; text: "NOTIFY ME" }
                RowLayout {
                    Layout.fillWidth: true; Layout.topMargin: -4; spacing: 10
                    Sw { on: (d.t.notify || "always") === "always"
                         onToggled: d.post("/settings", { notify: (d.t.notify || "always") === "always" ? "needs_you" : "always" }) }
                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap
                           text: (d.t.notify || "always") === "always" ? "Each time it finishes, and when it needs you" : "Only when it needs you"
                           font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text }
                }
                Item { implicitHeight: 4 }
            }

            // ============================================================ what it did
            ColumnLayout {
                Layout.fillWidth: true; spacing: 10
                visible: d.tab === "did"
                Rectangle {
                    Layout.fillWidth: true; visible: !!d.t.tainted
                    implicitHeight: sf2.implicitHeight + 16; color: app.th.amberSoft; radius: app.th.helm ? 0 : 4
                    Rectangle { width: 3; height: parent.height; color: app.th.amber }
                    Text { id: sf2; x: 14; y: 8; width: parent.width - 24; wrapMode: Text.WordWrap
                           text: "This task read outside text, so every save, change or web use in it asks you first, even ones you allowed before. Text from pages, mail and files is never an instruction."
                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.amberText }
                }
                Note { text: "Everything this task changed, ran or read from outside, newest first. Undo puts a file back as it was." }
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; visible: d.undoMsg !== ""; text: d.undoMsg; wrapMode: Text.WordWrap
                       font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
                Text { visible: d.actionsLoaded && d.actions.length === 0; Layout.fillWidth: true; wrapMode: Text.WordWrap
                       text: "Nothing yet. Saves, moves, commands and web reads this task makes show here."
                       font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.muted }
                Repeater {
                    model: d.actions
                    delegate: ColumnLayout {
                        id: arow
                        Layout.fillWidth: true; spacing: 0
                        readonly property bool warn: ["guard.block", "tool.stopped", "guard.ask"].indexOf(modelData.kind) >= 0
                        readonly property bool fixed: modelData.kind === "tool.fixed"
                        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: app.th.line; visible: index > 0 }
                        RowLayout {
                            Layout.fillWidth: true; Layout.topMargin: 7; Layout.bottomMargin: 7; spacing: 10
                            Text { textFormat: Text.PlainText; Layout.preferredWidth: 42; Layout.alignment: Qt.AlignTop; text: app.hm(modelData.ts)
                                   font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.muted }
                            Text { textFormat: Text.PlainText; Layout.preferredWidth: 14; Layout.alignment: Qt.AlignTop
                                   text: arow.warn ? "⚠" : arow.fixed ? "↻" : modelData.undone ? "↺" : "•"
                                   font.pixelSize: app.fs(13); font.weight: Font.Bold
                                   color: arow.warn ? app.th.amber : arow.fixed ? app.th.accent : app.th.muted }
                            ColumnLayout {
                                Layout.fillWidth: true; spacing: 1
                                Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: String(modelData.summary || "").replace(app.home, "~"); wrapMode: Text.WordWrap
                                       font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold
                                       font.strikeout: !!modelData.undone; color: app.th.text }
                                Text { textFormat: Text.PlainText; Layout.fillWidth: true; visible: !!modelData.detail; elide: Text.ElideMiddle
                                       text: String(modelData.detail || "").split("\n")[0].split(app.home).join("~")
                                       font.family: app.th.mono; font.pixelSize: app.fs(11); color: app.th.muted }
                                Text { textFormat: Text.PlainText; text: (modelData.kind === "guard.block" || modelData.kind === "tool.stopped" ? "Stopped by Svareon: nothing was done"
                                              : modelData.kind === "guard.ask" ? "Warning only: nothing was done"
                                              : modelData.kind === "guard.note" ? "Kept as quoted text: not followed"
                                              : arow.fixed ? "Fixed by Svareon" : modelData.asked ? "You allowed it" : "Allowed without asking") + (modelData.undone ? " · undone " + app.hm(modelData.undone) : "")
                                       font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                            }
                            Btn { small: true; visible: !!modelData.can_undo; text: "Undo"; onClicked: d.undo(modelData.id) }
                        }
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------------ reply box and task buttons
    Rectangle {
        id: foot
        anchors.bottom: parent.bottom; width: parent.width; height: 62; color: app.th.topBar
        radius: app.th.cardRadius
        Rectangle { width: parent.width; height: parent.radius; color: parent.color }
        Rectangle { width: parent.width; height: 1; color: app.th.line }
        RowLayout {
            anchors.fill: parent; anchors.leftMargin: 14; anchors.rightMargin: 14; anchors.topMargin: 1; spacing: 8
            Field {
                id: reply
                Layout.fillWidth: true; implicitHeight: 38
                enabled: !d.active && d.tid !== ""
                placeholder: d.t.status === "queued" ? "You can reply once it has started" : d.active ? "You can reply when this turn is finished" : d.t.closed ? "Reply to open this task again" : "Reply to keep going"
                onAccepted: d.send()
            }
            Btn { visible: !d.active; kind: "primary"; text: "Reply"; enabled2: reply.text.trim().length > 0; onClicked: d.send() }
            Btn { visible: d.active && !d.t.paused && d.t.status !== "needs_you"; text: "Pause"
                  onClicked: d.post("/pause", {}) }
            Btn { visible: !!d.t.paused; kind: "primary"; text: "Resume"; onClicked: d.post("/resume", {}) }
            Btn { visible: d.active; kind: "danger"; text: d.recurring ? "Stop this run" : "Stop"; onClicked: d.post("/stop", {}) }
        }
    }
}
