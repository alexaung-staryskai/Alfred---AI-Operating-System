import QtQuick
import QtQuick.Layouts

// Settings › You › Home place (v0.8, BR-2): the city and country that weather and briefings use when an ask names
// no place. Picked from an offline list (the time-zone cities), suggested from this computer's time zone; a city
// that isn't listed can be typed with its country picked from the list. With no home place, a weather ask that
// names no place asks you which place instead of guessing. Only you can set it.
// GET /api/you/place, GET /api/you/places?q=, POST /api/you/place {place: {city, cc} | null}.
// Licensed under the Apache License, Version 2.0.
Panel {
    id: hp
    property var place: null
    property var suggest: null
    property var countries: []
    property var found: []
    property bool editing: false
    property bool other: false
    property string otherCc: ""
    property string msg: ""
    stripe: app.th.c4
    function load() {
        app.api("GET", "/api/you/place", null, function(o, code) {
            if (code === 200 && o) { hp.place = o.place; hp.suggest = o.suggest; hp.countries = o.countries || [] }
        })
    }
    function search(q) { app.api("GET", "/api/you/places?q=" + encodeURIComponent(q), null, function(o, code) { if (code === 200 && o) hp.found = o.places || [] }) }
    function set(p) {
        hp.msg = ""
        app.api("POST", "/api/you/place", { place: p }, function(o, code) {
            if (code === 200 && o) { hp.place = o.place; hp.editing = false; hp.other = false; app.refresh() }
            else hp.msg = (o && o.error) || "Not saved."
        })
    }
    function words(p) { return !p ? "" : p.city === p.country ? p.city : p.city + ", " + p.country }
    onVisibleChanged: if (visible) load()
    Component.onCompleted: if (visible) load()

    ColumnLayout {
        width: parent.width; spacing: 8
        SectionHead { text: "Home place"; block: app.th.c4 }
        Text { Layout.fillWidth: true; wrapMode: Text.WordWrap
               text: "Weather and briefings use it when you don't name a place. Without it, the AI asks you which place instead of guessing."
               font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
        RowLayout {
            Layout.fillWidth: true; spacing: 8
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: hp.place ? hp.words(hp.place) : "Not set"
                   font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.DemiBold; color: hp.place ? app.th.text : app.th.muted }
            Btn { small: true; text: hp.editing ? "Close" : hp.place ? "Change" : "Choose…"; onClicked: { hp.editing = !hp.editing; if (hp.editing) hp.search("") } }
            Btn { small: true; kind: "ghost"; visible: !!hp.place && !hp.editing; text: "Clear"; onClicked: hp.set(null) }
        }
        RowLayout {
            Layout.fillWidth: true; spacing: 8; visible: !hp.place && !!hp.suggest && !hp.editing
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap
                   text: hp.suggest ? "Suggested: " + hp.words(hp.suggest) + " (" + hp.suggest.why.replace(/\.$/, "").toLowerCase() + ")" : ""
                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
            Btn { small: true; kind: "primary"; text: "Use it"; onClicked: hp.set({ city: hp.suggest.city, cc: hp.suggest.cc }) }
        }
        ColumnLayout {
            Layout.fillWidth: true; spacing: 6; visible: hp.editing
            Field { id: q; Layout.fillWidth: true; placeholder: "Find a city or country"; onEdited: hp.search(v) }
            Rectangle {
                Layout.fillWidth: true; implicitHeight: Math.min(lst.implicitHeight, 190) + 8; radius: app.th.radius
                color: app.th.card; border.width: 1; border.color: app.th.line; clip: true
                Flickable {
                    anchors.fill: parent; anchors.margins: 4; contentHeight: lst.implicitHeight; clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    Column {
                        id: lst; width: parent.width
                        Repeater {
                            model: hp.found
                            delegate: Rectangle {
                                width: lst.width; height: 32; radius: app.th.radius
                                color: pm.containsMouse ? app.th.hover : "transparent"
                                Text { textFormat: Text.PlainText; x: 10; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 20; elide: Text.ElideRight
                                       text: modelData.city + " · " + modelData.country; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                                MouseArea { id: pm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                            onClicked: hp.set({ city: modelData.city, cc: modelData.cc }) }
                            }
                        }
                    }
                }
            }
            Btn { small: true; kind: "ghost"; text: hp.other ? "Back to the list" : "My city isn't listed…"; onClicked: hp.other = !hp.other }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 6; visible: hp.other
                Field { id: oc; Layout.fillWidth: true; placeholder: "City or town"; maximumLength: 60 }
                Field { id: cq; Layout.fillWidth: true; placeholder: "Country (type to find it)" }
                Flow {
                    Layout.fillWidth: true; spacing: 6
                    Repeater {
                        model: cq.text.length < 2 ? [] : hp.countries.filter(function(c) { return c.name.toLowerCase().indexOf(cq.text.toLowerCase()) >= 0 }).slice(0, 8)
                        Btn { small: true; text: (hp.otherCc === modelData.cc ? "✓ " : "") + modelData.name
                              kind: hp.otherCc === modelData.cc ? "primary" : "normal"; onClicked: hp.otherCc = modelData.cc }
                    }
                }
                Btn { small: true; kind: "primary"; text: "Save"; enabled2: oc.text.trim() !== "" && hp.otherCc !== ""
                      onClicked: hp.set({ city: oc.text.trim(), cc: hp.otherCc }) }
            }
        }
        Text { textFormat: Text.PlainText; Layout.fillWidth: true; visible: hp.msg !== ""; wrapMode: Text.WordWrap; text: hp.msg
               font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.danger }
    }
}
