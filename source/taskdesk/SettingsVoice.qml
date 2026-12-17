import QtQuick
import QtQuick.Layouts

// Settings, AI vision and voice (v0.5). Voice and screen reading come as add-ons (the ISO doesn't carry their programs):
// when one is missing, its card says what it brings and gets it. After that come the separate downloads: the speech
// model (pick or download), spoken answers, meeting notes, and the small vision model that describes pictures.
// GET /api/addons, POST /api/addons/install|remove {name}, GET /api/voice/models, POST /api/voice/model {name},
// POST /api/settings {spoken_answers}, POST /api/voice/meeting {action, title}, POST /api/ocr/vision {action}
ColumnLayout {
    id: vc
    spacing: 14
    property var d: ({})
    property var ad: ({})                 // GET /api/addons (state.addons between loads)
    property string busy: ""
    property string confirmRemove: ""
    readonly property var models: Array.isArray(d) ? d : (d.models || [])
    readonly property string cur: (app.st.voice || {}).model || ""
    readonly property bool haveModel: vc.models.some(function(m) { return !!m.have })
    readonly property bool spoken: app.st.spoken_answers !== undefined ? !!app.st.spoken_answers : !!d.spoken_answers
    readonly property var addons: app.st.addons || ad
    function addon(n) { var a = (vc.addons || {})[n]; if (!a && vc.ad) a = vc.ad[n]; return a || null }
    // An older service has no add-ons: then voice and screen reading count as there.
    readonly property bool voiceOn: vc.addon("voice") ? !!vc.addon("voice").installed : (app.st.voice || {}).addon !== false
    readonly property bool ocrOn: vc.addon("ocr") ? !!vc.addon("ocr").installed : (app.st.ocr || {}).addon !== false
    readonly property bool jobRunning: ["voice", "ocr"].some(function(n) { var a = vc.addon(n); return !!a && (a.state === "installing" || a.state === "removing") })
    readonly property var vis: app.st.vision || ({})
    readonly property var visOffer: (vc.d.vision || [])[0] || null
    readonly property var visDl: vc.vis.download || (vc.visOffer ? vc.visOffer.download : null) || null
    function load() {
        app.api("GET", "/api/voice/models", null, function(o, code) { if (code === 200 && o) vc.d = o })
        app.api("GET", "/api/addons", null, function(o, code) { if (code === 200 && o) vc.ad = o })
    }
    function addonDo(name, action) {
        vc.confirmRemove = ""
        app.api("POST", "/api/addons/" + action, { name: name }, function(o, code) {
            if (code === 409 && o && o.error) app.say(o.error)
            else if (code === 404) app.say("Add-ons need a newer Svareon service.")
            vc.load(); app.refresh()
        })
    }
    onVisibleChanged: if (visible) load()
    Timer { interval: vc.jobRunning || (vc.visDl && vc.visDl.state === "downloading") ? 1000 : 4000; running: vc.visible; repeat: true
            onTriggered: { vc.load(); if (vc.jobRunning) app.refresh() } }

    component Lab: Text { textFormat: Text.PlainText; font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.DemiBold; font.letterSpacing: app.th.caps ? 1.2 : 0.6; color: app.th.muted }
    component Line: Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
    component Sub: Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
    component Bar: RowLayout {
        property real pct: 0
        Layout.fillWidth: true; spacing: 8
        Rectangle {
            Layout.fillWidth: true; Layout.preferredHeight: 8; radius: 4; color: app.th.soft
            Rectangle { height: parent.height; radius: 4; color: app.th.primary; width: parent.width * Math.min(100, Math.max(0, parent.parent.pct)) / 100
                        Behavior on width { enabled: app.motion; NumberAnimation { duration: 300 } } }
        }
        Text { textFormat: Text.PlainText; text: Math.round(parent.pct) + "%"; font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.muted }
    }

    // ---- an add-on that isn't on this computer yet: what it brings, its size, and the button that gets it
    component AddonCard: Panel {
        id: ac
        property string name: ""
        property string what: ""           // "Voice" | "Screen reading"
        property string brings: ""
        readonly property var a: vc.addon(name) || ({ parts: [], size_mb: 0, state: "idle" })
        readonly property bool working: a.state === "installing"
        Layout.fillWidth: true; stripe: app.th.amber
        ColumnLayout {
            width: parent.width; spacing: 8
            Lab { text: app.th.up(ac.what + " add-on") }
            Line { font.weight: Font.Bold; font.pixelSize: app.fs(15); text: ac.working ? "Getting " + ac.what.toLowerCase() + "…" : ac.what + " isn't installed" }
            Sub { color: app.th.text; text: ac.brings }
            Sub { visible: (ac.a.parts || []).length > 0; text: "It brings:" }
            Repeater {
                model: ac.a.parts || []
                delegate: Sub { Layout.leftMargin: 6; text: "•  " + modelData }
            }
            Bar { visible: ac.working; pct: ac.a.pct || 0 }
            Sub { visible: ac.working && !!ac.a.line; text: ac.a.line || "" }
            Rectangle {
                visible: ac.a.state === "error" && !!ac.a.error
                Layout.fillWidth: true; implicitHeight: aerr.implicitHeight + 16; radius: app.th.radius; color: app.th.amberSoft
                Text { textFormat: Text.PlainText; id: aerr; x: 10; y: 8; width: parent.width - 20; wrapMode: Text.WordWrap; text: ac.a.error || ""
                       font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.amberText }
            }
            // Voice also needs a speech model: the button says the whole download and gets both in one go.
            readonly property int modelMb: ac.name === "voice" && vc.cur === "" && !vc.haveModel ? (vc.d.recommended_mb || 148) : 0
            Btn { visible: !ac.working; Layout.topMargin: 2; kind: "primary"
                  text: (ac.a.state === "error" ? "Try again" : "Get " + ac.what.toLowerCase())
                        + (ac.a.size_mb ? " (about " + (ac.a.size_mb + parent.modelMb) + " MB" + (parent.modelMb ? " in all" : "") + ")" : "")
                  enabled2: ac.a.can_get !== false && !vc.jobRunning
                  onClicked: {
                      vc.addonDo(ac.name, "install")
                      if (parent.modelMb && vc.d.recommended)
                          app.api("POST", "/api/voice/model", { name: vc.d.recommended }, function() { vc.load() })
                  } }
            Sub { visible: !!parent.modelMb && !!ac.a.size_mb
                  text: "That is " + ac.a.size_mb + " MB for the voice programs and " + parent.modelMb + " MB for the recommended speech model." }
            Sub { visible: ac.working; text: "You can keep working. This takes a few minutes." }
            Sub { visible: ac.a.can_get === false; color: app.th.amberText
                  text: "This computer can't get add-ons: the program that installs them is missing." }
            Sub { visible: !ac.working && vc.jobRunning; text: "Another add-on is being set up. Wait for it to finish." }
            Sub { text: "It downloads from the internet once, then works without it. What you say or what is read stays on this computer." }
        }
    }

    // ---------------------------------------------------------------- add-ons that are missing
    ColumnLayout {
        visible: !vc.voiceOn || !vc.ocrOn
        Layout.fillWidth: true; spacing: 14
        AddonCard { visible: !vc.voiceOn; name: "voice"; what: "Voice"
                    brings: "Speak requests instead of typing, take meeting notes, hear short answers read aloud, and send voice notes from your phone or Telegram." }
        AddonCard { visible: !vc.ocrOn; name: "ocr"; what: "Screen reading"
                    brings: "Read the text on your screen or in a picture, then ask what it means or translate it." }
    }

    // ---------------------------------------------------------------- voice: speech model, answers, meetings
    ColumnLayout {
        visible: vc.voiceOn
        Layout.fillWidth: true; spacing: 14
        Panel {
            Layout.fillWidth: true; stripe: app.th.c1
            ColumnLayout {
                width: parent.width; spacing: 8
                Lab { text: app.th.up("Speech model") }
                Line { font.weight: Font.Bold; text: vc.cur ? "In use: " + vc.cur : "No speech model yet" }
                Sub { text: vc.cur ? "Speak a request with the microphone button beside Go. What you say stays on this computer."
                                   : "Choose one below. It downloads once, then works without the internet." }
                Sub { visible: vc.models.length === 0; text: "The list of speech models isn't available yet." }
                Repeater {
                    model: vc.models
                    delegate: ColumnLayout {
                        Layout.fillWidth: true; spacing: 0
                        readonly property bool inUse: !!modelData.current || (vc.cur !== "" && modelData.name === vc.cur)
                        readonly property bool getting: modelData.pct !== undefined && modelData.pct !== null && modelData.pct < 100
                        Rectangle { visible: index > 0; Layout.fillWidth: true; Layout.preferredHeight: 1; color: app.th.line }
                        RowLayout {
                            Layout.fillWidth: true; Layout.topMargin: 7; Layout.bottomMargin: 7; spacing: 10
                            ColumnLayout { Layout.fillWidth: true; spacing: 0
                                Line { font.weight: Font.DemiBold; text: (modelData.name || "") + (modelData.size ? "  ·  " + modelData.size : "") }
                                Sub { visible: !!modelData.note; text: modelData.note || "" } }
                            Text { visible: parent.parent.inUse; text: "In use"; font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: app.th.good }
                            Text { textFormat: Text.PlainText; visible: !parent.parent.inUse && parent.parent.getting; text: Math.round(modelData.pct || 0) + "%"
                                   font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.muted }
                            Btn { visible: !parent.parent.inUse && !parent.parent.getting; small: true
                                  kind: modelData.have ? "normal" : "primary"; enabled2: vc.busy === ""
                                  text: modelData.have ? "Use" : "Download"
                                  onClicked: { vc.busy = modelData.name
                                      app.api("POST", "/api/voice/model", { name: modelData.id || modelData.name }, function(o, code) {
                                          vc.busy = ""
                                          if (code === 200) app.say(modelData.have ? "Now using " + modelData.name + "." : "Downloading " + modelData.name + "…")
                                          else if (code === 404) app.say("This needs a newer Svareon service.")
                                          vc.load(); app.refresh() }) } }
                        }
                    }
                }
            }
        }
        ColumnLayout {
            Layout.fillWidth: true; spacing: 14
            Panel {
                Layout.fillWidth: true; stripe: app.th.c4
                ColumnLayout {
                    width: parent.width; spacing: 8
                    Lab { text: app.th.up("Answers") }
                    RowLayout {
                        Layout.fillWidth: true; spacing: 12
                        ColumnLayout { Layout.fillWidth: true; spacing: 2
                            Line { font.weight: Font.Bold; text: "Spoken answers" }
                            Sub { text: "Read short answers aloud after a spoken request. Long answers stay on screen." } }
                        Switch2 { Layout.alignment: Qt.AlignTop; on: vc.spoken
                                  onToggled: app.api("POST", "/api/settings", { spoken_answers: !vc.spoken }, function(o, code) { vc.load(); app.refresh() }) }
                    }
                    RowLayout { Layout.fillWidth: true; spacing: 8
                        Btn { text: "Try speaking a request"; enabled2: vc.cur !== "" && !app.frozen; onClicked: app.startListening() }
                        Item { Layout.fillWidth: true } }
                }
            }
            Panel {
                Layout.fillWidth: true; stripe: app.th.c2
                readonly property var meet: (app.st.voice || {}).meeting
                ColumnLayout {
                    width: parent.width; spacing: 8
                    Lab { text: app.th.up("Meeting notes") }
                    Line { text: parent.parent.meet ? "Taking notes of " + (parent.parent.meet.title || "a meeting") + "." : "Record a meeting and get notes and action items. Tell the people in the meeting that you're recording." }
                    RowLayout { Layout.fillWidth: true; spacing: 8
                        Btn { visible: !parent.parent.parent.meet; kind: "primary"; text: "Start meeting notes"; enabled2: vc.cur !== "" && !app.frozen
                              onClicked: app.api("POST", "/api/voice/meeting", { action: "start", title: "Meeting" }, function(o, code) {
                                  if (code === 404) app.say("This needs a newer Svareon service.")
                                  else if (code === 409 && o && o.error) app.say(o.error)
                                  app.refresh() }) }
                        Btn { visible: !!parent.parent.parent.meet; text: "End and save"
                              onClicked: app.api("POST", "/api/voice/meeting", { action: "end" }, function() { app.refresh() }) }
                        Item { Layout.fillWidth: true } }
                    Sub { visible: vc.cur === ""; text: "Needs a speech model first." }
                }
            }
        }
    }

    // ---------------------------------------------------------------- screen reading: describing pictures, add-ons
    ColumnLayout {
        visible: vc.voiceOn || vc.ocrOn
        Layout.fillWidth: true; spacing: 14
        Panel {
            id: visPanel
            visible: vc.ocrOn
            Layout.fillWidth: true; stripe: app.th.c3
            readonly property bool getting: !!vc.visDl && (vc.visDl.state === "downloading" || vc.visDl.state === "starting")
            ColumnLayout {
                width: parent.width; spacing: 8
                readonly property bool ramOff: vc.vis.ram_ok === false && !vc.vis.model
                RowLayout { spacing: 8
                    Lab { text: app.th.up("Seeing pictures (optional, larger)") }
                    Rectangle { visible: parent.parent.ramOff; radius: height / 2; color: app.th.amberSoft
                                implicitWidth: noTxt.implicitWidth + 16; implicitHeight: noTxt.implicitHeight + 6
                                Text { id: noTxt; anchors.centerIn: parent; text: "Not available on this computer"
                                       font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.DemiBold; color: app.th.amberText } } }
                Line { font.weight: Font.Bold
                       text: vc.vis.model ? "In use: " + vc.vis.model : "Text only for now" }
                Sub { text: vc.vis.model ? "When you read the screen, you can ask what a picture or a chart shows. It stays on this computer."
                                         : "A vision model can describe photos, charts and what is on screen, not just read the words. Optional." }
                Sub { visible: parent.ramOff; color: app.th.text
                      text: "This needs 16 GB of memory, and this computer has " + (vc.vis.ram_gb || "less than 16") + " GB of usable memory (some goes to graphics). The picture model runs beside the main AI model, so on "
                            + (vc.vis.ram_gb || "this") + " GB both would slow down. Screen reading still reads text from pictures." }
                Bar { visible: visPanel.getting
                      pct: vc.visDl && vc.visDl.total ? 100 * (vc.visDl.done || 0) / vc.visDl.total : 0 }
                Sub { visible: !!vc.visDl && vc.visDl.state === "error" && !!vc.visDl.error; color: app.th.amberText; text: vc.visDl ? (vc.visDl.error || "") : "" }
                RowLayout { Layout.fillWidth: true; spacing: 8
                    Btn { visible: !vc.vis.model && !visPanel.getting; kind: "primary"; enabled2: vc.vis.ram_ok !== false
                          text: "Get " + (vc.vis.name_offer || (vc.visOffer ? vc.visOffer.name : "the vision model")) + (vc.vis.size_h ? " (" + vc.vis.size_h + ")" : "")
                          onClicked: app.api("POST", "/api/ocr/vision", { action: "get" }, function(o, code) {
                              if (code === 404) app.say("This needs a newer Svareon service."); vc.load(); app.refresh() }) }
                    Btn { visible: visPanel.getting; text: "Cancel"
                          onClicked: app.api("POST", "/api/ocr/vision", { action: "cancel" }, function() { vc.load(); app.refresh() }) }
                    Btn { visible: !!vc.vis.model; text: "Remove"
                          onClicked: app.api("POST", "/api/ocr/vision", { action: "remove" }, function() { vc.load(); app.refresh() }) }
                    Item { Layout.fillWidth: true } }
            }
        }
        Panel {
            Layout.fillWidth: true; stripe: app.th.c5
            ColumnLayout {
                width: parent.width; spacing: 8
                Lab { text: app.th.up("Add-ons on this computer") }
                Repeater {
                    model: [["voice", "Voice"], ["ocr", "Screen reading"]].filter(function(x) { return x[0] === "voice" ? vc.voiceOn : vc.ocrOn })
                    delegate: ColumnLayout {
                        Layout.fillWidth: true; spacing: 6
                        readonly property var a: vc.addon(modelData[0]) || ({})
                        readonly property bool removing: a.state === "removing"
                        Rectangle { visible: index > 0; Layout.fillWidth: true; Layout.preferredHeight: 1; color: app.th.line }
                        RowLayout {
                            Layout.fillWidth: true; spacing: 10
                            ColumnLayout { Layout.fillWidth: true; spacing: 0
                                Line { font.weight: Font.DemiBold; text: modelData[1] + (parent.parent.parent.a.size_mb ? "  ·  about " + parent.parent.parent.a.size_mb + " MB" : "") }
                                Sub { text: parent.parent.parent.removing ? (parent.parent.parent.a.line || "Removing…") : "Installed" } }
                            Btn { visible: !parent.parent.removing && vc.confirmRemove !== modelData[0] && !!vc.addon(modelData[0]); small: true; text: "Remove"
                                  enabled2: !vc.jobRunning; onClicked: vc.confirmRemove = modelData[0] }
                        }
                        Bar { visible: parent.removing; pct: parent.a.pct || 0 }
                        ColumnLayout {
                            visible: vc.confirmRemove === modelData[0]
                            Layout.fillWidth: true; spacing: 6
                            Sub { color: app.th.text
                                  text: modelData[0] === "voice" ? "Remove voice from this computer? Speaking requests and meeting notes stop working until you get it again. Your speech model stays."
                                                                 : "Remove screen reading from this computer? Reading the screen stops working until you get it again." }
                            RowLayout { spacing: 8
                                Btn { small: true; kind: "danger"; text: "Remove " + modelData[1].toLowerCase(); onClicked: vc.addonDo(modelData[0], "remove") }
                                Btn { small: true; text: "Keep it"; onClicked: vc.confirmRemove = "" } }
                        }
                    }
                }
                Sub { text: "Add-ons are programs this computer got after it was set up. Removing one frees its space." }
            }
        }
    }
}
