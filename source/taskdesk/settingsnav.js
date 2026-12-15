// Svareon v0.8: the Settings list, in groups (build step 3i). The menu keeps Home, Calendar, Files, Memory and All apps
// plus one Settings row; Models, Skills, Routines, Tools and connections, the Safety pages and Themes live here.
// Licensed under the Apache License, Version 2.0.
//
// Each row: [target, name, locked, words the menu search also matches].
//   target "settings/<tab>" opens that tab of SettingsPage.qml; any other target is a page name in main.qml.
//   locked: only you can change it, and saving asks for your computer password (a lock is drawn on the row).
// A row whose page main.qml doesn't have (app.pages) is left out, so a row can be listed before its page lands.
//
// HOOK for other v0.8 workers: to add a page, append ONE row to its group's list below, e.g.
//     ["settings/learned", "What the AI learned", false, "learned lessons habits memory"],
// and add the page itself to main.qml's `pages` list and its page container, as any page. Nothing else is needed:
// SettingsNav.qml draws it, the menu search finds it ("Settings › AI"), and a click opens it beside this list.
.pragma library

var GROUPS = [
    ["You", [["settings/you", "Prompt and profile", true, "system prompt profile name role about me"]]],
    ["AI", [["settings/ai", "AI and models", true, "model cloud gpu threads draft"],
            ["models", "Model library", false, "models download qwen library"],
            ["skills", "Skills", false, "skill new skill"],
            ["routines", "Routines", false, "schedule repeat every daily weekly reminders jobs"],
            ["tools", "Tools and connections", false, "connectors mcp gmail google microsoft zoom thunderbird git github gitlab"],
            ["settings/search", "Search and news", false, "web search searxng brave tavily news briefing"],
            ["settings/voice", "AI vision and voice", false, "voice speech ocr screen reading pictures vision"],
            ["settings/learned", "What the AI learned", false, "learned lessons habits memory"]]],
    ["Safety", [["safety", "Safety", true, "safety overview stop blocked today guard"],
                ["actions", "Action log", false, "undo audit what happened seal"],
                ["access", "Access and permissions", false, "permissions grants allowed"],
                ["apps", "Apps inventory", false, "inventory sbom installed remove kernel libraries"],
                ["settings/commands", "Terminal commands", true, "command rules allow block sandbox"],
                ["settings/terminal", "Terminal", true, "terminal ai help plain english f1 ai fix recorder secrets"],
                ["settings/policies", "Policies", true, "policy rules prompts data"],
                ["settings/privacy", "Privacy", true, "privacy history keep delete"]]],
    ["Look", [["settings/appearance", "Appearance and themes", false, "theme themes default hud helm aurora wallpaper colours dark light text size motion"],
              ["settings/display", "Display", false, "screen scale resolution time zone"],
              ["settings/home", "Home", false, "home circle ring close finished tasks"]]],
    ["System", [["settings/network", "Network", false, "wifi wi-fi internet wireless wired"],
                ["settings/storage", "Storage", false, "disk memory notes finding notes words"],
                ["settings/folders", "Folders", false, "folders paths"],
                ["settings/phone", "Phone", false, "phone app remote"],
                ["settings/telegram", "Telegram", false, "telegram bot"]]]
]

// The pages that belong to Settings (main.qml shows the Settings list beside them).
function pages() {
    var out = ["settings"]
    for (var g = 0; g < GROUPS.length; g++)
        for (var r = 0; r < GROUPS[g][1].length; r++) {
            var t = GROUPS[g][1][r][0]
            if (t.indexOf("settings/") !== 0) out.push(t)
        }
    return out.concat(["mail", "google", "microsoft", "zoom", "git"])     // the connection pages open from Tools and connections
}

// Rows for the menu search: [target, name, where it lives, icon, words]
function searchRows(icons) {
    var out = []
    for (var g = 0; g < GROUPS.length; g++)
        for (var r = 0; r < GROUPS[g][1].length; r++) {
            var row = GROUPS[g][1][r]
            out.push([row[0], row[1], "Settings › " + GROUPS[g][0], (icons && icons[row[0]]) || "gear", row[3] || ""])
        }
    return out
}

// Which group a target is in ("" when none)
function groupOf(target) {
    for (var g = 0; g < GROUPS.length; g++)
        for (var r = 0; r < GROUPS[g][1].length; r++)
            if (GROUPS[g][1][r][0] === target) return GROUPS[g][0]
    return ""
}
