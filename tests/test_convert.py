"""mtglang convert: Scryfall card → English parser → any registered output."""
import re
from pathlib import Path

ROOT = Path(__file__).parent.parent


def run(capsys, *argv):
    from mtglang.cli import main
    code = main(["convert", *argv, "--root", str(ROOT)])
    out = capsys.readouterr()
    return code, out.out, out.err


def squash(s: str) -> str:
    return re.sub(r"\s+", "", s)


def test_convert_mtgl_unsummon(capsys):
    code, out, _ = run(capsys, "Unsummon", "--to", "mtgl")
    assert code == 0
    assert squash(out) == squash((ROOT / "cards/fra/unsummon.mtgl").read_text())


def test_convert_bg_sample(capsys):
    from mtglang.cli import main
    code, out, _ = run(capsys, "fra/unsummon", "--to", "bg")
    assert code == 0
    main(["bg", "fra/unsummon", "--root", str(ROOT)])
    assert out == capsys.readouterr().out


def test_convert_unparsed_marker(capsys):
    from mtglang.evalparse import evaluate
    ref = next(r.ref.split("#")[0] for r in evaluate(ROOT, sets=["fra"]) if r.cause == "unparsed")
    code, out, _ = run(capsys, ref, "--to", "en")
    assert code == 0 and "⟦unparsed: " in out


def test_convert_unknown_card(capsys):
    code, _, err = run(capsys, "No Such Card", "--to", "mtgl")
    assert code == 2 and "No Such Card" in err


def test_registry_extensible(capsys):
    from mtglang import convert
    convert.register("x")(lambda pc, g, root, opts: "custom output")
    try:
        code, out, _ = run(capsys, "Unsummon", "--to", "x")
        assert code == 0 and out.strip() == "custom output"
    finally:
        convert.OUTPUTS.pop("x")


# ---------------------------------------------------------------- convert_card (converter page)

def _cc(ref):
    from mtglang.convert import convert_card
    from mtglang.glossary import load_glossary
    from mtglang.scryfall import load_snapshot
    snap = load_snapshot(ROOT / "data")
    code, slug = ref.split("/")
    return convert_card(snap[(code, slug)], load_glossary(ROOT / "glossary"), ROOT, snap)


def test_convert_card_unsummon():
    r = _cc("fra/unsummon")
    assert r["parsed"] == r["lines"] == 1 and not r["unparsed"] and not r["errors"]
    assert set(r["outputs"]) == {"mtgl", "en", "bg"}
    assert "Return target creature to its owner's hand." in r["outputs"]["en"]
    assert r["ast"]["kind"] == "card"


def test_convert_card_unparsed():
    from mtglang.evalparse import evaluate
    ref = next(x.ref.split("#")[0] for x in evaluate(ROOT, sets=["fra"]) if x.cause == "unparsed")
    r = _cc(ref)
    assert r["unparsed"] and r["parsed"] < r["lines"]
    for name in ("mtgl", "en", "bg"):
        assert "⟦unparsed: " in r["outputs"][name], name


def test_convert_card_bg_failure(monkeypatch):
    from mtglang.realize import bg
    def boom(*a, **k):
        raise KeyError("adj_f")
    monkeypatch.setattr(bg, "render_card", boom)
    r = _cc("fra/unsummon")
    assert "bg" in r["errors"] and "Return target creature" in r["outputs"]["en"]
