#!/usr/bin/env python3
"""Check a Plymouth script theme without starting Plymouth (which needs a screen and the boot).

  python3 tests/check_plymouth_script.py overlay/usr/share/plymouth/themes/svareon/svareon.plymouth

It reads the .plymouth file, then parses its script with the grammar of Plymouth's script plugin
(statements, fun, if/else, while, do/while, for, return, the C-like operators and ++/--) and fails on
any syntax error, with the line. It also checks that every Image("...") the script loads is in the
theme folder, that every Plymouth.Set...Function it calls is a real one, and that the script only
calls Math functions that Plymouth has. Exit code 0 when all is well.

Licensed under the Apache License, Version 2.0.
"""
import configparser
import os
import re
import sys

KEYWORDS = {"if", "else", "while", "do", "for", "return", "fun", "fail", "break", "continue", "global", "local"}
PLY_FUNCS = {"SetRefreshFunction", "SetBootProgressFunction", "SetRootMountedFunction", "SetKeyboardInputFunction",
             "SetUpdateStatusFunction", "SetDisplayPasswordFunction", "SetDisplayQuestionFunction",
             "SetDisplayPromptFunction", "SetValidateInputFunction", "SetDisplayNormalFunction",
             "SetDisplayMessageFunction", "SetHideMessageFunction", "SetQuitFunction", "SetSystemUpdateFunction",
             "SetDisplayPauseFunction", "SetDisplayUnpauseFunction", "SetDisplayHideMessageFunction",
             "GetMode", "SetMessageFunction"}
MATH = {"Abs", "Min", "Max", "Clamp", "Pi", "Cos", "Sin", "Tan", "ATan2", "Sqrt", "Int", "Random"}

TOKEN = re.compile(r"""
    (?P<ws>[ \t\r]+) | (?P<nl>\n) |
    (?P<comment>\#[^\n]*|//[^\n]*|/\*.*?\*/) |
    (?P<num>\d+\.\d*|\.\d+|\d+) |
    (?P<str>"(?:[^"\\\n]|\\.)*") |
    (?P<id>[A-Za-z_][A-Za-z0-9_]*) |
    (?P<op>\+\+|--|\+=|-=|\*=|/=|%=|\|=|&=|==|!=|<=|>=|&&|\|\||[-+*/%=<>!(){}\[\];,.|&])
""", re.X | re.S)


class Bad(Exception):
    pass


def tokens(src):
    out, pos, line = [], 0, 1
    while pos < len(src):
        m = TOKEN.match(src, pos)
        if not m:
            raise Bad(f"line {line}: can't read {src[pos:pos + 12]!r}")
        kind, text = m.lastgroup, m.group()
        line += text.count("\n")
        if kind not in ("ws", "nl", "comment"):
            out.append((kind, text, line))
        pos = m.end()
    out.append(("end", "", line))
    return out


class Parser:
    def __init__(self, toks):
        self.t, self.i = toks, 0
        self.calls = []          # (object, member, line) for Plymouth.X(...) and Math.X(...)
        self.images = []

    def peek(self, k=0):
        return self.t[self.i + k]

    def at(self, text):
        return self.peek()[1] == text and self.peek()[0] in ("op", "id")

    def take(self, text=None, kind=None):
        tok = self.peek()
        if (text is not None and tok[1] != text) or (kind is not None and tok[0] != kind):
            want = text or kind
            raise Bad(f"line {tok[2]}: expected {want!r}, found {tok[1] or 'the end'!r}")
        self.i += 1
        return tok

    # ---- statements
    def program(self):
        while self.peek()[0] != "end":
            self.statement()

    def block(self):
        self.take("{")
        while not self.at("}"):
            if self.peek()[0] == "end":
                raise Bad(f"line {self.peek()[2]}: a {{ is never closed")
            self.statement()
        self.take("}")

    def statement(self):
        tok = self.peek()
        if tok[1] == "{":
            return self.block()
        if tok[1] == ";":
            return self.take(";")
        if tok[0] == "id" and tok[1] == "if":
            self.take("if"); self.take("("); self.expr(); self.take(")"); self.statement()
            if self.at("else"):
                self.take("else"); self.statement()
            return
        if tok[0] == "id" and tok[1] == "while":
            self.take("while"); self.take("("); self.expr(); self.take(")"); return self.statement()
        if tok[0] == "id" and tok[1] == "do":
            self.take("do"); self.statement(); self.take("while"); self.take("("); self.expr(); self.take(")")
            return self.take(";")
        if tok[0] == "id" and tok[1] == "for":
            self.take("for"); self.take("(")
            self.expr(); self.take(";"); self.expr(); self.take(";"); self.expr()
            self.take(")"); return self.statement()
        if tok[0] == "id" and tok[1] == "return":
            self.take("return")
            if not self.at(";"):
                self.expr()
            return self.take(";")
        if tok[0] == "id" and tok[1] in ("fail", "break", "continue"):
            self.take(tok[1]); return self.take(";")
        if tok[0] == "id" and tok[1] == "fun" and self.peek(1)[0] == "id":
            self.take("fun"); self.take(kind="id"); self.params(); return self.block()
        self.expr()
        self.take(";")

    def params(self):
        self.take("(")
        if not self.at(")"):
            self.take(kind="id")
            while self.at(","):
                self.take(","); self.take(kind="id")
        self.take(")")

    # ---- expressions, lowest precedence first
    def expr(self):
        self.ternary_free()
        if self.peek()[1] in ("=", "+=", "-=", "*=", "/=", "%=", "|=", "&="):
            self.take(); self.expr()

    def ternary_free(self):
        self.binary(0)

    LEVELS = [("|",), ("||",), ("&&",), ("==", "!="), ("<", "<=", ">", ">="), ("+", "-"), ("*", "/", "%")]

    def binary(self, n):
        if n == len(self.LEVELS):
            return self.unary()
        self.binary(n + 1)
        while self.peek()[0] == "op" and self.peek()[1] in self.LEVELS[n]:
            self.take(); self.binary(n + 1)

    def unary(self):
        if self.peek()[0] == "op" and self.peek()[1] in ("!", "-", "+", "++", "--"):
            self.take(); return self.unary()
        self.postfix()

    def postfix(self):
        name = self.primary()
        while True:
            t = self.peek()[1]
            if t == "(":
                line = self.peek()[2]
                args = self.args()
                if name and len(name) == 2:
                    self.calls.append((name[0], name[1], line))
                if name and name[-1] == "Image" and args and args[0][0] == "str":
                    self.images.append((args[0][1][1:-1], line))
                name = None
            elif t == ".":
                self.take(".")
                member = self.take(kind="id")[1]
                name = (name[-1], member) if name else None
            elif t == "[":
                self.take("["); self.expr(); self.take("]"); name = None
            elif t in ("++", "--"):
                self.take(); name = None
            else:
                return

    def args(self):
        self.take("(")
        first = []
        if not self.at(")"):
            first.append(self.peek())
            self.expr()
            while self.at(","):
                self.take(","); self.expr()
        self.take(")")
        return first

    def primary(self):
        tok = self.peek()
        if tok[0] in ("num", "str"):
            self.take(); return None
        if tok[0] == "id" and tok[1] == "fun":
            self.take("fun"); self.params(); self.block(); return None
        if tok[0] == "id" and tok[1] in KEYWORDS - {"global", "local"}:
            raise Bad(f"line {tok[2]}: {tok[1]!r} can't start an expression")
        if tok[0] == "id":
            self.take(); return (tok[1],)
        if tok[1] == "(":
            self.take("("); self.expr(); self.take(")"); return None
        if tok[1] == "[":
            self.take("[")
            if not self.at("]"):
                self.expr()
                while self.at(","):
                    self.take(","); self.expr()
            self.take("]"); return None
        raise Bad(f"line {tok[2]}: unexpected {tok[1] or 'end of file'!r}")


def check(theme_file):
    cp = configparser.ConfigParser(interpolation=None)
    cp.optionxform = str
    if not cp.read(theme_file):
        raise Bad(f"can't read {theme_file}")
    if cp.get("Plymouth Theme", "ModuleName", fallback="") != "script":
        raise Bad("ModuleName must be script")
    folder = os.path.dirname(os.path.abspath(theme_file))
    script = cp.get("script", "ScriptFile")
    image_dir = cp.get("script", "ImageDir")
    name = os.path.splitext(os.path.basename(theme_file))[0]
    want = f"/usr/share/plymouth/themes/{name}"
    if image_dir != want or os.path.dirname(script) != want:
        raise Bad(f"ImageDir and ScriptFile must be in {want} (the initramfs copies that folder)")
    local = os.path.join(folder, os.path.basename(script))
    with open(local, encoding="utf-8") as f:
        p = Parser(tokens(f.read()))
    p.program()
    for obj, member, line in p.calls:
        if obj == "Plymouth" and member not in PLY_FUNCS:
            raise Bad(f"line {line}: Plymouth.{member} is not a Plymouth function")
        if obj == "Math" and member not in MATH:
            raise Bad(f"line {line}: Math.{member} is not a Plymouth function")
    if not p.images:
        raise Bad("the script loads no pictures")
    for img, line in p.images:
        if not os.path.isfile(os.path.join(folder, img)):
            raise Bad(f"line {line}: {img} is not in the theme folder")
    return len(p.images), len(p.calls)


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    rc = 0
    for f in sys.argv[1:]:
        try:
            n_img, n_calls = check(f)
            print(f"ok   {f}: script parses, {n_img} pictures found, {n_calls} Plymouth/Math calls known")
        except Bad as e:
            print(f"FAIL {f}: {e}")
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
