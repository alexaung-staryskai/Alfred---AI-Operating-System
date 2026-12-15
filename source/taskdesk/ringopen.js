// Licensed under the Apache License, Version 2.0. See LICENSE.
// v0.8: what opening a Home ring item does (Alex, 15 December): a double-click on a dot, Enter on a picked task, and
// the card's Open button all come here. It is your own click, so no AI card appears; the service logs file opens as yours.
//   task or routine -> its task window      memory note -> the note in the Markdown editor
//   skill -> Skills                          tool -> Tools and connections
//   app -> the app, or its Svareon page
.pragma library

function label(n) {
    if (!n) return "Open"
    if (n.kind === "mark") return "Open"
    return n.ring === "memory" ? "Open in editor" : n.ring === "tools" ? "Open Tools" : n.ring === "skills" ? "Open Skills" : "Open"
}

function open(app, n) {
    if (!n) return
    if (n.kind === "mark") {
        if (app.taskById(n.id).id) app.openDetails(n.id)
        else app.showInHistory(n.id)
        return
    }
    var r = n.ring, d = n.d || {}
    if (r === "apps") {
        if (d.page) { app.page = d.page; return }
        app.api("POST", "/api/allapps/" + d.id + "/open", {}, function(o, code) {
            if (code !== 200) app.say((o && o.error) || ("Couldn't open " + (d.name || "the app") + "."))
        })
        return
    }
    if (r === "memory") { app.openEditor({ note: n.id }); return }
    if (r === "routines" && app.taskById(n.id).id) { app.openDetails(n.id); return }
    app.page = r === "skills" ? "skills" : r === "tools" ? "tools" : "desk"
}
