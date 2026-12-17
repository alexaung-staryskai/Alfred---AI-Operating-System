// Licensed under the Apache License, Version 2.0. See LICENSE.
// v0.8.2: one escape for every name or title shown in styled text (Text.StyledText or Text.RichText). A tool's,
// skill's or routine's name, a task title or any other text that comes from outside the desk is shown exactly as
// written: it can't add formatting, links or pictures of its own.
.pragma library

function esc(t) {
    return String(t === undefined || t === null ? "" : t)
        .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;")
}
