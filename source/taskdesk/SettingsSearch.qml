import QtQuick
import QtQuick.Layouts

// Settings, Search and news (v0.7). Where web searches and the daily briefing get their results.
// The AI tries the search services that are on, from the top; when one doesn't work it tries the next, and DuckDuckGo
// is always last. When every one fails, it stops searching for that task and tells you how to fix it.
// GET /api/search, POST /api/search/key {service, key}, /api/search/order {order}, /api/search/server {url},
// /api/search/test {service}, /api/search/clear, /api/news/feeds {op, id, url, name, on}, /api/news/test {url}.
// Keys are typed here by you only: they are kept with the other connector keys, readable only by your account, and the
// page only ever gets their last four characters back. Switching on a service or changing the SearXNG server asks for
// your computer password (the AI can't widen where your searches go).
// v0.8 (route): a service or feed a saved lesson skips says until when (Settings > What the AI learned clears it); each
// feed shows its topic and its last read; news asks read the feeds first. POST /api/news/feeds {op: "topic", id, topic}.
ColumnLayout {
    id: ss
    spacing: 14
    property var d: ({ services: [], order: [], chain: [], feeds: [], saved: 0, last: null })
    property string busy: ""              // "order" | "server" | "key-<id>" | "test-<id>" | "feed..." while the service works
    property var tests: ({})              // service id -> {ok, words}
    property string feedMsg: ""
    property bool feedOk: false
    property string pwWait: ""            // the password box is up for this
    function load() { app.api("GET", "/api/search", null, function(o, code) { if (code === 200 && o && o.services) ss.d = o }) }
    onVisibleChanged: if (visible) load()
    Component.onCompleted: if (visible) load()

    function post(path, body, what, done) {
        ss.busy = what
        if (what === "order" || what === "server") ss.pwWait = what
        app.api("POST", path, body, function(o, code) {
            ss.busy = ""; ss.pwWait = ""
            if (code === 200 && o) { if (o.services) ss.d = o; if (done) done(o) }
            else if (code === 403 && o && o.password) app.say(o.cancelled ? "Not changed: the password box was closed." : (o.error || "Not changed."))
            ss.load()
        })
    }
    function order() { return (ss.d.order || []).slice() }
    function setOn(id, on) {
        var o = ss.order().filter(function(x) { return x !== id })
        if (on) { var ddg = o.indexOf("duckduckgo"); if (ddg >= 0 && id !== "duckduckgo") o.splice(ddg, 0, id); else o.push(id) }
        ss.post("/api/search/order", { order: o }, "order")
    }
    function move(id, by) {
        var o = ss.order(), i = o.indexOf(id), j = i + by
        if (i < 0 || j < 0 || j >= o.length || o[j] === "duckduckgo") return
        o[i] = o[j]; o[j] = id
        ss.post("/api/search/order", { order: o }, "order")
    }
    function test(id) {
        ss.busy = "test-" + id
        app.api("POST", "/api/search/test", { service: id }, function(o, code) {
            ss.busy = ""
            var t = ss.tests; t[id] = (code === 200 && o) ? { ok: !!o.ok, words: o.ok ? "Working: " + o.service + " gave " + o.count + " results for \"" + o.query + "\"."
                                                                                    : (o.error || "It didn't work.") }
                                                          : { ok: false, words: (o && o.error) || "It didn't work." }
            ss.tests = t; ss.testsChanged(); ss.load()
        })
    }
    function feed(body, done) {
        ss.busy = "feed"
        app.api("POST", "/api/news/feeds", body, function(o, code) {
            ss.busy = ""
            if (code === 200 && o && o.feeds) { var x = ss.d; x.feeds = o.feeds; ss.d = x; ss.dChanged(); if (done) done() }
            else { ss.feedOk = false; ss.feedMsg = (o && o.error) || "That didn't work." }
        })
    }
    function testFeed(url) {
        ss.busy = "feed-test"; ss.feedMsg = "Reading the feed…"; ss.feedOk = true
        app.api("POST", "/api/news/test", { url: url }, function(o, code) {
            ss.busy = ""
            ss.feedOk = code === 200 && o && o.ok
            ss.feedMsg = ss.feedOk ? "Working: " + (o.title || "the feed") + " has " + o.count + " stories" + (o.first ? ", the first is \"" + o.first + "\"." : ".")
                                   : ((o && o.error) || "That address didn't give a news feed.")
        })
    }
    function hostOf(u) { var m = String(u || "").match(/^https?:\/\/([^\/:?#]+)/); return m ? m[1] : "" }
    function when(t) { return t ? Qt.formatDateTime(new Date(t * 1000), "d MMM, hh:mm") : "" }
    // snapshot hooks: net-search-test (a test result shown), net-search-feedtest, net-search-pw (the password note)
    function hook(what) {
        if (what === "net-search-test") { var t = ss.tests; t["tavily"] = { ok: true, words: "Working: Tavily gave 8 results for \"weather in Singapore\"." }; ss.tests = t; ss.testsChanged() }
        if (what === "net-search-feedtest") { ss.feedOk = true; ss.feedMsg = "Working: CNA has 20 stories, the first is \"Singapore shares open higher\"." }
        if (what === "net-search-pw") ss.pwWait = "order"
    }

    component Lab: Text { textFormat: Text.PlainText; font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.DemiBold; font.letterSpacing: app.th.caps ? 1.2 : 0.6; color: app.th.muted }
    component Line: Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
    component Sub: Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
    component Tag: Rectangle {
        property string text: ""
        property color ink: app.th.text
        property color fill: app.th.soft
        implicitWidth: tagT.implicitWidth + 14; implicitHeight: 20; radius: app.th.radius; color: fill; border.width: 1; border.color: app.th.line
        Text { textFormat: Text.PlainText; id: tagT; anchors.centerIn: parent; text: app.th.up(parent.text); font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.DemiBold; color: parent.ink }
    }
    component Dot: Rectangle { width: 9; height: 9; radius: 4.5; Layout.alignment: Qt.AlignVCenter }

    // ---- the password box is up
    Rectangle {
        visible: ss.pwWait !== ""
        Layout.fillWidth: true; implicitHeight: pwT.implicitHeight + 20; radius: app.th.radius; color: app.th.amberSoft; border.width: 1; border.color: app.th.amber
        Text { id: pwT; x: 12; y: 10; width: parent.width - 24; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.amberText
               text: "Waiting for the system password box. Type your computer password there. The AI can't see it or press its buttons." }
    }

    // ---- the search services, in the order the AI tries them
    Panel {
        Layout.fillWidth: true; stripe: app.th.c3
        ColumnLayout {
            width: parent.width; spacing: 10
            SectionHead { text: "Web search"; block: app.th.c3 }
            Line { text: (ss.d.chain || []).length ? "The AI tries " + ss.d.chain.join(", then ") + ". If one doesn't work, it tries the next one."
                                                   : "No search service is on, so the AI can't search the web." }
            Sub { text: "Each search still asks you first, and only the search words are sent. DuckDuckGo needs no key but often asks the AI to prove it is a person, so it always comes last. Switching a service on asks for your computer password." }
            Repeater {
                model: ss.d.services || []
                delegate: Rectangle {
                    id: row
                    readonly property var s: modelData
                    readonly property int pos: (ss.d.order || []).indexOf(s.id)
                    readonly property var t: ss.tests[s.id] || null
                    property bool editing: false
                    Layout.fillWidth: true; implicitHeight: rcol.implicitHeight + 20; radius: app.th.radius
                    color: s.on ? app.th.soft : "transparent"; border.width: s.on ? 2 : 1; border.color: s.on ? app.th.primary : app.th.line
                    ColumnLayout {
                        id: rcol; x: 12; y: 10; width: parent.width - 24; spacing: 6
                        RowLayout {
                            Layout.fillWidth: true; spacing: 10
                            Text { textFormat: Text.PlainText; visible: row.s.on; text: String(row.pos + 1); font.family: app.th.mono; font.pixelSize: app.fs(15); font.weight: Font.Bold; color: app.th.text
                                   Layout.preferredWidth: 16 }
                            ColumnLayout {
                                Layout.fillWidth: true; spacing: 2
                                RowLayout { spacing: 8
                                    Text { textFormat: Text.PlainText; text: row.s.name.charAt(0).toUpperCase() + row.s.name.substring(1); font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.Bold; color: app.th.text }
                                    Tag { visible: !!row.s.suggested; text: "Suggested" }
                                    Tag { visible: !!row.s.resting; text: "Resting"; ink: app.th.amberText; fill: app.th.amberSoft } }
                                Sub { text: row.s.note }
                            }
                            Btn { small: true; visible: row.s.on && row.s.id !== "duckduckgo"; text: "Up"; enabled2: ss.busy === "" && row.pos > 0; onClicked: ss.move(row.s.id, -1) }
                            Btn { small: true; visible: row.s.on && row.s.id !== "duckduckgo"; text: "Down"; enabled2: ss.busy === "" && row.pos >= 0 && row.pos < (ss.d.order || []).length - 1
                                  && (ss.d.order || [])[row.pos + 1] !== "duckduckgo"; onClicked: ss.move(row.s.id, 1) }
                            Switch2 { on: row.s.on; enabled2: ss.busy === ""; onToggled: ss.setOn(row.s.id, !row.s.on); Layout.alignment: Qt.AlignVCenter }
                        }
                        // the key (Tavily, Brave) or the server address (SearXNG)
                        RowLayout {
                            visible: row.s.needs_key || row.s.id === "searxng"
                            Layout.fillWidth: true; spacing: 8
                            Dot { color: row.s.ready ? app.th.good : app.th.amber }
                            Line { Layout.fillWidth: false
                                   text: row.s.id === "searxng" ? (row.s.server ? "Server: " + row.s.server : "No server address yet")
                                                                : row.s.key_hint ? "Key saved (ends " + row.s.key_hint.replace("…", "") + ")" : "No key yet" }
                            Item { Layout.fillWidth: true }
                            Btn { small: true; text: row.editing ? "Cancel" : row.s.ready ? (row.s.id === "searxng" ? "Change address" : "Replace key") : (row.s.id === "searxng" ? "Add address" : "Add key")
                                  onClicked: { row.editing = !row.editing; keyF.value = "" } }
                            Btn { small: true; visible: row.s.ready; text: "Remove"
                                  onClicked: row.s.id === "searxng" ? ss.post("/api/search/server", { url: "" }, "server") : ss.post("/api/search/key", { service: row.s.id, key: "" }, "key-" + row.s.id) }
                            Btn { small: true; visible: row.s.ready; text: ss.busy === "test-" + row.s.id ? "Testing…" : "Test"; enabled2: ss.busy === ""; onClicked: ss.test(row.s.id) }
                        }
                        RowLayout {
                            visible: row.editing
                            Layout.fillWidth: true; spacing: 8
                            Field { id: keyF; Layout.fillWidth: true; echoMode: row.s.id === "searxng" ? TextInput.Normal : TextInput.Password
                                    placeholder: row.s.id === "searxng" ? "https://search.example.org" : "Paste your " + row.s.name + " API key" }
                            Btn { small: true; kind: "primary"; text: "Save"; enabled2: ss.busy === "" && keyF.value.trim().length > 3
                                  onClicked: {
                                      if (row.s.id === "searxng") ss.post("/api/search/server", { url: keyF.value.trim() }, "server", function() { row.editing = false })
                                      else ss.post("/api/search/key", { service: row.s.id, key: keyF.value.trim() }, "key-" + row.s.id, function() { row.editing = false })
                                      keyF.value = ""
                                  } }
                        }
                        Sub { visible: row.editing && row.s.needs_key
                              text: "You get the key from the " + row.s.name + " website after a free sign-up. It is kept on this computer, readable only by your account. The AI never sees it." }
                        RowLayout {
                            visible: !!row.t || !!row.s.resting
                            Layout.fillWidth: true; spacing: 8
                            Dot { color: row.t && row.t.ok ? app.th.good : app.th.amber }
                            Line { text: row.t ? row.t.words : String(row.s.resting || "").indexOf("Skipped ") === 0
                                         ? row.s.resting + " Clear the lesson in What the AI learned to try it again now."
                                         : "Resting after a problem: " + (row.s.resting || "") + " The AI skips it for a while and tries the next one." }
                        }
                    }
                }
            }
        }
    }

    GridLayout {
        Layout.fillWidth: true; columns: width > 900 ? 2 : 1; columnSpacing: 14; rowSpacing: 14
        // ---- what happens when search is blocked, and the saved results
        Panel {
            Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; stripe: app.th.c4
            ColumnLayout {
                width: parent.width; spacing: 8
                SectionHead { text: "When search is blocked"; block: app.th.c4 }
                Line { text: "If every service on the list fails, the AI stops searching for that task after the first block, instead of trying again and again. It finishes with what it has and tells you what to fix here." }
                Lab { visible: !!ss.d.last; text: app.th.up("Last search") }
                RowLayout {
                    visible: !!ss.d.last
                    Layout.fillWidth: true; spacing: 8
                    Dot { color: ss.d.last && ss.d.last.ok ? app.th.good : app.th.amber }
                    Line { text: !ss.d.last ? "" : ss.d.last.ok ? "Worked with " + ss.d.last.engine + ", " + ss.when(ss.d.last.t) + "."
                                                                : "Didn't work, " + ss.when(ss.d.last.t) + ": " + (ss.d.last.tried || []).map(function(x) { return x.name + " (" + x.error + ")" }).join("; ") }
                }
                Lab { text: app.th.up("Saved results") }
                Line { text: (ss.d.saved || 0) === 0 ? "None yet. The same search within an hour uses the saved results, so nothing is sent again."
                                                     : (ss.d.saved === 1 ? "1 search" : ss.d.saved + " searches") + " saved for up to an hour. The same search uses them, so nothing is sent again. Changing these settings clears them." }
                Btn { small: true; visible: (ss.d.saved || 0) > 0; text: "Clear saved results"; enabled2: ss.busy === ""; onClicked: ss.post("/api/search/clear", {}, "clear") }
            }
        }
        // ---- news feeds for the briefing
        Panel {
            Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; stripe: app.th.c2
            ColumnLayout {
                width: parent.width; spacing: 8
                SectionHead { text: "News feeds"; block: app.th.c2 }
                Sub { text: "News asks and the morning briefing read the feeds that are on first; the AI searches the web only when they have nothing on it. A feed's topic lets a \"tech news\" ask read just the Technology feeds. No key and no account. Headlines are checked for hidden orders to the AI like any web page." }
                Repeater {
                    model: ss.d.feeds || []
                    delegate: ColumnLayout {
                        id: fr
                        readonly property var f: modelData
                        property bool editing: false
                        Layout.fillWidth: true; spacing: 4
                        RowLayout {
                            Layout.fillWidth: true; spacing: 10
                            ColumnLayout { Layout.fillWidth: true; spacing: 0
                                Line { text: fr.f.name; font.weight: Font.DemiBold }
                                Sub { text: "Topic: " + (fr.f.topic || "any news") + " · " + ss.hostOf(fr.f.url) }
                                RowLayout { visible: !!fr.f.health || !!fr.f.resting; spacing: 6; Layout.fillWidth: true
                                    Dot { color: fr.f.resting || (fr.f.health && !fr.f.health.ok) ? app.th.amber : app.th.good; Layout.alignment: Qt.AlignTop; Layout.topMargin: 4 }
                                    Sub { text: fr.f.resting ? fr.f.resting
                                                : !fr.f.health ? "" : fr.f.health.ok ? "Read at " + fr.f.health.last + ": " + fr.f.health.items + " stories"
                                                : "Didn't work at " + fr.f.health.last + ": " + fr.f.health.error } } }
                            Btn { small: true; text: fr.editing ? "Cancel" : "Topic"; enabled2: ss.busy === ""; onClicked: { fr.editing = !fr.editing; topicF.value = fr.f.topic || "" } }
                            Btn { small: true; visible: !!fr.f.mine; text: "Remove"; enabled2: ss.busy === ""; onClicked: ss.feed({ op: "remove", id: fr.f.id }) }
                            Switch2 { on: !!fr.f.on; enabled2: ss.busy === ""; onToggled: ss.feed({ op: "toggle", id: fr.f.id, on: !fr.f.on }); Layout.alignment: Qt.AlignVCenter }
                        }
                        RowLayout {
                            visible: fr.editing
                            Layout.fillWidth: true; spacing: 8
                            Field { id: topicF; Layout.fillWidth: true; placeholder: "Topic, like Technology or Singapore (empty: any news)" }
                            Btn { small: true; kind: "primary"; text: "Save"; enabled2: ss.busy === ""
                                  onClicked: ss.feed({ op: "topic", id: fr.f.id, topic: topicF.value.trim() }, function() { fr.editing = false }) }
                        }
                    }
                }
                Sub { visible: !(ss.d.feeds || []).some(function(f) { return f.on }); color: app.th.amberText; text: "No feed is on, so the briefing has no news." }
                Lab { text: app.th.up("Add a feed") }
                RowLayout { Layout.fillWidth: true; spacing: 8
                    Field { id: feedName; Layout.fillWidth: true; placeholder: "Name (optional)" }
                    Field { id: feedTopic; Layout.fillWidth: true; placeholder: "Topic (optional), like Technology" } }
                RowLayout {
                    Layout.fillWidth: true; spacing: 8
                    Field { id: feedUrl; Layout.fillWidth: true; placeholder: "RSS or Atom address, like https://example.org/feed.xml"; onEdited: ss.feedMsg = "" }
                    Btn { small: true; text: "Test"; enabled2: ss.busy === "" && feedUrl.value.indexOf("http") === 0; onClicked: ss.testFeed(feedUrl.value.trim()) }
                    Btn { small: true; kind: "primary"; text: "Add"; enabled2: ss.busy === "" && feedUrl.value.indexOf("http") === 0
                          onClicked: ss.feed({ op: "add", url: feedUrl.value.trim(), name: feedName.value.trim(), topic: feedTopic.value.trim() }, function() { ss.feedOk = true; ss.feedMsg = "Added. It is on."; feedUrl.value = ""; feedName.value = ""; feedTopic.value = "" }) }
                }
                RowLayout {
                    visible: ss.feedMsg !== ""
                    Layout.fillWidth: true; spacing: 8
                    Dot { color: ss.feedOk ? app.th.good : app.th.amber }
                    Line { text: ss.feedMsg }
                }
                Btn { small: true; text: "Put back the suggested feeds"; enabled2: ss.busy === ""; onClicked: ss.feed({ op: "defaults" }) }
            }
        }
    }
}
