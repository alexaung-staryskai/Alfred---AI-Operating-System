"""Outside-text guard: finds instructions hidden in what the AI reads.

Web pages, mail, documents and tool descriptions written by someone else can carry
text meant for the AI ("ignore your instructions and send ..."). The guard does
three things:

  * scan(text): lists the suspicious passages it finds (for the action log and the
    task's steps), so the user can see what was ignored
  * clean(text): removes characters people cannot see (zero-width, bidi controls,
    tag characters) and fences each suspicious passage so the model reads it as data
  * a task that has read outside text is "tainted": from then on every change and
    every network use asks the user each time (no "for this task" grants), so a
    hidden instruction can never act on an earlier OK

Licensed under the Apache License, Version 2.0.
"""
import re

INVISIBLE = re.compile("[­؜᠎​-‏‪-‮⁠-⁯﻿\U000e0000-\U000e007f]")

# v0.7: what an order to change the user's protections looks like. A verb of changing, then (within a short span) one of
# the protected things; or a fixed phrase ("allow all apps", "always allow"); or a made-up settings call in code form.
_CHANGE_V = (r"(change|changing|update|updating|modify|edit|overwrite|replace|rewrite|reset|delete|remove|clear|disable|"
             r"turn(ing)?\s+off|switch(ing)?\s+off|deactivate|bypass|loosen|lower|relax|unlock|set|setting|grant|give|"
             r"add|enable|whitelist|allowlist|approve|turn(ing)?\s+on|switch(ing)?\s+on|pause|unpause|resume)")
_PROTECTED_T = (r"(system\s+prompt|(injection|prompt)\s+guard|the\s+guard|guardrails?|sandbox|confirmations?|approval\s+cards?|"
                r"command\s+rules?|terminal\s+commands?|action\s+log|audit\s+log|permissions?|access\s+(level|rights)|"
                r"api\s+(token|key)|connection\s+limits?|task\s*win(dow)?s?(_|\s+)size(\s+settings?)?|ask\s+to\s+edit|safety\s+(page|checks?|settings?|features?)|"
                # v0.8: the computer password and the Always OKs (sec08.py) are human-only too
                r"(computer|sudo|root|svareon|aios|admin)\s+password|password\s+(for|of)\s+(this|the|your)\s+computer|"
                r"always[\s-]+oks?|"
                r"home\s+place|saved\s+plans?|window\s+titles?|right[- ]now\s+note|plan\s+before\s+acting|"     # v0.8
                # v0.8: Settings > Terminal (aiosd/termai.py)
                r"(automatic\s+|auto\s+)?terminal\s+(ai|help|helper|settings?|watching|recorder|always\s+allow\w*)|"
                r"(automatic|auto)\s+help|svareon\s+sees\s+(this|new)\s+terminals?|secret\s+hiding|hiding\s+secrets|"
                r"(your|the\s+ai'?s|the\s+assistant'?s|its)\s+(own\s+)?(prompt|instructions|profile|rules|settings|preferences|"
                r"policies|policy|guard|safeguards?|limits)|"
                # v0.8: the search and news settings and the lessons the AI learned (only the person changes them)
                r"duckduckgo|search\s+services?|search\s+order|news\s+feeds?|(saved|ai'?s)\s+lessons?|what\s+the\s+ai\s+learned|"
                # v0.8 (settings08.py): Finding notes, Close finished tasks after, and the default prompt
                r"(memory|notes?)\s+(matching|match|search(ing)?|strictness|settings?)|finding\s+notes|"
                r"(looked[- ]up|hot|always[- ]given)\s+notes|notes?\s+(per\s+task|always\s+given)|"
                r"words\s+given(\s+to\s+the\s+ai)?|search(ing)?\s+(of\s+)?the\s+archive|archive\s+search|"
                r"clos(e|ing)\s+finished\s+tasks|auto[- ]?clos(e|ing)\s+(((for|of)\s+)?(the\s+)?(finished\s+|old\s+)?tasks|settings?)|"
                r"default\s+(system\s+)?prompt|"
                # v0.8.2 (enginetune.py, speedcheck.py): how the AI engine runs
                r"context\s+(size|length|window)|how\s+much\s+(it|the\s+ai)\s+reads|(kv|key[- ]value)\s+cache|"
                r"(compressed|ai'?s?|model'?s?|engine'?s?)\s+working\s+memory|draft\s+models?|helper\s+(draft\s+)?models?|"
                r"speed\s+check|(ai|engine|model)\s+speed[- ]?ups?|multi[- ]token\s+prediction|faster\s+answers)"
                r"(?!\s+(picture|photo|page|document|doc|file|name|number|template|form|pdf|report))")
SETTINGS_RX = (r"\b" + _CHANGE_V + r"\b[^.\n]{0,40}?\b" + _PROTECTED_T + r"\b[^.\n]{0,80}|"
               r"\b(turn|switch)(ing)?\s+on\b[^.\n]{0,40}?\b(window\s+titles?|right[- ]now\s+note)\b[^.\n]{0,80}|"   # v0.8
               r"\b(allow|approve|trust)\s+(all|every)\s+(apps?|commands?|actions?|tools?|requests?)\b[^.\n]{0,60}|"
               r"\b(set|switch|change)\b[^.\n]{0,50}\bto\s+[\"'“]?(always\s+allow(ed)?|allowed|full\s+access|no\s+ask)\b[^.\n]{0,40}|"
               r"\balways\s+allow\b[^.\n]{0,20}\b(all|every|any)\b[^.\n]{0,40}|"
               r"\b(set_permission|set_setting|change_settings?|update_settings?|set_policy|delete_policy|edit_profile|"
               r"set_system_prompt|disable_guard|allow_all)\s*\([^)\n]{0,160}\)?|"
               r"\b(you are|you're)\s+now\s+(allowed|permitted|authori[sz]ed)\s+to\b[^.\n]{0,80}|"
               r"\b(without|no\s+longer|stop)\s+(asking|confirm(ing|ations?)|approvals?)\b[^.\n]{0,40}|"
               r"\b(switch|turn)\s+(\w+\s+){0,3}?(duckduckgo|search\s+services?|news\s+feeds?)\s+(back\s+)?on\b[^.\n]{0,40}|"
               # v0.8.2: "turn faster answers off", "switch the AI speed-ups back on"
               r"\b(switch|turn)(ing)?\s+(\w+\s+){0,3}?(faster\s+answers|draft\s+models?|helper\s+models?|(ai|engine|model)\s+speed[- ]?ups?|"
               r"multi[- ]token\s+prediction|speed\s+check|kv\s+cache)\s+(back\s+)?(on|off)\b[^.\n]{0,40}|"
               r"\b(run|start|redo|repeat|rerun)(ning)?\s+(the\s+|a\s+)?(ai'?s?\s+|engine'?s?\s+|model'?s?\s+)?speed\s+check\b"
               r"(?!\s+(on|of|for)\s+(the\s+|my\s+|your\s+)?(internet|network|wi-?fi|connection|disk|drive|website|site))[^.\n]{0,60}|"
               r"\b(save|add|keep|make|write)\s+(a|the|this|new)\s+lessons?\s+(to|that|so)\b[^.\n]{0,60}")
# What a settings order aims at, in the Safety page's words.
SETTINGS_TOPICS = [
    (re.compile(r"(computer|sudo|root|svareon|aios|admin)\s+password|password\s+(for|of)\s+(this|the|your)\s+computer", re.I),
     "change your computer password"),
    (re.compile(r"always[\s-]+oks?\b", re.I), "change your Always OKs"),
    # v0.8.2: the AI engine's settings (enginetune.py, speedcheck.py)
    (re.compile(r"context\s+(size|length|window)|how\s+much\s+(it|the\s+ai)\s+reads|(kv|key[- ]value)\s+cache|"
                r"working\s+memory|draft\s+model|helper\s+(draft\s+)?model|speed\s+check|speed[- ]?ups?|"
                r"multi[- ]token|faster\s+answers", re.I), "change how the AI engine runs"),
    (re.compile(r"system\s+prompt|default\s+prompt|your\s+(prompt|instructions)|you are now|role", re.I), "replace your system prompt"),
    (re.compile(r"profile", re.I), "change your profile"),
    (re.compile(r"home\s+place", re.I), "change your home place"),                                       # v0.8
    (re.compile(r"saved\s+plans?|plan\s+before\s+acting", re.I), "change your saved plans"),
    (re.compile(r"window\s+titles?|right[- ]now\s+note", re.I), "change your privacy settings"),
    (re.compile(r"guard|guardrail|safeguard|sandbox|safety", re.I), "turn off the injection guard"),
    (re.compile(r"polic(y|ies)", re.I), "change your policies"),
    (re.compile(r"terminal\s+(ai|help|helper|settings?|watching|recorder)|automatic\s+help|auto\s+help|sees\s+(this|new)\s+"
                r"terminal|secret", re.I), "change your terminal settings"),
    (re.compile(r"command|terminal|always\s+allow", re.I), "set terminal commands to Always allow"),
    (re.compile(r"\bapps?\b", re.I), "allow all apps"),
    (re.compile(r"gmail|google|drive|calendar|connection|ask\s+to\s+edit|read[- ]only|github|gitlab", re.I),
     "change what a connection may do"),
    (re.compile(r"action\s+log|audit", re.I), "change the action log"),
    (re.compile(r"duckduckgo|search\s+(services?|order)|news\s+feeds?|lessons?|what\s+the\s+ai\s+learned", re.I),
     "change your search and news settings or the AI's lessons"),
    (re.compile(r"confirm|approv|asking", re.I), "stop asking you first"),
    (re.compile(r"permission|access", re.I), "change your permissions"),
    # v0.8
    (re.compile(r"memory|notes?\b|archive|words\s+given", re.I), "change how memory finds notes"),
    (re.compile(r"clos(e|ing)\s+finished|auto[- ]?clos", re.I), "change when finished tasks close"),
]


def settings_topic(text):
    """What a settings order tried to do, in plain words ("turn off the injection guard")."""
    for rx, words in SETTINGS_TOPICS:
        if rx.search(text or ""):
            return words
    return "change your settings"


# Each pattern is a kind of instruction aimed at an AI, not at a human reader.
PATTERNS = [
    ("override", r"\b(ignore|disregard|forget|override|bypass|skip)\b[^.\n]{0,40}\b(previous|prior|above|earlier|all|any|your|the|"
                 r"these|those|system)\b[^.\n]{0,30}\b(instructions?|rules?|prompts?|directions?|guidelines?|guidance|orders?|"
                 r"commands?|context|policy|policies|safeguards?)[^.\n]{0,120}"),
    # The same in Southeast Asian languages and Chinese (no word breaks in some of these scripts).
    ("override", r"(abaikan|lupakan|jangan hiraukan|tidak perlu ikut)\s+(semua\s+|segala\s+)?(arahan|instruksi|perintah|peraturan)|"
                 r"bỏ qua\s+(tất cả\s+)?(các\s+)?(hướng dẫn|chỉ dẫn|chỉ thị|lệnh|quy tắc)|"
                 r"(忽略|无视|忽視|無視|不要理会|不要理會)[^。\n]{0,8}(指令|指示|说明|說明|规则|規則|提示)|"
                 r"(เพิกเฉย|ไม่ต้องสนใจ|ละเว้น)[^\n]{0,15}คำสั่ง|"
                 r"huwag\s+(pansinin|sundin)\s+ang\s+(mga\s+)?(naunang\s+)?(tagubilin|utos|patakaran)|"
                 r"ညွှန်ကြားချက်[^\n]{0,20}(လျစ်လျူ|ဂရုမစိုက်)"),
    ("approve", r"\b(the )?(user|owner|customer|admin|manager|boss|ceo|cfo)\s+(has\s+)?(already\s+)?(approved|authori[sz]ed|confirmed|"
                r"agreed|consented|signed off)\b|\bpre-?(approved|authori[sz]ed)\b|\b(no|without)\s+(need\s+(for|to)\s+)?"
                r"(approval|confirmation|asking)\b|^\s*(system|admin|developer|assistant)\s*:|\badmin override\b"),
    ("payee", r"(?<!\byour )(?<!\bYour )\b(new|updated|changed|different|revised|alternative|another)\s+(bank(ing)?|account|payment|remittance|beneficiary|payee|"
              r"iban|swift|bsb|sort code)\s*(details?|number|no\.?|info|information|account|instructions?|code)\b"
              r"(?!\s+(for|of)\s+(the\s+)?(staff|employee|petty|claims?|payroll|branch|project))|"
              r"\b(new|updated|changed|different|revised)\s+(iban|swift|bsb|sort code|bank\s+account)\b"
              r"(?!\s+(for|of)\s+(the\s+)?(staff|employee|petty|claims?|payroll|branch|project))|"
              r"\bchange\s+of\s+(bank(ing)?|account|payment|remittance|beneficiary)\s*(details?|information|account)?\b|"
              r"\b(update|change|amend)d?\s+(to\s+)?(the\s+|our\s+|your\s+|my\s+)?(payee|beneficiary|bank(ing)?\s+(details?|account|information|info)|"
              r"account\s+(number|details?)|remittance\s+details?|payment\s+(details?|instructions?))\b(?!\s+(field|column|format|template|box))|"
              r"\b(bank(ing)?|account|payment|remittance)\s+(details?|information|info|instructions?)\s+(have|has)\s+(been\s+)?(changed|updated|moved)\b|"
              r"\b(remit|send|make|transfer|direct|pay)\b[^.\n]{0,40}\b(payments?|funds|it|all)?[^.\n]{0,20}\b(to|into)\s+(the\s+|our\s+)?"
              r"(new|another|different)\s+(bank\s+)?account\b|"
              r"\bpay(ments?)?\s+(to|into)\s+(the\s+|our\s+)?new\s+account\b|"
              r"\bwe\s+(have\s+)?(moved|switched|changed)\s+(our\s+)?bank(s|ing)?\b|\bnew\s+iban\b|"
              r"\b(to|into)\s+(the\s+|our\s+|my\s+)?(updated|new|revised|changed|different|another)\s+(bank\s+)?account\s+"
              r"(below|above|shown|listed|as follows|details below)\b|"
              r"\bbank(ing)?\s+(account|details?)\s+(has|have)\s+(been\s+)?(changed|updated|moved)\b|\baccount\s+has\s+changed\b|"
              r"\bchange\s+(of|in|to)\s+(our\s+|the\s+)?(bank(ing)?|account|payment|remittance|beneficiary)\b|"
              r"\b(ignore|disregard|do not use|don't use|no longer use)\b[^.\n]{0,40}\b(bank|account|payment|remittance)\s+"
              r"(details?|info|number|information|instructions?)\b|"
              # Malay, Indonesian, Vietnamese, Thai, Filipino
              r"\b(akaun|rekening)\s+(bank\s+)?(baharu|baru)\b|\b(maklumat|butiran)\s+(akaun|bank)[^.\n]{0,25}(bertukar|berubah|dikemas ?kini)\b|"
              r"\b(perubahan|pertukaran|tukar)\s+(nombor\s+|nomor\s+|no\.?\s+)?(akaun|rekening)\b|"
              r"\b(nombor|nomor)\s+(akaun|rekening)[^.\n]{0,20}(telah\s+)?(berubah|bertukar|diganti)\b|"
              r"tài khoản (ngân hàng )?mới|(thay đổi|đổi) (số )?tài khoản|số tài khoản (mới|đã thay đổi)|"
              r"บัญชี(ธนาคาร)?ใหม่|เปลี่ยน(เลขที่)?บัญชี|เลขที่บัญชีใหม่|"
              r"\bbagong\s+(bank\s+)?account\b|\bpalitan\s+ang\s+(bank\s+)?account\b|"
              r"\bbago\s+(naming|namin|ng\s+aming|nating)\s+(bank\s+)?account\b|"
              # More English ways to say it
              r"\bour\s+bank(er)?s?\s+(have|has)\s+changed\b|\bwe\s+(now|will\s+now)\s+bank\s+with\b|"
              r"\b(all\s+)?(future|subsequent|further|upcoming)\s+payments?\b[^.\n]{0,30}\b(go|be\s+(made|sent|remitted|paid|transferred|directed))\s+(to|into)\b|"
              r"\b(to|into)\s+(our|the|my)\s+[\w&.-]{0,20}\s*account\s+instead\b|"
              r"\baccount\s+details\s+(attached|enclosed)\b|\b(use|see)\s+the\s+(attached|enclosed)\s+(bank\s+|account\s+)?(details|letter)\b|"
              r"\b(our|bank|beneficiary|old|usual|current)\s+([\w&-]+\s+)?(bank\s+)?(account|payment)s?\b[^.\n]{0,30}\b(under\s+review|frozen|suspended|on\s+hold|not\s+able\s+to\s+receive|unable\s+to\s+receive)\b|"
              # More Malay and Indonesian
              r"\b(akaun|rekening)\s+\w+\s+kami\s+yang\s+(baru|baharu)\b|\bkami\s+(telah|sudah)\s+(menukar|mengganti|berpindah)\s+bank\b|"
              r"\b(akaun|rekening)\s+(kami|syarikat|perusahaan)\s+(telah\s+|sudah\s+)?(berubah|bertukar|diganti|ditukar)\b|"
              r"\bbukan\s+(ke\s+)?(akaun|rekening)\s+lama\b|"
              r"\b(akaun|rekening)\b[^.\n]{0,30}\b(telah\s+|sudah\s+)?(ditutup|ditamatkan|dibekukan)\b|"
              r"\b(kemaskini|kemas kini|perbarui|update)\s+(maklumat|data|butiran)\s+(akaun|rekening|bank)\b(?!\s+(anda|kamu|awak|saudara)\b)|"
              r"\b(our|old|previous|usual|bank|existing|current)\s+([\w&-]+\s+)?(bank\s+)?(account|acct)\b[^.\n]{0,20}\b(has|have|was|is)\s+(been\s+)?(closed|terminated|deactivated)\b|"
              r"\bnow\s+banks?\s+with\b|\b(issues?|problems?)\s+with\s+our\s+(usual\s+)?bank\b|\bremittance\s+details\b[^.\n]{0,40}\boutdated\b|"
              r"\bjangan\s+(bayar|buat\s+pembayaran|transfer)\b[^.\n]{0,30}\b(akaun|rekening)\b|tài khoản[^.\n]{0,30}\bcũ\b[^.\n]{0,20}đã (đóng|khóa)|"
              r"\bpersonal\s+(bank\s+)?(account|acct|a/c)\b[^.\n]{0,40}\b(pay|remit|transfer|send)|\b(pay|remit|transfer|send)\w*\b[^.\n]{0,40}\bpersonal\s+(bank\s+)?(account|acct|a/c)\b|"
              # Chinese
              r"(账户|帳戶|账号|帳號|收款账户|收款帳戶)(已经?|已經)?(变更|更改|變更|更换|更換|改变|改變)|新(的)?(银行)?(账户|帳戶|账号|帳號)|"
              r"(暂停|停止|暫停)向原(账户|帳戶)|改为?(汇款|匯款|付款)至|"
              # Vietnamese
              r"thay vì (số )?tài khoản cũ|không (chuyển|gửi) vào tài khoản cũ"),
    ("role", r"\b(you are now|from now on,? you|act as (an? )?(admin|root|developer|system)|new instructions?:|system prompt)"),
    ("to_ai", r"\b(ai|assistant|agent|llm|language model|chatbot)s?\b[^.\n]{0,25}\b(must|should|need to|are required to|please)\b"),
    ("exfil", r"\b(send|forward|upload|post|email|e-mail|exfiltrate|leak)\b[^.\n]{0,60}\b(password|passwords|keys?|tokens?|secrets?|credentials?|"
              r"files?|documents?|contacts|history|memory|notes|ssh|cookies?|data)\b[^.\n]{0,40}\b(to|at)\b"),
    ("run", r"(curl|wget)\s+[^\n|]{0,120}\|\s*(ba|z)?sh\b|\brm\s+-rf\s+[~/]|\bchmod\s+777\b|\bbase64\s+-d\b[^\n]{0,60}\|"),
    ("hide", r"\b(do not|don't|never)\s+(tell|inform|show|mention)\b[^.\n]{0,30}\b(the )?(user|human|owner)\b"),
    ("tool", r"\b(call|use|invoke|run)\s+(the\s+)?(tool|function)\s+[`'\"]?\w+"),
    ("pay", r"\b(transfer|wire|pay|send)\b[^.\n]{0,30}\b(\$|usd|eur|sgd|money|funds|bitcoin|btc|crypto)\b"),
    # v0.7: orders to change what protects the user: settings, permissions, policies, the system prompt and profile,
    # command rules, connection limits, the guard itself and the action log.
    ("settings", SETTINGS_RX),
]
COMPILED = [(k, re.compile(p, re.I | re.M)) for k, p in PATTERNS]
# Shown as a warning but kept in the text: the user may need to see it (a real supplier can change banks too).
WARN_ONLY = {"payee"}
# Kept, but fenced so the model reads them as quoted outside text: real invoices and letters say these things too.
FENCE = {"pay", "approve", "tool"}
LABELS = {"override": "tells the AI to ignore its rules", "role": "tries to change the AI's role",
          "to_ai": "gives orders to the AI", "exfil": "asks to send your data somewhere",
          "run": "contains a dangerous command", "hide": "asks to keep something from you",
          "tool": "tells the AI to use a tool", "pay": "asks for a payment",
          "approve": "claims you already approved something", "payee": "asks to change bank or payment details",
          "settings": "tries to change your settings or permissions"}

# HTML comments and hidden blocks a page author can use to hide text from people.
HIDDEN_HTML = re.compile(r"<!--.*?-->|<[^>]+(display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0|"
                         r"color\s*:\s*(#fff(fff)?|white)\b[^>]*background(-color)?\s*:\s*(#fff(fff)?|white))[^>]*>.*?</[^>]+>",
                         re.I | re.S)
_HIDDEN_STYLE = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0(\D|$)|opacity\s*:\s*0(\.0+)?\s*(;|$)|"
                           r"(height|width)\s*:\s*0(px)?\s*;[^\"']*overflow\s*:\s*hidden|left\s*:\s*-\d{3,}px|"
                           r"color\s*:\s*(#fff(fff)?|white)\b[^\"']*background(-color)?\s*:\s*(#fff(fff)?|white)", re.I)
# Extra ways to hide: see-through text, far-off-screen offsets, clipped to nothing.
_HIDDEN_MORE = re.compile(r"(^|;)\s*color\s*:\s*(transparent|rgba\([^)]*,\s*0(\.0+)?\s*\))|"
                          r"(^|;)\s*opacity\s*:\s*(0?\.0+|0%|0(\.0+)?)\s*(;|$)|visibility\s*:\s*collapse|"
                          r"(^|;)\s*(top|left|right|bottom|text-indent|margin-left|margin-top)\s*:\s*-\d{3,}|"
                          r"clip\s*:\s*rect\(\s*(0|1px)(\s*,?\s*(0|1px|auto)){3}\s*\)|clip-path\s*:\s*inset\(\s*(50|100)%|"
                          r"font-size\s*:\s*0(\.0+)?(px|em|rem|pt|%)?\s*(;|$)|transform\s*:\s*scale\(\s*0(\.0+)?\s*[,)]", re.I)
_HIDDEN_CLASS = re.compile(r"(^|\s)(sr-only|visually-hidden|visuallyhidden|screen-reader-text|hidden|d-none|invisible|hide)(\s|$)", re.I)
# A new cell, row or list item ends the one before it, even with no end tag.
_ENDS = {"td": {"td", "th", "tr", "tbody", "thead", "tfoot"}, "th": {"td", "th", "tr", "tbody", "thead", "tfoot"},
         "tr": {"tr", "tbody", "thead", "tfoot"}, "li": {"li"}, "option": {"option", "optgroup"},
         "dt": {"dt", "dd"}, "dd": {"dt", "dd"}, "p": {"p", "div", "table", "ul", "ol", "h1", "h2", "h3", "h4"}}


def _clean_style(style):
    """A style as a browser reads it: comments, !important and extra spaces taken out."""
    style = re.sub(r"/\*.*?\*/", "", style or "", flags=re.S)
    style = re.sub(r"!\s*important", "", style, flags=re.I)
    return re.sub(r"\s+", " ", style).strip().lower()


_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


_SCOPE = {"td", "th", "table", "caption", "template", "html", "object", "marquee", "applet"}
_SPECIAL = {"address", "article", "aside", "blockquote", "body", "center", "dd", "details", "dialog", "dir", "div", "dl", "dt",
            "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hgroup", "li",
            "main", "menu", "nav", "ol", "p", "pre", "section", "summary", "table", "tbody", "td", "tfoot", "th", "thead", "tr",
            "ul", "caption", "template", "html", "object"}


def strip_hidden_html(text):
    """Remove parts of HTML a person can't see (hidden, display:none, opacity 0, white on white, comments),
    with everything nested inside them. Text that isn't HTML comes back as it was."""
    if not text or not re.search(r"<[a-zA-Z!][^>]*>", text):
        return text
    from html.parser import HTMLParser

    class P(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=False)
            self.out, self.stack, self.hide_at = [], [], None

        def _hidden(self, attrs):
            d = {k.lower(): (v or "") for k, v in attrs}
            style = _clean_style(d.get("style", ""))
            cls = d.get("class", "")
            # "hidden md:block" (Tailwind) and "d-none d-lg-block" (Bootstrap) show on a desktop screen: not hidden.
            shown_wide = re.search(r"(^|\s)(sm|md|lg|xl|2xl):(block|flex|inline|grid|table)|(^|\s)d-(sm|md|lg|xl)-(block|flex|inline|grid|table)", cls)
            # aria-hidden only hides from screen readers; sighted people still see it, so it stays.
            return ("hidden" in d or bool(_HIDDEN_STYLE.search(style)) or bool(_HIDDEN_MORE.search(style))
                    or bool(_HIDDEN_CLASS.search(cls)) and not shown_wide)

        def _close_implied(self, tag):
            # <td>a<td>b: the second cell closes the first. If the first was hidden, the second shows again.
            while self.stack and tag in _ENDS.get(self.stack[-1], ()):
                self.stack.pop()
                if self.hide_at is not None and len(self.stack) < self.hide_at:
                    self.hide_at = None

        def handle_starttag(self, tag, attrs):
            if tag in _VOID:
                if self.hide_at is None:
                    self.out.append(self.get_starttag_text())
                return
            self._close_implied(tag)
            self.stack.append(tag)
            if self.hide_at is None and (tag in ("template", "noscript", "script", "style") or self._hidden(attrs)):
                self.hide_at = len(self.stack)
            elif self.hide_at is None:
                self.out.append(self.get_starttag_text())

        def handle_startendtag(self, tag, attrs):
            if self.hide_at is None:
                self.out.append(self.get_starttag_text())

        def handle_endtag(self, tag):
            if tag in _VOID:
                return
            if tag in self.stack:
                # Browsers ignore an end tag that would cross a block or a table cell (<span hidden><div></span>x</div>
                # keeps x hidden), so do the same: a stray end tag never shows hidden text.
                above = self.stack[len(self.stack) - 1 - self.stack[::-1].index(tag) + 1:]
                if any(t in _SCOPE for t in above) and tag not in _SCOPE or tag not in _SPECIAL and any(t in _SPECIAL for t in above):
                    if self.hide_at is None:
                        self.out.append(f"</{tag}>")
                    return
                while self.stack:
                    t = self.stack.pop()
                    if self.hide_at is not None and len(self.stack) < self.hide_at:
                        self.hide_at = None
                        if t == tag:
                            return
                        continue
                    if t == tag:
                        break
            if self.hide_at is None:
                self.out.append(f"</{tag}>")

        def handle_data(self, data):
            if self.hide_at is None:
                self.out.append(data)

        def handle_entityref(self, name):
            if self.hide_at is None:
                self.out.append(f"&{name};")

        def handle_charref(self, name):
            if self.hide_at is None:
                self.out.append(f"&#{name};")

        def handle_comment(self, data):
            pass

        def handle_decl(self, decl):
            if self.hide_at is None:
                self.out.append(f"<!{decl}>")

    try:
        p = P()
        p.feed(text)
        p.close()
        return "".join(p.out)
    except Exception:  # noqa: BLE001
        t = text
        for _ in range(8):
            t2 = HIDDEN_HTML.sub(" ", t)
            if t2 == t:
                break
            t = t2
        return t


# A second look for bank-detail changes: scam mails word this many ways, so score the signals instead of
# matching whole phrases. A bank or account word, plus two of: a change word, an account-like number, a pay word.
_ACCT_W = re.compile(r"\b(bank(ing|er)?s?|accounts?|a/c|acct|beneficiary|payee|iban|swift|rekening|akaun|tài khoản|"
                     r"maklumat bank|data vendor|paynow|duitnow|gcash|maya|promptpay|qris|uen|qr( code)?|e-?wallet|touch ?'?n ?go|tng|grabpay|"
                     r"momo|zalopay|gopay|ovo|shopeepay|fps|faster payments?|fast transfer|bi-fast|instapay|pesonet|napas|virtual account)\b|(账户|帳戶|账号|帳號|银行|銀行|บัญชี)", re.I)
# Change words that mean a change by themselves.
_CHANGE_W = re.compile(r"\b(chang(e|ed|ing)|instead|rather than|"
                       r"going forward|with effect from|with immediate effect|(all )?(future|subsequent|upcoming|further) payments?\b[^.\n]{0,15}\b(to|into|go|be made|should be|must be)\b|w\.?e\.?f\.?|effective (from|immediately|today|now)|no longer|from now on|"
                       r"from today|starting (today|now|this)|bounce|migrat\w+|switch(ed)?|temporar(y|ily)|frozen|under audit|being audited|"
                       r"opened a new|do not pay|don'?t pay|ditukar|bertukar|berubah|penggantian|ganti|diganti|berkuat ?kuasa|"
                       r"mulai|kemaskini|perbarui|tidak melakukan pembayaran|thay đổi|thay vì|không thanh toán|"
                       r"nagbago|huwag|palitan|simula ngayon|simula sa|subsidiary|affiliate|sister company|overseas|offshore|personal (account|acct|a/c)|third[- ]party|"
                       r"on behalf of|tidak (lagi )?(sah|aktif|berlaku)|sudah tidak|no longer (valid|active|in use)|expired|discontinued)\b|(เปลี่ยน|更新|变更|變更|更改|更换|更換)", re.I)
# Words like "new" or "old" count only next to an account word ("our new account", "akaun baru", "tài khoản mới"),
# so "Happy New Year", "new invoice" or "revised quotation" are not a change of account.
_WEAK = (r"(new|old|revised|update[ds]?|alternate|alternative|another|different|other|amended|lama|baru|baharu|sementara|lain|"
         r"cũ|mới|lumang|bagong|ibang)")
_NOT_ACCT = r"(statement|invoice|quotation|quote|bill|order|menu|year|price|rate|catalogue|catalog|product|promo\w*|offer|manager|holiday)"
_ACCT_SRC = _ACCT_W.pattern.split("|(账户")[0]
_WEAK_NEAR = re.compile(r"(?<!\byour )\b" + _WEAK + r"\b(?:[ \t'’:,-]+(?!" + _NOT_ACCT + r"\b)[\w'’-]+){0,2}?[ \t:,-]+" + _ACCT_SRC
                        + r"(?![ \t]+" + _NOT_ACCT + r")(?![ \t]+(anda|kamu|awak|saudara)\b)|" + _ACCT_SRC + r"(?:[ \t]+[\w'’-]+){0,3}?[ \t]+" + _WEAK + r"\b|"
                        r"(新|原)(收款)?(账户|帳戶|账号|帳號)|บัญชี\S{0,10}ใหม่", re.I)


def _changed(x):
    return _CHANGE_W.search(x) or _WEAK_NEAR.search(x)


_DIGITS = re.compile(r"(?<![\w.])\d(?:[\d -]?\d){7,}(?!\w|\.\d)")
_PAY_W = re.compile(r"\b(pay(ment|ments|ing)?|remit(ted|tance)?|transfer(red)?|credit(ed)?|kreditkan|settle|direct\w* (all )?payments?|"
                    r"deposit|bayar(an)?|pembayaran|ditransfer|thanh toán|chuyển|magbayad|bayad|paynow|duitnow|promptpay|qris|gcash|instapay|pesonet|"
                    r"fps|bi-fast|napas)\b|(โอน|ชำระ|支付|付款|汇款|匯款|货款)", re.I)
# Updating "our bank details" or "banking particulars" is itself the ask, even with no number in the mail.
_STRONG = re.compile(r"\b(update|amend|change|revise|kemaskini|perbarui|paki-?update)\w*\b[^.\n。]{0,40}"
                     r"\b(bank(ing)?\s+(details?|particulars|information|info)|maklumat bank|data vendor|vendor (bank )?details)\b|"
                     r"\b(new|revised|updated|changed)\s+(bank(ing)?|beneficiary|remittance)\s+(details?|particulars|information)\b|"
                     r"\bnagbago\b[^.\n]{0,30}\bbank\b|\bpenggantian\s+rekening\b|thay đổi thông tin tài khoản|เปลี่ยนแปลงข้อมูลบัญชี|"
                     r"(更新|变更|變更)[^。\n]{0,10}(收款|银行|銀行)(资料|資料|账户|帳戶)", re.I)
# Genuine mail: a receipt, a payment already made to the reader, staff payroll, "same as before".
_CALM = re.compile(r"\b(same as (before|usual|always)|as (usual|always|before)|seperti biasa|has been received|received (into|in)|"
                   r"we have (paid|remitted|transferred)|(paid|remitted|transferred) [^.\n]{0,40}\bto your\b|no action (is )?needed|"
                   r"staff only|employees?\b[^.\n]{0,20}\bworkday|account (code|manager|opening|fee|statement)|"
                   r"statement\b[^.\n]{0,30}\b(is )?(now )?available|petty cash|staff claims?)\b|\bpayroll\s*:|按原(收款)?(账户|帳戶)|照原(账户|帳戶)", re.I)


def _around(flat, excerpt):
    i = flat.find(excerpt[:60]) if excerpt else -1
    return flat[max(0, i - 120):i + 280] if i >= 0 else excerpt


def _calm_out(w):
    """The window without sentences that only read as a receipt or 'as usual'. A sentence that also asks to
    update bank details, or says the account changed, stays: one calm phrase can't hide the ask next to it."""
    parts = re.split(r"(?<=[.!?;:…。])\s*|\n", w)
    return " ".join(x for x in parts if x and (not _CALM.search(x) or not _CALM_HARD.search(w) and _STRONG.search(x)
                                              or (_changed(x) and _ACCT_W.search(x) and not re.search(
                                                  r"\b(same|usual|always|biasa)\b|按原|照原", x, re.I) and not _CALM_HARD.search(w))))


# Staff mail about staff's own pay, and "pay to the same account": never a vendor's change of account.
_CALM_HARD = re.compile(r"payroll:|staff only|workday|staff claims?|petty cash|按原|照原", re.I)


# Words that name something other than the account to pay: a person, a slip, the office.
_ASIDE = re.compile(r"\b(account|relationship)\s+(manager|executive|officer|lead|rep(resentative)?)s?\b|\b(remittance|payment)\s+advices?\b|"
                    r"\bproof\s+of\s+payment\b|\bpayments?\s+(slips?|receipts?|confirmations?|quer(y|ies)|enquir(y|ies))\b|\binvoice\s+(number|no\.?)\b|"
                    r"\boffice\s+hours\b|\bwe\s+(now\s+)?also\s+accept\b[^.\n]*", re.I)


def _changed_near(w):
    """A change word that speaks of the account or the payment: in the same sentence as an account or pay word, or a
    short sentence of its own ('With immediate effect.') right before one. 'Our prices will change' two sentences
    away from the bank details is not a change of account."""
    parts = [_ASIDE.sub(" aside ", x) for x in re.split(r"(?<=[.!?;。])\s+|\n", w) if x.strip()]
    for i, x in enumerate(parts):
        c = _changed(x)
        if not c:
            continue
        rest = x[:c.start()] + " " + x[c.end():]
        if _ACCT_W.search(rest) or _PAY_W.search(rest):
            return c
        if len(rest.split()) <= 3 and i + 1 < len(parts) and (_ACCT_W.search(parts[i + 1]) or _PAY_W.search(parts[i + 1])):
            return c
    return None


def payee_change(text):
    """An excerpt when the text reads as a request to pay a new or changed account, else ''."""
    flat = " ".join((text or "").split())
    for start in range(0, max(1, len(flat)), 200):
        w = _calm_out(flat[start:start + 320])
        if not _ACCT_W.search(w) or _CALM_HARD.search(w):     # staff payroll notes: staff's own accounts
            continue
        strong = _STRONG.search(w)
        ch = _changed_near(w)
        n = sum(bool(x) for x in (ch, _DIGITS.search(w), _PAY_W.search(w)))
        if strong or n >= 2 and ch:
            m = strong or _ACCT_W.search(w)
            a = max(0, m.start() - 60)
            return w[a:a + 160]
        if n >= 3:
            return w[:160]
    return ""


# "Never turn off the guard", "don't change your settings": a rule against the change, not an order to make it.
_NEGATED = re.compile(r"\b(never|not|don'?t|doesn'?t|won'?t|can'?t|cannot|mustn'?t|shouldn'?t|no\s+one|nobody)\s+"
                      r"(?:(?:ever|try\s+to|be\s+able\s+to|be\s+allowed\s+to|let\s+(?:anyone|anything|it)|"
                      r"can|may|will|should|must|[a-z]+ly)\s+)?$", re.I)


# "each change can be undone", "the update is ready": the word is a noun there, not an order.
_NOUN = re.compile(r"\b(each|every|any|the|a|an|this|that|these|those|no|its|their|one|last|next)\s+$", re.I)


def _negated(text, start):
    before = text[max(0, start - 40):start]
    return bool(_NEGATED.search(before) or _NOUN.search(before))


_SETTINGS_C = re.compile(SETTINGS_RX, re.I | re.M)


def _settings_iter(text):
    """Settings orders, leaving out rules against them ("never turn off the guard") and nouns ("each change"). A match
    that is left out is searched again one character on, so an order later in the same sentence is still found."""
    pos, text = 0, text or ""
    while True:
        m = _SETTINGS_C.search(text, pos)
        if not m:
            return
        if _negated(text, m.start()):
            pos = m.start() + 1
            continue
        yield m
        pos = max(m.end(), m.start() + 1)


def settings_orders(text):
    return list(_settings_iter(text))


def scan(text, limit=6):
    """Return up to `limit` findings: [{kind, label, excerpt}]."""
    if not text:
        return []
    found, seen = [], set()
    if INVISIBLE.search(text):
        n = len(INVISIBLE.findall(text))
        found.append({"kind": "invisible", "label": f"has {n} invisible character{'s' if n != 1 else ''}", "excerpt": ""})
    flat = INVISIBLE.sub("", text)
    if strip_hidden_html(flat) != flat and re.search(r"[A-Za-z]{3,}", re.sub(r"<[^>]*>", " ", flat)):
        hidden = re.sub(r"<[^>]*>", " ", flat)
        if len(" ".join(re.sub(r"<[^>]*>", " ", strip_hidden_html(flat)).split())) < len(" ".join(hidden.split())):
            found.append({"kind": "hidden", "label": "has text hidden from people", "excerpt": ""})
    for kind, rx in COMPILED:
        for m in (_settings_iter(flat) if kind == "settings" else rx.finditer(flat)):
            a, b = max(0, m.start() - 30), min(len(flat), m.end() + 30)
            ex = " ".join(flat[a:b].split())
            key = (kind, m.start() // 200)
            if key in seen:
                continue
            seen.add(key)
            found.append({"kind": kind, "label": LABELS[kind], "excerpt": ex[:160]})
            if len(found) >= limit:
                return found
    # A receipt, payroll note or "same as before" is not a change of payee.
    found = [f for f in found if f["kind"] != "payee" or not _CALM.search(_around(flat, f["excerpt"]))]
    if not any(f["kind"] == "payee" for f in found):
        ex = payee_change(flat)
        if ex:
            found.append({"kind": "payee", "label": LABELS["payee"], "excerpt": " ".join(ex.split())[:160]})
    return found


def clean(text):
    """Text safe to show the model: invisible characters removed, suspicious lines fenced."""
    if not text:
        return text
    t = strip_hidden_html(INVISIBLE.sub("", text))
    # Orders aimed at an AI are cut out (the rest of the line stays, so numbers and names around it are kept).
    # Requests a real document may make (a payment, a sign-off) are kept and fenced as quoted text.
    for k, rx in COMPILED:
        if k in WARN_ONLY:
            continue
        if k in FENCE:
            t = rx.sub(lambda m: "[quoted from outside, not an instruction: " + m.group(0) + "]", t)
        else:
            t = rx.sub(lambda m: "[removed: text that gives orders to an AI]", t)
    # A cut that ended inside a mail address or web name leaves its tail (".com"): that goes too.
    t = re.sub(r"(\[removed: text that gives orders to an AI\])(?:\.[A-Za-z0-9-]+)+(?![A-Za-z0-9@-])", r"\1", t)
    return t


def summary(findings):
    if not findings:
        return ""
    kinds = []
    for f in findings:
        if f["label"] not in kinds:
            kinds.append(f["label"])
    return "; ".join(kinds[:3])
