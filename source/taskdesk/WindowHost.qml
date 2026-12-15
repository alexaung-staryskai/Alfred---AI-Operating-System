// Licensed under the Apache License, Version 2.0. See LICENSE.
// v0.8: the desk's own top-level windows: one per open task (TaskWindow.qml) and one per file in the Markdown editor
// (EditorWindow.qml). Opening a task that already has a window brings that window to the front. Files to open come from
// the service's queue (xdg-open, the Memory app, the Home ring, the AI's open_in_editor after its card), each once.
import QtQuick
import QtQml
import QtQuick.Window

Item {
    id: host
    ListModel { id: taskModel }     // {tid, tab}
    ListModel { id: edModel }       // {key, path, by, task}
    property int edSeen: 0
    property int edKey: 0
    readonly property int taskCount: taskModel.count
    readonly property int editorCount: edModel.count

    function findTask(id) { for (var i = 0; i < taskInst.count; i++) { var w = taskInst.objectAt(i); if (w && w.taskId === id) return w } return null }
    function openTask(id, tab) {
        if (!id) return null
        var w = findTask(id)
        if (w) {
            if (tab) w.details.tab = tab
            if (w.visibility === Window.Minimized) w.showNormal()
            w.raise(); w.requestActivate()
            focusOwn(w.title)
            return w
        }
        taskModel.append({ tid: id, tab: tab || "" })
        return null
    }
    // labwc may not let a program raise its own window; the compositor's list does it (openapps.py)
    function focusOwn(title) {
        var ws = app.wins || []
        for (var i = 0; i < ws.length; i++) if (ws[i].title === title && ws[i].app) { app.api("POST", "/api/windows", { app: ws[i].app, title: title, action: "focus" }); return }
    }
    function dropTask(id) {
        Qt.callLater(function() { for (var i = 0; i < taskModel.count; i++) if (taskModel.get(i).tid === id) { taskModel.remove(i); return } })
    }
    function lastTask() { return taskInst.count ? taskInst.objectAt(taskInst.count - 1) : null }
    function lastEditor() { return edInst.count ? edInst.objectAt(edInst.count - 1) : null }
    function findEditor(path) { for (var i = 0; i < edInst.count; i++) { var w = edInst.objectAt(i); if (w && path && w.editor.path === path) return w } return null }
    function openEditor(e) {
        var w = findEditor(e.path)
        if (w) { if (w.visibility === Window.Minimized) w.showNormal(); w.raise(); w.requestActivate(); focusOwn(w.title); return }
        host.edKey++
        edModel.append({ key: host.edKey, path: e.path || "", by: e.by || "you", task: e.task || "" })
    }
    function dropEditor(key) {
        Qt.callLater(function() { for (var i = 0; i < edModel.count; i++) if (edModel.get(i).key === key) { edModel.remove(i); return } })
    }
    // The queue in the state: each request opens once
    readonly property var queue: ((app.st.editor || {}).queue) || []
    onQueueChanged: {
        for (var i = 0; i < queue.length; i++) if (queue[i].seq > edSeen) { edSeen = queue[i].seq; openEditor(queue[i]) }
    }
    // Your own opens (Memory, the Home ring, New page) go through the service too, so they are logged the same way,
    // and the window opens straight away.
    function requestEditor(body) {
        app.api("POST", "/api/editor/open", body, function(o, code) {
            if (code !== 200 || !o) return
            if (o.seq > edSeen) { edSeen = o.seq; openEditor(o) }
        })
    }

    Instantiator {
        id: taskInst
        model: taskModel
        delegate: TaskWindow {
            taskId: model.tid
            Component.onCompleted: if (model.tab) details.tab = model.tab
            onGone: function(id) { host.dropTask(id) }
        }
    }
    Instantiator {
        id: edInst
        model: edModel
        delegate: EditorWindow {
            key: model.key; path: model.path; by: model.by; taskId: model.task
            onGone: function(k) { host.dropEditor(k) }
        }
    }
}
