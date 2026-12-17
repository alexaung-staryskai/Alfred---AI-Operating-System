// Licensed under the Apache License, Version 2.0. See LICENSE.
// v0.8.2: an answer, drawn as Markdown through the shared card text filter (mdsafe.js), or as plain text in the
// plain style. The format and the text change in a set order, so the answer is never read as Markdown without the
// filter: going to plain, the format changes first; going to Markdown, the filtered text comes first.
import QtQuick
import "mdsafe.js" as MdSafe

TextEdit {
    id: sa
    property string src: ""
    readonly property bool plainStyle: app.st.style === "plain"
    readonly property string linkColor: String(app.th.dark ? app.th.primary : app.th.accent)
    readOnly: true; selectByMouse: true
    textFormat: TextEdit.PlainText
    wrapMode: Text.Wrap

    function show() {
        var s = String(src || "").trim()
        if (plainStyle) {
            sa.textFormat = TextEdit.PlainText
            sa.text = s
        } else {
            sa.text = MdSafe.safe(s, linkColor)
            sa.textFormat = TextEdit.MarkdownText
        }
    }
    onSrcChanged: show()
    onPlainStyleChanged: show()
    onLinkColorChanged: show()
    Component.onCompleted: show()
}
