import QtQuick

// The Deck's drawn wallpapers: Calm (the default before v0.7, now one choice beside the photos), Plain,
// Horizon, Soft dots and Grid, in the colours of the current theme. Also the background behind a photo
// while it loads. Licensed under the Apache License, Version 2.0. See LICENSE.
Canvas {
    id: wc
    property string kind: "calm"
    property url picture: ""
    property string key: kind + "|" + app.themeName + "|" + width + "x" + height
    onKeyChanged: requestPaint()
    onPaint: {
        var c = getContext("2d"), w = width, h = height, dark = app.th.dark, hud = app.th.hud, aurora = app.th.aurora, g
        c.clearRect(0, 0, w, h)
        var bg = String(app.th.bg)
        function calm() {
            g = c.createLinearGradient(0, 0, w * 0.4, h)
            if (aurora) {       // v0.7 Aurora: midnight blue, a teal glow at the top right and a gold one bottom left
                g.addColorStop(0, "#0A2444"); g.addColorStop(1, "#051528")
                c.fillStyle = g; c.fillRect(0, 0, w, h)
                var ra = Math.max(w, h) * 0.85
                g = c.createRadialGradient(w * 0.8, 0, 0, w * 0.8, 0, ra)
                g.addColorStop(0, "rgba(0,191,165,0.16)"); g.addColorStop(0.62, "rgba(0,0,0,0)")
                c.fillStyle = g; c.fillRect(0, 0, w, h)
                g = c.createRadialGradient(w * 0.06, h * 1.04, 0, w * 0.06, h * 1.04, ra * 0.8)
                g.addColorStop(0, "rgba(212,175,55,0.08)"); g.addColorStop(0.62, "rgba(0,0,0,0)")
                c.fillStyle = g; c.fillRect(0, 0, w, h)
                return
            }
            if (hud) { g.addColorStop(0, "#081420"); g.addColorStop(1, "#03060a") }
            else if (dark) { g.addColorStop(0, "#13100d"); g.addColorStop(1, "#050404") }
            else { g.addColorStop(0, "#f0ede7"); g.addColorStop(1, "#e1dbd0") }
            c.fillStyle = g; c.fillRect(0, 0, w, h)
            var r = Math.max(w, h) * 0.75
            g = c.createRadialGradient(w * 0.82, h * 0.02, 0, w * 0.82, h * 0.02, r)
            g.addColorStop(0, hud ? "rgba(51,214,255,0.10)" : dark ? "rgba(212,168,75,0.10)" : "rgba(255,255,255,0.8)"); g.addColorStop(0.62, "rgba(0,0,0,0)")
            c.fillStyle = g; c.fillRect(0, 0, w, h)
            g = c.createRadialGradient(w * 0.07, h * 1.04, 0, w * 0.07, h * 1.04, r * 0.85)
            g.addColorStop(0, hud ? "rgba(51,120,255,0.08)" : dark ? "rgba(232,160,72,0.05)" : "rgba(190,178,160,0.32)"); g.addColorStop(0.62, "rgba(0,0,0,0)")
            c.fillStyle = g; c.fillRect(0, 0, w, h)
        }
        if (kind === "plain") { c.fillStyle = bg; c.fillRect(0, 0, w, h) }
        else if (kind === "horizon") {
            g = c.createLinearGradient(0, 0, 0, h)
            if (dark) { g.addColorStop(0, bg); g.addColorStop(1, hud ? "#0a1a2a" : aurora ? "#0D2747" : "#1a140e") } else { g.addColorStop(0, "#e6eaee"); g.addColorStop(1, "#efece6") }
            c.fillStyle = g; c.fillRect(0, 0, w, h)
            c.save(); c.translate(w / 2, h); c.scale(1.5, 0.55)
            g = c.createRadialGradient(0, 0, 0, 0, 0, w / 2 * 1.0)
            g.addColorStop(0, hud ? "rgba(51,160,255,0.22)" : aurora ? "rgba(0,191,165,0.20)" : dark ? "rgba(212,140,60,0.20)" : "#d8cdbb"); g.addColorStop(0.62, "rgba(0,0,0,0)")
            c.fillStyle = g; c.fillRect(-w, -h * 2, w * 2, h * 2); c.restore()
        } else if (kind === "dots") {
            calm()
            c.fillStyle = dark ? "rgba(255,255,255,0.07)" : "rgba(31,29,26,0.09)"
            var s = Math.max(10, 26 * w / 1280)
            for (var y = s / 2; y < h; y += s) for (var x = s / 2; x < w; x += s) { c.beginPath(); c.arc(x, y, Math.max(0.6, 1.3 * w / 1280), 0, Math.PI * 2); c.fill() }
        } else if (kind === "grid") {
            c.fillStyle = bg; c.fillRect(0, 0, w, h)
            c.strokeStyle = dark ? "rgba(255,255,255,0.06)" : "rgba(31,29,26,0.07)"; c.lineWidth = 1
            var gs = Math.max(8, 32 * w / 1280)
            c.beginPath()
            for (var gx = 0.5; gx < w; gx += gs) { c.moveTo(gx, 0); c.lineTo(gx, h) }
            for (var gy = 0.5; gy < h; gy += gs) { c.moveTo(0, gy); c.lineTo(w, gy) }
            c.stroke()
        } else calm()
    }
}
