import QtQuick
import QtQuick.Layouts

// v0.8 links in plain words on the task card: "Uses: Mail summary · its latest result" with Remove link, and
// "Used by: Morning brief". The words come from the service (task.think.uses_words / used_by_words).
// Remove link saves the task's uses without that one (POST /api/tasks/<id>/settings, as the This task tab does).
// Licensed under the Apache License, Version 2.0.
ColumnLayout {
    id: tu
    property var t: ({})
    readonly property var th: t.think || ({})
    readonly property var uses: th.uses_words || []
    readonly property var usedBy: th.used_by_words || []
    visible: uses.length > 0 || usedBy.length > 0
    spacing: 4

    function removeLink(id) {
        var keep = (t.uses || []).filter(function(u) { return u.id !== id }).map(function(u) { return { id: u.id, reruns: !!u.reruns } })
        app.api("POST", "/api/tasks/" + t.id + "/settings", { uses: keep }, function(o, code) {
            if (code !== 200) app.say((o && o.error) || "Couldn't remove the link")
            app.refresh()
        })
    }

    Repeater {
        model: tu.uses
        delegate: RowLayout {
            Layout.fillWidth: true; spacing: 8
            Text { Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.StyledText
                   text: "Uses: <b>" + String(modelData.title).replace(/&/g, "&amp;").replace(/</g, "&lt;") + "</b> · " + modelData.how
                         + (modelData.ready ? "" : " (no result yet)")
                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            Btn { small: true; kind: "ghost"; text: "Remove link"; onClicked: tu.removeLink(modelData.id) }
        }
    }
    Repeater {
        model: tu.usedBy
        delegate: Text {
            Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.StyledText
            text: "Used by: <b>" + String(modelData.title).replace(/&/g, "&amp;").replace(/</g, "&lt;") + "</b> · " + modelData.how
            font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
        }
    }
}
