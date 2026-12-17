import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Models: what's installed, switch on the fly, download Apache-2.0 models.
Item {
    id: mo
    property var d: ({ installed: [], catalogue: [], runtime: {}, ram: "" })
    function load() { app.api("GET", "/api/models", null, function(o) { if (o) mo.d = o }) }
    onVisibleChanged: if (visible) load()
    Timer { interval: 1000; running: mo.visible; repeat: true; onTriggered: mo.load() }
    ScrollView {
        anchors.fill: parent; anchors.margins: 18; clip: true
        contentWidth: availableWidth
        ColumnLayout {
            width: parent.width; spacing: 14
            PageTitle { title: "Models"; sub: "The 0.8B model, when installed, drafts words ahead for the 4B model so answers come faster. Models run on this computer's processor. This computer has " + mo.d.ram + " of memory. Switching reloads the runtime: open tasks carry on from their text, because one model's cache can't be used by another." }
            Panel {
                Layout.fillWidth: true; stripe: app.th.c2
                ColumnLayout {
                    width: parent.width; spacing: 10
                    Label2 { label: "Installed" }
                    Text { visible: mo.d.installed.length === 0; Layout.fillWidth: true; wrapMode: Text.WordWrap
                           text: "No model yet. Download one below, or plug in a USB drive named AIOS-MODELS with model files (ending in .gguf) on it."
                           font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text }
                    Repeater {
                        model: mo.d.installed
                        delegate: RowLayout {
                            Layout.fillWidth: true; spacing: 10
                            ColumnLayout {
                                Layout.fillWidth: true; spacing: 1
                                Text { textFormat: Text.PlainText; text: modelData.name; font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.DemiBold; color: app.th.text }
                                Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight
                                       text: (modelData.kind === "embed" ? "Meaning search · " : modelData.drafting ? "Drafting for the main model · " : "") + modelData.size_h + " · " + modelData.location + (modelData.fits ? "" : " · may not fit in memory")
                                       font.family: app.th.font; font.pixelSize: app.fs(12); color: modelData.fits ? app.th.muted : app.th.amberText }
                            }
                            Text { textFormat: Text.PlainText;
                                visible: modelData.in_use
                                text: modelData.kind === "embed" ? (mo.d.embedder && mo.d.embedder.status === "ready" ? "In use" : (mo.d.embedder ? mo.d.embedder.status : ""))
                                    : mo.d.runtime.status === "ready" ? "In use" : mo.d.runtime.status === "loading" ? "Loading..." : mo.d.runtime.status
                                font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold
                                color: (modelData.kind === "embed" ? (mo.d.embedder && mo.d.embedder.status) : mo.d.runtime.status) === "ready" ? app.th.good : app.th.amberText
                            }
                            Btn { visible: !modelData.in_use; text: modelData.kind === "embed" ? "Use for meaning search" : "Use now"; kind: "primary"; small: true
                                  onClicked: app.api("POST", "/api/models/use", { path: modelData.path }, mo.load) }
                            Btn { visible: modelData.removable && !modelData.in_use; text: "Remove"; kind: "ghost"; small: true
                                  onClicked: app.api("POST", "/api/models/remove", { path: modelData.path }, mo.load) }
                        }
                    }
                    Text { textFormat: Text.PlainText; visible: mo.d.runtime.status === "error"; Layout.fillWidth: true; wrapMode: Text.WordWrap
                           text: mo.d.runtime.error || ""; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.danger }
                }
            }
            Panel {
                Layout.fillWidth: true
                ColumnLayout {
                    width: parent.width; spacing: 12
                    Label2 { label: "Get a model (Apache-2.0 chat models; Apache-2.0 or MIT for search and voice)" }
                    Repeater {
                        model: mo.d.catalogue
                        delegate: ModelOffer { Layout.fillWidth: true; m: modelData; onChanged: mo.load() }
                    }
                    RowLayout {
                        Layout.fillWidth: true; spacing: 8
                        TextField {
                            id: url; Layout.fillWidth: true
                            placeholderText: "Or paste a web link (https) to a model file ending in .gguf"
                            color: app.th.text; placeholderTextColor: app.th.muted
                            font.family: app.th.font; font.pixelSize: app.fs(13)
                            background: Rectangle { radius: app.th.radius; color: app.th.codeBg; border.width: 1; border.color: app.th.line }
                        }
                        Btn { text: "Download"; onClicked: { app.api("POST", "/api/models/download", { url: url.text }, mo.load); url.text = "" } }
                    }
                    Text { Layout.fillWidth: true; wrapMode: Text.WordWrap
                           text: "Downloads come from Hugging Face. On a live USB without a data disk they are kept in memory and lost at shutdown: set up a data disk in Settings first."
                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                }
            }
        }
    }
}
