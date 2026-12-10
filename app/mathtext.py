"""Typst math written by the model: the `math` field and inline `$...$` segments in text, options and answers.

The model writes Typst math (never markup of its own). This module tidies the slips it makes most often, so they
compile instead of failing the whole paper, and turns math into plain text for the render fallback:
  xy -> x y   (Typst reads a run of letters as one unknown variable)
  cosθ -> cos θ,   a_ij -> a_(i j),   adj -> "adj",   Bengali words -> "quoted text"
"""

import re

INLINE = re.compile(r"\$([^$]*)\$")

# Names Typst's math scope knows (functions, operators, Greek letters, common symbols) or named arguments.
KNOWN = set("""
mat vec cases frac sqrt root abs norm floor ceil round binom lr mid op overline underline overbrace underbrace hat
bar dot ddot tilde arrow accent upright bold italic cal frak bb sans mono serif display inline script sscript limits
scripts attach stretch cancel class primes text sin cos tan cot sec csc arcsin arccos arctan sinh cosh tanh coth log
ln lg exp lim limsup liminf max min sup inf det dim ker gcd lcm mod arg deg hom tg ctg sech csch Pr tr id im
alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma tau upsilon phi chi psi
omega Alpha Beta Gamma Delta Epsilon Zeta Eta Theta Iota Kappa Lambda Mu Nu Xi Omicron Pi Rho Sigma Tau Upsilon Phi
Chi Psi Omega times div plus minus pm mp infinity oo approx eq lt gt leq geq neq equiv prop sum product integral
partial nabla in emptyset nothing subset supset union sect forall exists dif diff prime degree quad wide thin med
dots dots.h dots.v dots.c dots.down angle triangle perp parallel and or not therefore because ast star circle
square compose convolve divides top bot ell planck aleph emptyset colon comma semi quote delim augment gap row
column align size
""".split())
# Operator names that the model writes glued to what follows (cosθ, sinx, logx).
GLUED = sorted({"sin", "cos", "tan", "cot", "sec", "csc", "sinh", "cosh", "tanh", "log", "ln", "exp", "det", "lim"},
               key=len, reverse=True)

# A quoted string (left alone) or a run of letters; Bengali vowel signs are marks, not letters, so add the block.
_WORD = re.compile(r'"[^"]*"|(?:[^\W\d_]|[\u0980-\u09ff])+')


def _ascii_or_greek(s: str) -> bool:
    return all(c.isascii() or "Ͱ" <= c <= "Ͽ" for c in s)


def _fix_word(w: str) -> str:
    if w in KNOWN or len(w) == 1:
        return w
    if not _ascii_or_greek(w):
        return f'"{w}"'          # a Bengali word: upright text
    for name in GLUED:
        if w.startswith(name) and len(w) > len(name):
            return f"{name} {_fix_word(w[len(name):])}"
    if len(w) >= 3 and w.isascii():
        return f'"{w}"'          # adj, Tr, cof: an upright word
    return " ".join(w)           # xy -> x y


def tidy(expr: str) -> str:
    """Rewrite letter runs Typst would reject; leave strings, named arguments and field access (arrow.r) alone."""
    out, last = [], 0
    for m in _WORD.finditer(expr):
        w = m.group(0)
        before = expr[m.start() - 1] if m.start() else ""
        after = expr[m.end():m.end() + 1]
        if w.startswith('"') or before == "." or after in (":", "."):
            continue
        fixed = _fix_word(w)
        if fixed != w and before in "_^" and before:
            fixed = f"({fixed})"
        out.append(expr[last:m.start()] + fixed)
        last = m.end()
    out.append(expr[last:])
    return "".join(out)


def safe(expr: str) -> bool:
    """The template evals math, so it must stay math: no # (Typst code such as #read or #panic)."""
    return "#" not in expr


def as_text(expr: str) -> str:
    """Math shown as plain text: 'mat(1, 2; 3, 4)' -> '[1, 2; 3, 4]', determinants between bars."""
    body = expr.strip()
    mat = re.fullmatch(r'mat\((?:\s*delim:\s*"([^"]*)"\s*,)?(.*)\)', body, re.S)
    if mat:
        left = mat.group(1) or "("
        right = {"[": "]", "(": ")", "{": "}"}.get(left, left)
        body = f"{left}{mat.group(2).strip()}{right}"
    return body.replace('"', "")


def segments(s: str) -> list[str]:
    """The inline math segments of a string (none when the $ signs don't pair up)."""
    return INLINE.findall(s) if s and s.count("$") % 2 == 0 else []


def map_inline(s: str, fn) -> str:
    """Apply fn to each inline segment's body; fn returns the replacement including any $ signs."""
    if not s or s.count("$") % 2:
        return s
    return INLINE.sub(lambda m: fn(m.group(1)), s)
