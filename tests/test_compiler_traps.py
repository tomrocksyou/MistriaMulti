"""Valid code that the game's own compiler refuses: the game then stops at startup ("no such id in `IdMap`").

The shape: `var x = <! or a comparison>;`, then `if (x)` or `if (!x)`, then `return x;`. Tried in game 1.0.9."""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]


def traps(text):
    text = text.replace("\r\n", "\n")
    for m in re.finditer(r"\bvar (\w+) = ([^;\n]*);", text):
        value = re.sub(r'"[^"]*"', '""', m[2])
        if "?" in value or not re.search(r"!|==|<|>|&&|\|\|", value):
            continue
        end = text.find("\n}\n", m.end())
        body = text[m.end():end if end >= 0 else len(text)]
        test = re.search(r"\bif \(!?%s\)" % m[1], body)
        if test and re.search(r"\breturn !?%s;" % m[1], body[test.end():]):
            yield text.count("\n", 0, m.start()) + 1, m[0]


def probe(*lines):
    return "function probe(d) {\n    " + "\n    ".join(lines) + "\n}\n"


SET = "var was = !d.a;"
BAD = [(SET, "if (was) d.a = 1;", "return was;"), ("var was = d.a == 2;", "if (was) { d.a = 1; }", "return was;"),
       (SET, "if (!was) d.a = 1;", "return was;"), (SET, "if (was) return false;", "return was;")]
GOOD = [("var was = ok(d);", "if (was) d.a = 1;", "return was;"), (SET, "if (was) d.a = 1;", "d.b = was;"),
        (SET, "if (was && d.b) d.a = 1;", "return was;"), (SET, "if (was) d.a = 1;", "return true;"), (SET, "return was;")]


def main():
    assert all(list(traps(probe(*p))) for p in BAD) and not any(list(traps(probe(*p))) for p in GOOD)
    assert not list(traps(probe(*GOOD[-1]) + probe(*GOOD[-2])))
    print("PASS: the check finds every shape the game refuses and leaves the others alone")
    files = sorted((ROOT / "mod").rglob("*.gml"))
    assert len(files) > 30
    found = [f"{p.name}:{line} {code}" for p in files for line, code in traps(p.read_text(encoding="utf-8"))]
    assert not found, "the game would not start: " + "; ".join(found)
    print("PASS: the mod has none of them")


if __name__ == "__main__":
    main()
    print("ALL PASS")
