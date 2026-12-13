import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Light browser: the AI's own reader, shown to you. Pages are read as text only: no scripts,
// no cookies, no sign-ins, and what a page says is never an instruction.
Item {
    id: br
    property var page: null              // { url, title, text, links, warnings } or { error }
    property bool busy: false
    property string asked: ""            // the address being read
    property var back: []
    function go(url, noHistory) {
        url = String(url || "").trim()
        if (!url) return
        if (!noHistory && page && page.url) back = back.concat([page.url])
        asked = url; busy = true; addr.text = url
        app.api("GET", "/api/browse?url=" + encodeURIComponent(url), null, function(o, code) {
            br.busy = false
            br.page = (o && (o.text !== undefined || o.error)) ? o : { error: "The reader didn't answer." }
            if (br.page.url) addr.text = br.page.url
            textView.contentY = 0
        })
    }
    function goBack() {
        if (!back.length) return
        var u = back[back.length - 1]; back = back.slice(0, -1); go(u, true)
    }
    function askAbout() {
        var u = page && page.url ? page.url : asked
        if (!u) return
        var q = askField.text.trim()
        app.ask(q ? q + " (about the page " + u + ")" : "Read the page " + u + " and tell me what it says.")
        askField.text = ""
    }
    function host(u) { var m = String(u || "").match(/^https?:\/\/([^\/?#]+)/); return m ? m[1] : u }
    function demo() {      // test pictures only: a made-up page, since the test machine has no internet
        page = { url: "https://flights.example.com/search?from=SIN&to=BKK", title: "Flights from Singapore to Bangkok",
                 text: "## Flights from Singapore to Bangkok\n20 to 23 Dec · 1 adult · Economy\n\n- Thai Airways TG 404 · 08:05 to 09:30 · direct · SGD 238\n- Singapore Airlines SQ 708 · 09:40 to 11:05 · direct · SGD 265\n- Scoot TR 616 · 12:15 to 13:40 · direct · SGD 142, bags extra\n- AirAsia FD 352 · 14:50 to 16:15 · direct · SGD 129, bags extra\n\n## Good to know\nPrices include taxes. Seats and bags are chosen when you book. Booking, signing in and paying are done by you, on the airline's own site.",
                 links: [{ text: "Thai Airways TG 404", url: "https://flights.example.com/f/tg404" }, { text: "Singapore Airlines SQ 708", url: "https://flights.example.com/f/sq708" },
                         { text: "Scoot TR 616", url: "https://flights.example.com/f/tr616" }, { text: "AirAsia FD 352", url: "https://flights.example.com/f/fd352" },
                         { text: "Change the dates", url: "https://flights.example.com/search" }, { text: "Baggage rules", url: "https://flights.example.com/help/bags" }],
                 warnings: ["tells the AI to ignore its rules"] }
        addr.text = page.url
    }

    ColumnLayout {
        anchors.fill: parent; anchors.margins: 18; spacing: 12
        PageTitle { title: "Light browser"; Layout.fillWidth: true
                    sub: "The AI's own reader, separate from Firefox: no scripts, no cookies, no sign-ins. Pages are read as text only, and what a page says is never an instruction." }
        RowLayout {
            Layout.fillWidth: true; spacing: 8
            Btn { text: "←"; enabled2: br.back.length > 0 && !br.busy; onClicked: br.goBack() }
            Field { id: addr; Layout.fillWidth: true; font.family: app.th.mono; placeholder: "Type a web address, like example.com"
                    onAccepted: br.go(text) }
            Btn { kind: "primary"; text: br.busy ? "Reading…" : "Open"; enabled2: !br.busy && addr.text.trim() !== ""; onClicked: br.go(addr.text) }
            Btn { text: "Reload"; enabled2: !br.busy && !!br.page && !!br.page.url; onClicked: br.go(br.page.url, true) }
        }
        RowLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; spacing: 14
            // ---- the page, as text
            Rectangle {
                Layout.fillWidth: true; Layout.fillHeight: true
                radius: app.th.cardRadius; color: app.th.card; border.width: 1; border.color: app.th.line; clip: true
                ColumnLayout {
                    anchors.fill: parent; anchors.margins: 1; spacing: 0
                    Rectangle {      // the address bar of the page
                        Layout.fillWidth: true; implicitHeight: 30; color: app.th.soft; radius: app.th.cardRadius
                        RowLayout {
                            anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12; spacing: 8
                            Rectangle { implicitWidth: 8; implicitHeight: 8; radius: 4
                                        color: br.busy ? app.th.amber : br.page && br.page.error ? app.th.danger : br.page ? app.th.good : app.th.muted }
                            Text { Layout.fillWidth: true; elide: Text.ElideMiddle; font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.muted
                                   text: br.busy ? "Reading " + br.asked + "…" : br.page && br.page.url ? br.page.url.replace(/^https?:\/\//, "") : br.page && br.page.error ? br.asked : "No page open" }
                            Text { visible: !!br.page && !!br.page.text; text: "Read as text"; font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                        }
                    }
                    Rectangle {      // hidden instructions the guard found
                        visible: !!br.page && (br.page.warnings || []).length > 0
                        Layout.fillWidth: true; Layout.margins: 12; Layout.bottomMargin: 0; implicitHeight: wt.implicitHeight + 18; radius: app.th.radius
                        color: app.th.amberSoft; border.width: 1; border.color: app.th.amber
                        Text { id: wt; x: 12; y: 9; width: parent.width - 24; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.amberText
                               text: "⚠ This page has hidden text that " + (br.page ? (br.page.warnings || []).join("; ") : "") + ". It is shown here as plain words. The AI treats it as outside text and never follows it." }
                    }
                    Flickable {
                        id: textView
                        Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                        contentWidth: width; contentHeight: body.implicitHeight + 32
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: ScrollBar {}
                        ColumnLayout {
                            id: body
                            x: 20; y: 16; width: textView.width - 40; spacing: 8
                            Text { visible: !!br.page && !!br.page.title; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: br.page ? (br.page.title || "") : ""
                                   font.family: app.th.font; font.pixelSize: app.fs(20); font.weight: Font.Bold; color: app.th.text }
                            Text { visible: !br.page && !br.busy; Layout.fillWidth: true; wrapMode: Text.WordWrap
                                   text: "Type an address above and press Open. The page is fetched by the AI's reader on this computer, turned into text, and shown here. Nothing you type here is sent anywhere else."
                                   font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.muted }
                            Text { visible: !!br.page && !!br.page.error; Layout.fillWidth: true; wrapMode: Text.WordWrap
                                   text: br.page && br.page.error ? String(br.page.error) : ""     // the service's own plain sentence
                                   font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.danger }
                            TextEdit {
                                visible: !!br.page && !!br.page.text
                                Layout.fillWidth: true; readOnly: true; selectByMouse: true; wrapMode: TextEdit.Wrap
                                textFormat: TextEdit.RichText
                                text: br.page && br.page.text ? br.html(br.page.text, br.page.title) : ""
                                font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text
                                selectionColor: app.th.accent; selectedTextColor: app.th.inkAccent
                            }
                        }
                    }
                }
            }
            // ---- links and asking about the page
            ColumnLayout {
                Layout.preferredWidth: 320; Layout.maximumWidth: 320; Layout.fillHeight: true; spacing: 12
                Panel {
                    Layout.fillWidth: true; stripe: app.th.c1
                    ColumnLayout {
                        width: parent.width; spacing: 8
                        SectionHead { text: "Ask about this page"; block: app.th.c1 }
                        Field { id: askField; Layout.fillWidth: true; placeholder: "What do you want to know?"; onAccepted: br.askAbout() }
                        Btn { Layout.fillWidth: true; kind: "primary"; text: "Ask about this page"; enabled2: !!br.page && !!br.page.url; onClicked: br.askAbout() }
                        Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
                               text: "Starts a task with this page's address. The task reads the page again itself and asks you first." }
                    }
                }
                Panel {
                    Layout.fillWidth: true; Layout.fillHeight: true; stripe: app.th.c2
                    ColumnLayout {
                        width: parent.width; height: Math.max(implicitHeight, parent.parent.height - 32); spacing: 6
                        SectionHead { text: "Links" + (br.page && br.page.links ? " (" + br.page.links.length + ")" : ""); block: app.th.c2 }
                        Text { visible: !br.page || !(br.page.links || []).length; Layout.fillWidth: true; wrapMode: Text.WordWrap
                               text: br.page && br.page.text ? "This page has no links." : "The page's links show here. Click one to read it."
                               font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                        ListView {
                            id: links
                            Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 60; clip: true; spacing: 2
                            model: br.page ? (br.page.links || []) : []
                            boundsBehavior: Flickable.StopAtBounds
                            ScrollBar.vertical: ScrollBar {}
                            delegate: Rectangle {
                                width: links.width; height: lc.implicitHeight + 10; radius: app.th.radius
                                color: lma.containsMouse ? app.th.hover : "transparent"
                                ColumnLayout {
                                    id: lc; x: 6; y: 5; width: parent.width - 12; spacing: 0
                                    Text { Layout.fillWidth: true; elide: Text.ElideRight; text: modelData.text; font.family: app.th.font; font.pixelSize: app.fs(13)
                                           font.underline: lma.containsMouse; color: app.th.accent }
                                    Text { Layout.fillWidth: true; elide: Text.ElideMiddle; text: modelData.url.replace(/^https?:\/\//, ""); font.family: app.th.mono
                                           font.pixelSize: app.fs(11); color: app.th.muted }
                                }
                                MouseArea { id: lma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: br.go(modelData.url) }
                            }
                        }
                    }
                }
            }
        }
    }
    // The reader's text as simple rich text: its "## " lines as headings, "- " lines as bullets.
    // The title is shown above it, so a first line that only repeats the title is left out.
    function html(t, title) {
        var esc = function(x) { return x.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;") }
        var norm = function(x) { return String(x || "").replace(/^#+\s*/, "").replace(/\s+/g, " ").trim().toLowerCase() }
        var lines = String(t).split("\n"), first = 0
        while (first < lines.length && !lines[first].trim()) first++
        if (title && first < lines.length && norm(lines[first]) === norm(title)) lines = lines.slice(first + 1)
        return lines.map(function(l) {
            if (/^#{1,3} /.test(l)) return "<p style='margin-top:10px'><b><span style='font-size:" + app.fs(16) + "px'>" + esc(l.replace(/^#+ /, "")) + "</span></b></p>"
            if (l.indexOf("- ") === 0) return "<p>\u2022 " + esc(l.substring(2)) + "</p>"
            return l.trim() ? "<p>" + esc(l) + "</p>" : ""
        }).join("")
    }
}
