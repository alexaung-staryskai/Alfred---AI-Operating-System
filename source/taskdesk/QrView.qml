import QtQuick

// Draws a pairing QR code. The service sends it as a small SVG (qr_svg); the desk has no SVG
// image plugin, so the rects and paths are read here and painted on a Canvas. A plain matrix
// (qr: ["1010...", ...] or [[1,0,...], ...]) works too.
Canvas {
    id: qv
    property string svg: ""
    property var matrix: null
    readonly property var parsed: {
        var out = { w: 0, h: 0, items: [] }
        if (matrix && matrix.length) {
            out.w = out.h = matrix.length
            for (var r = 0; r < matrix.length; r++) {
                var row = matrix[r]
                for (var c = 0; c < row.length; c++) {
                    var on = typeof row === "string" ? row.charAt(c) === "1" : !!row[c]
                    if (on) out.items.push({ k: "rect", x: c, y: r, w: 1, h: 1, dark: true })
                }
            }
            return out
        }
        var s = svg || ""
        if (!s) return out
        var vb = /viewBox\s*=\s*["']\s*([-\d.]+)[ ,]+([-\d.]+)[ ,]+([-\d.]+)[ ,]+([-\d.]+)/.exec(s)
        if (vb) { out.x0 = +vb[1]; out.y0 = +vb[2]; out.w = +vb[3]; out.h = +vb[4] }
        else {
            var wm = /<svg[^>]*\swidth\s*=\s*["']([\d.]+)/.exec(s), hm = /<svg[^>]*\sheight\s*=\s*["']([\d.]+)/.exec(s)
            out.x0 = 0; out.y0 = 0; out.w = wm ? +wm[1] : 0; out.h = hm ? +hm[1] : 0
        }
        function attr(tag, n) { var m = new RegExp("\\s" + n + "\\s*=\\s*[\"']([^\"']*)[\"']").exec(tag); return m ? m[1] : "" }
        function dark(tag) {
            var f = attr(tag, "fill"), st = attr(tag, "style"), m = /fill\s*:\s*([^;]+)/.exec(st)
            if (m) f = m[1].trim()
            if (f === "none") return null
            f = f.toLowerCase()
            return !(f === "#fff" || f === "#ffffff" || f === "white" || f === "rgb(255,255,255)")
        }
        var re = /<(rect|path)\b[^>]*>/g, t
        while ((t = re.exec(s)) !== null) {
            var tag = t[0], d = dark(tag)
            if (d === null) continue
            if (t[1] === "rect") out.items.push({ k: "rect", x: +attr(tag, "x") || 0, y: +attr(tag, "y") || 0, w: +attr(tag, "width") || 0, h: +attr(tag, "height") || 0, dark: d })
            else { var p = attr(tag, "d"); if (p) out.items.push({ k: "path", d: p, dark: d }) }
        }
        return out
    }
    readonly property bool ok: parsed.w > 0 && parsed.items.length > 0
    onParsedChanged: requestPaint()
    onWidthChanged: requestPaint()
    onPaint: {
        var c = getContext("2d")
        c.reset()
        c.fillStyle = "#ffffff"; c.fillRect(0, 0, width, height)
        if (!ok) return
        var pad = 6, sc = Math.min((width - pad * 2) / parsed.w, (height - pad * 2) / parsed.h)
        c.save()
        c.translate(pad + ((width - pad * 2) - parsed.w * sc) / 2, pad + ((height - pad * 2) - parsed.h * sc) / 2)
        c.scale(sc, sc)
        c.translate(-(parsed.x0 || 0), -(parsed.y0 || 0))
        for (var i = 0; i < parsed.items.length; i++) {
            var it = parsed.items[i]
            c.fillStyle = it.dark ? "#000000" : "#ffffff"
            if (it.k === "rect") c.fillRect(it.x, it.y, it.w, it.h)
            else { c.beginPath(); c.path = it.d; c.fill() }
        }
        c.restore()
    }
}
