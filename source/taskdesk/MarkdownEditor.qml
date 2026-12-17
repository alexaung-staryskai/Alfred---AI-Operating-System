// Licensed under the Apache License, Version 2.0. See LICENSE.
// v0.8: Svareon's built-in Markdown editor (Alex's pick, 15 December): edit on the left, the preview on the right, or
// either alone. It opens .md and .txt files from Files and xdg-open (it is the default app for .md), from the Memory app,
// from the Home ring and from a task (the AI's open_in_editor, after its card). The service reads and saves the file
// exactly (line endings, byte-order mark), keeps a recovery copy while you have unsaved edits, and refuses an AI save to
// a file you are still editing. The AI never types here. The preview fetches nothing and runs nothing (mdsafe.js).
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import "mdsafe.js" as MdSafe

Rectangle {
    id: ed
    color: app.th.bg

    property string path: ""            // '' : a new page, not saved yet
    property string by: "you"           // who asked to open it: you | ai
    property string taskId: ""
    readonly property string name: path ? path.substring(path.lastIndexOf("/") + 1) : "Untitled.md"
    readonly property bool isText: /\.txt$/i.test(path)
    property string savedText: ""
    property string eol: "lf"
    property bool bom: false
    property real mtime: 0
    property bool note: false
    property bool loaded: false
    property bool big: false            // over 2 MB: the preview pauses
    property string view: "split"       // edit | split | preview
    property string savedAt: ""
    property string error: ""
    property string bar: ""             // the one note bar: recover | changed | conflict | close | saveas | reloaded
    property var recovery: null
    property string undoText: ""
    property bool closeOk: false
    property bool saving: false
    readonly property bool dirty: loaded && area.text !== savedText
    readonly property int wordCount: MdSafe.words(area.text)
    signal closeNow()

    function home() { return app.home || "/home/aios" }
    function shortPath(p) { return String(p || "").replace(home(), "~") }
    function hhmm(d) { var t = d || new Date(); return ("0" + t.getHours()).slice(-2) + ":" + ("0" + t.getMinutes()).slice(-2) }

    // ---------------------------------------------------------------- the file
    function load(keepUndo) {
        if (!path) { loaded = true; savedText = ""; area.text = ""; return }
        app.api("GET", "/api/editor/file?path=" + encodeURIComponent(path), null, function(o, code) {
            if (code !== 200 || !o) { error = (o && o.error) || "Couldn't open this file."; loaded = false; return }
            error = ""
            if (keepUndo) undoText = area.text
            path = o.path; eol = o.eol === "crlf" ? "crlf" : "lf"; bom = !!o.bom; mtime = o.mtime; note = !!o.note
            big = !!o.preview_paused
            savedText = o.text; area.text = o.text; loaded = true
            if (isText && !keepUndo) view = "edit"
            if (o.recovery && !keepUndo) { recovery = o.recovery; bar = "recover" }
            else if (by === "ai" && !keepUndo) bar = "ai"
            heartbeat()
        })
    }
    function save(force, asPath) {
        var target = asPath || path
        if (!target) { openSaveAs(); return }
        saving = true
        var b = { path: target, text: area.text, eol: eol, bom: bom, mtime: asPath ? 0 : mtime, force: !!force, "new": !!asPath }
        app.api("POST", "/api/editor/save", b, function(o, code) {
            saving = false
            if (code === 409) { bar = "conflict"; return }
            if (code !== 200 || !o) { error = (o && o.error) || "Couldn't save."; return }
            var wasPath = path
            if (asPath && wasPath && wasPath !== o.path) app.api("POST", "/api/editor/state", { path: wasPath, open: false, dirty: false })
            error = ""; path = o.path; mtime = o.mtime; savedText = b.text; savedAt = hhmm()
            if (bar === "conflict" || bar === "saveas" || bar === "changed") bar = ""
            heartbeat()
            if (closeOk) ed.closeNow()
        })
    }
    function heartbeat() {
        if (path) app.api("POST", "/api/editor/state", { path: path, open: true, dirty: dirty })
    }
    function closing() {     // the window is going: the service stops counting this file as open
        if (path) app.api("POST", "/api/editor/state", { path: path, open: false, dirty: false })
    }
    function discardRecovery() { if (path) app.api("POST", "/api/editor/recover", { path: path, clear: true }) }
    onDirtyChanged: heartbeat()
    Timer { interval: 20000; repeat: true; running: !!ed.path && ed.loaded; onTriggered: ed.heartbeat() }
    Timer {     // a recovery copy while there are unsaved edits
        interval: 30000; repeat: true; running: ed.dirty && !!ed.path
        onTriggered: app.api("POST", "/api/editor/recover", { path: ed.path, text: area.text })
    }
    // A change on disk (an AI save you allowed, or another app): reload when you have no unsaved edits, ask otherwise.
    readonly property real diskTime: ((app.st.editor || {}).files || {})[path] || 0
    onDiskTimeChanged: {
        if (!loaded || saving || !path || diskTime <= mtime + 0.001) return
        if (dirty) { bar = "changed"; return }
        load(true); bar = "reloaded"
    }

    // ---------------------------------------------------------------- editing helpers
    function wrapSel(l, r) {
        var s = area.selectionStart, e = area.selectionEnd
        if (s === e) { area.insert(s, l + r); area.cursorPosition = s + l.length; area.forceActiveFocus(); return }
        var t = area.getText(s, e)
        area.remove(s, e); area.insert(s, l + t + r); area.select(s + l.length, s + l.length + t.length); area.forceActiveFocus()
    }
    function lineRange() {
        var txt = area.text, s = area.selectionStart, e = area.selectionEnd
        var a = txt.lastIndexOf("\n", s - 1) + 1
        var b = txt.indexOf("\n", Math.max(e - (e > s && txt.charAt(e - 1) === "\n" ? 1 : 0), s)); if (b < 0) b = txt.length
        return [a, b]
    }
    function prefixLines(pre, re) {
        var r = lineRange(), lines = area.getText(r[0], r[1]).split("\n")
        var all = lines.every(function(l) { return l === "" || re.test(l) })
        var out = lines.map(function(l) { return all ? l.replace(re, "") : (l === "" && lines.length > 1 ? l : pre + l.replace(re, "")) }).join("\n")
        area.remove(r[0], r[1]); area.insert(r[0], out); area.select(r[0], r[0] + out.length); area.forceActiveFocus()
    }
    function heading() {
        var r = lineRange(), l = area.getText(r[0], r[1]).split("\n")[0]
        var m = /^(#{1,6}) /.exec(l), n = m ? m[1].length : 0
        var nl = (n >= 3 ? "" : "#".repeat(n + 1) + " ") + l.replace(/^#{1,6} /, "")
        var end = r[0] + l.length
        area.remove(r[0], end); area.insert(r[0], nl); area.cursorPosition = r[0] + nl.length; area.forceActiveFocus()
    }
    function link() {
        var s = area.selectionStart, e = area.selectionEnd, t = s === e ? "words" : area.getText(s, e)
        area.remove(s, e); area.insert(s, "[" + t + "](https://)")
        area.select(s + t.length + 3, s + t.length + 11); area.forceActiveFocus()
    }
    function code() {
        var t = area.getText(area.selectionStart, area.selectionEnd)
        if (t.indexOf("\n") >= 0) wrapSel("```\n", t.charAt(t.length - 1) === "\n" ? "```\n" : "\n```")
        else wrapSel("`", "`")
    }
    function table() {
        var p = area.cursorPosition, before = p > 0 && area.text.charAt(p - 1) !== "\n" ? "\n\n" : ""
        var t = before + "| Column | Column |\n|--------|--------|\n|        |        |\n"
        area.insert(p, t); area.cursorPosition = p + before.length + 2; area.forceActiveFocus()
    }
    // find and replace
    property string findQ: ""
    property bool findOpen: false
    function findNext(back) {
        var q = findQ.toLowerCase(); if (!q) return false
        var txt = area.text.toLowerCase()
        var i = back ? txt.lastIndexOf(q, area.selectionStart - 1) : txt.indexOf(q, area.selectionEnd)
        if (i < 0) i = back ? txt.lastIndexOf(q) : txt.indexOf(q)
        if (i < 0) { findNote.text = "Not found"; return false }
        area.select(i, i + q.length); findNote.text = ""
        return true
    }
    function replaceOne(w) {
        if (area.selectedText.toLowerCase() === findQ.toLowerCase() && findQ) { var s = area.selectionStart; area.remove(s, area.selectionEnd); area.insert(s, w); area.select(s, s + w.length) }
        findNext(false)
    }
    function replaceAll(w) {
        if (!findQ) return
        var esc = findQ.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), n = 0
        var out = area.text.replace(new RegExp(esc, "gi"), function() { n++; return w })
        if (n) { var c = area.cursorPosition; area.selectAll(); area.remove(0, area.text.length); area.insert(0, out); area.cursorPosition = Math.min(c, out.length) }
        findNote.text = n + (n === 1 ? " replaced" : " replaced")
    }
    // save as
    function openSaveAs() {
        var dir = path ? path.substring(0, path.lastIndexOf("/")) : home() + "/Documents"
        saveAsField.text = dir + "/" + (path ? name.replace(/(\.[^.]*)?$/, " copy$1") : "Untitled.md")
        bar = "saveas"; error = ""
        Qt.callLater(function() { saveAsField.forceActiveFocus(); var n = saveAsField.text.lastIndexOf("/") + 1; saveAsField.select(n, saveAsField.text.lastIndexOf(".") > n ? saveAsField.text.lastIndexOf(".") : saveAsField.text.length) })
    }
    function doSaveAs(force) {
        var p = saveAsField.text.trim()
        if (p.indexOf("~/") === 0) p = home() + p.substring(1)
        if (!/\.(md|markdown|mdown|mkd|txt)$/i.test(p)) p += ".md"
        save(force, p)
    }
    function askClose() { bar = "close" }

    Shortcut { sequence: StandardKey.Save; onActivated: ed.save(false) }
    Shortcut { sequence: "Ctrl+Shift+S"; onActivated: ed.openSaveAs() }
    Shortcut { sequence: StandardKey.Bold; onActivated: ed.wrapSel("**", "**") }
    Shortcut { sequence: StandardKey.Italic; onActivated: ed.wrapSel("*", "*") }
    Shortcut { sequence: "Ctrl+K"; onActivated: ed.link() }
    Shortcut { sequence: StandardKey.Find; onActivated: { ed.findOpen = true; findField.forceActiveFocus(); findField.selectAll() } }
    Shortcut { sequence: "Escape"; enabled: ed.findOpen; onActivated: { ed.findOpen = false; area.forceActiveFocus() } }

    component ToolB: Rectangle {
        id: tb
        property string label: ""
        property string tip: ""
        property bool on: false
        property bool bold: false
        property bool italic: false
        signal hit()
        implicitWidth: Math.max(34, tbl.implicitWidth + 18); implicitHeight: 32
        radius: app.th.radius
        color: on ? app.th.primary : (tbm.containsMouse || activeFocus ? app.th.hover : "transparent")
        border.width: 1; border.color: activeFocus ? app.th.accent : app.th.line
        activeFocusOnTab: true
        Accessible.role: Accessible.Button; Accessible.name: tip || label
        Keys.onReturnPressed: hit(); Keys.onSpacePressed: hit()
        Text { textFormat: Text.PlainText; id: tbl; anchors.centerIn: parent; text: tb.label; font.family: app.th.font; font.pixelSize: app.fs(13)
               font.bold: tb.bold; font.italic: tb.italic; font.weight: tb.bold ? Font.Bold : Font.DemiBold
               color: tb.on ? app.th.inkAccent : app.th.text }
        MouseArea { id: tbm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: tb.hit() }
        ToolTip.visible: tbm.containsMouse && tip !== ""; ToolTip.delay: 600; ToolTip.text: tip
    }

    ColumnLayout {
        anchors.fill: parent; anchors.margins: 12; spacing: 8

        // toolbar
        Flow {
            Layout.fillWidth: true; spacing: 6
            ToolB { label: "B"; bold: true; tip: "Bold (Ctrl+B)"; onHit: ed.wrapSel("**", "**") }
            ToolB { label: "I"; italic: true; tip: "Italic (Ctrl+I)"; onHit: ed.wrapSel("*", "*") }
            ToolB { label: "H"; tip: "Heading: press again for a smaller one"; onHit: ed.heading() }
            ToolB { label: "List"; onHit: ed.prefixLines("- ", /^\s*[-*+] (\[[ xX]\] )?/) }
            ToolB { label: "Checklist"; onHit: ed.prefixLines("- [ ] ", /^\s*[-*+] \[[ xX]\] /) }
            ToolB { label: "Link"; tip: "Link (Ctrl+K)"; onHit: ed.link() }
            ToolB { label: "Code"; onHit: ed.code() }
            ToolB { label: "Table"; onHit: ed.table() }
            Item { width: 12; height: 32 }
            SegPick {
                visible: !ed.isText
                options: [["edit", "Edit"], ["split", "Split"], ["preview", "Preview"]]
                value: ed.view; onPicked: function(v) { ed.view = v }
            }
            Item { width: 12; height: 32 }
            Btn { text: "Find"; onClicked: { ed.findOpen = !ed.findOpen; if (ed.findOpen) findField.forceActiveFocus() } }
            Btn { text: "Save as…"; onClicked: ed.openSaveAs() }
            Btn { text: ed.saving ? "Saving…" : "Save"; kind: "primary"; enabled2: ed.dirty || !ed.path; onClicked: ed.save(false) }
        }

        // find and replace
        RowLayout {
            visible: ed.findOpen; Layout.fillWidth: true; spacing: 6
            Field { id: findField; Layout.preferredWidth: 200; placeholder: "Find"; onEdited: function(v) { ed.findQ = v; ed.findNext(false) }
                    Keys.onReturnPressed: ed.findNext(false) }
            Btn { text: "Next"; small: true; onClicked: ed.findNext(false) }
            Btn { text: "Previous"; small: true; onClicked: ed.findNext(true) }
            Field { id: replField; Layout.preferredWidth: 200; placeholder: "Replace with" }
            Btn { text: "Replace"; small: true; onClicked: ed.replaceOne(replField.text) }
            Btn { text: "Replace all"; small: true; onClicked: ed.replaceAll(replField.text) }
            Text { id: findNote; text: ""; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            Item { Layout.fillWidth: true }
        }

        // one note bar at a time
        Rectangle {
            Layout.fillWidth: true
            visible: ed.bar !== "" || ed.error !== ""
            implicitHeight: barRow.implicitHeight + 16
            radius: app.th.radius
            color: ed.error || ed.bar === "conflict" || ed.bar === "changed" ? app.th.amberSoft : app.th.soft
            border.width: 1; border.color: app.th.line
            RowLayout {
                id: barRow
                anchors.left: parent.left; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                anchors.leftMargin: 12; anchors.rightMargin: 8; spacing: 8
                Text { textFormat: Text.PlainText;
                    Layout.fillWidth: true; wrapMode: Text.WordWrap
                    font.family: app.th.font; font.pixelSize: app.fs(13)
                    color: ed.error || ed.bar === "conflict" || ed.bar === "changed" ? app.th.amberText : app.th.text
                    text: ed.error ? ed.error
                        : ed.bar === "recover" ? "Unsaved changes from " + ed.hhmm(new Date(ed.recovery.t * 1000)) + " were kept when this window closed."
                        : ed.bar === "changed" ? "This file changed on disk, and you have unsaved edits here."
                        : ed.bar === "conflict" ? "This file changed on disk since you opened it. Saving now would replace that change."
                        : ed.bar === "reloaded" ? "Reloaded: this file changed on disk (an AI save you allowed, or another app)."
                        : ed.bar === "close" ? "Save the changes to " + ed.name + " before closing?"
                        : ed.bar === "saveas" ? "Save as"
                        : "Opened for you by a task. The AI can't type here; any change it wants asks you first."
                }
                Field { id: saveAsField; visible: ed.bar === "saveas"; Layout.preferredWidth: Math.min(420, ed.width * 0.5)
                        Keys.onReturnPressed: ed.doSaveAs(false) }
                Btn { visible: ed.bar === "saveas"; text: "Save"; kind: "primary"; small: true; onClicked: ed.doSaveAs(false) }
                Btn { visible: ed.bar === "saveas" && /already there/.test(ed.error); text: "Replace it"; small: true; onClicked: ed.doSaveAs(true) }
                Btn { visible: ed.bar === "recover"; text: "Restore"; kind: "primary"; small: true
                      onClicked: { area.text = ed.recovery.text; ed.bar = "" } }
                Btn { visible: ed.bar === "recover"; text: "Discard"; small: true; onClicked: { ed.discardRecovery(); ed.bar = "" } }
                Btn { visible: ed.bar === "changed" || ed.bar === "conflict"; text: "Load the file"; small: true; onClicked: { ed.load(true); ed.bar = "reloaded" } }
                Btn { visible: ed.bar === "changed"; text: "Keep mine"; small: true; onClicked: ed.bar = "" }
                Btn { visible: ed.bar === "conflict"; text: "Save mine anyway"; small: true; onClicked: ed.save(true) }
                Btn { visible: ed.bar === "reloaded" && ed.undoText !== ""; text: "Undo"; small: true
                      onClicked: { area.text = ed.undoText; ed.undoText = ""; ed.bar = "" } }
                Btn { visible: ed.bar === "close"; text: "Save"; kind: "primary"; small: true; onClicked: { ed.closeOk = true; ed.save(false) } }
                Btn { visible: ed.bar === "close"; text: "Don't save"; small: true; onClicked: { ed.closeOk = true; ed.discardRecovery(); ed.closeNow() } }
                Btn { visible: ed.bar !== "" && ed.bar !== "recover" && ed.bar !== "changed" && ed.bar !== "conflict"; text: ed.bar === "close" ? "Cancel" : "Close"; kind: "ghost"; small: true
                      onClicked: { ed.bar = ""; ed.error = "" } }
            }
        }

        // the page: edit, preview, or both
        RowLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; spacing: 10
            Rectangle {
                visible: ed.view !== "preview" || ed.isText
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredWidth: 1
                radius: app.th.radius; color: app.th.codeBg || app.th.card; border.width: 1; border.color: area.activeFocus ? app.th.accent : app.th.line
                ScrollView {
                    id: sv
                    anchors.fill: parent; anchors.margins: 1
                    clip: true
                    TextArea {
                        id: area
                        wrapMode: TextArea.Wrap
                        selectByMouse: true; persistentSelection: true
                        textFormat: TextEdit.PlainText
                        font.family: app.th.mono; font.pixelSize: app.fs(14)
                        color: app.th.text; selectionColor: app.th.primary; selectedTextColor: app.th.inkAccent
                        placeholderText: ed.loaded ? "Write here. Markdown: # heading, **bold**, - list, - [ ] to do." : ""
                        placeholderTextColor: app.th.muted
                        leftPadding: 12; rightPadding: 12; topPadding: 10; bottomPadding: 10
                        background: null
                        Accessible.name: "Text of " + ed.name
                    }
                }
            }
            Rectangle {
                visible: ed.view !== "edit" && !ed.isText
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredWidth: 1
                radius: app.th.radius; color: app.th.card; border.width: 1; border.color: app.th.line
                Flickable {
                    id: pv
                    anchors.fill: parent; anchors.margins: 14
                    contentHeight: prev.implicitHeight; clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar {}
                    Text {
                        id: prev
                        width: pv.width
                        textFormat: Text.MarkdownText
                        wrapMode: Text.Wrap
                        text: ed.big ? "The preview is paused for files over 2 MB, so typing stays fast. Use Edit."
                                     : MdSafe.safe(previewText.v, String(app.th.dark ? app.th.primary : app.th.accent))
                        font.family: app.th.font; font.pixelSize: app.fs(14)
                        color: app.th.text; linkColor: app.th.accent
                        onLinkActivated: function(link) {
                            if (MdSafe.openable(link)) Qt.openUrlExternally(link)
                            else app.say("Only web links open from the preview.")
                        }
                        MouseArea { anchors.fill: parent; acceptedButtons: Qt.NoButton; cursorShape: prev.hoveredLink ? Qt.PointingHandCursor : Qt.ArrowCursor }
                    }
                }
            }
        }
        // the preview follows the text after a short pause, so long notes type smoothly
        QtObject { id: previewText; property string v: "" }
        Timer { id: pvTimer; interval: 250; onTriggered: previewText.v = area.text }
        Connections { target: area; function onTextChanged() { pvTimer.restart() } }

        // status line
        Text { textFormat: Text.PlainText;
            Layout.fillWidth: true; elide: Text.ElideRight
            font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
            text: [ed.note ? "Memory note" : (ed.path ? ed.shortPath(ed.path) : "New page"),
                   !ed.path ? "Not saved yet" : ed.dirty ? "Not saved" : ed.savedAt ? "Saved " + ed.savedAt : "No changes",
                   ed.wordCount + (ed.wordCount === 1 ? " word" : " words"),
                   ed.eol === "crlf" ? "Windows line endings kept" : "",
                   "Ctrl+S to save"].filter(function(x) { return x !== "" }).join(" · ")
        }
    }
    Component.onCompleted: load(false)
}
