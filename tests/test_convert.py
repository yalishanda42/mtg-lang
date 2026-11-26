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
