"""Design rules for the semantic model. They run without Power BI, so a bad change fails before deployment."""
import re, sys
from pathlib import Path
ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_semantic_model as b
from measures import BASE, DECISION, DERIVED, MEASURES
from tables import RELATIONSHIPS, TABLES, WHAT_IF

COLUMNS = {(t, c[1]) for t, (_, _, cols) in TABLES.items() for c in cols} | {(t, c[0]) for t, (_, _, cols) in WHAT_IF.items() for c in cols}
strip = lambda dax: re.sub(r"//[^\n]*", "", dax)
columns = lambda dax: {(a or c, d) for a, c, d in re.findall(r"(?:'([^']+)'|\b([A-Za-z]\w*))\[([^\]]+)\]", strip(dax))}


def test_output_is_current():
    for path, text in b.build().items():
        assert (ROOT / path).read_text() == text, f"{path}: run scripts/build_semantic_model.py"


def test_measures_only_build_on_lower_layers():
    order = {BASE: 0, DERIVED: 1, DECISION: 2}
    for name, _, layer, _, _, dax in MEASURES:
        used = b.calls(dax)
        if layer == BASE:
            assert not used and (columns(dax) or "COUNTROWS" in dax), f"{name}: a base measure reads columns only"
        else:
            assert used and all(order[b.BY_NAME[u][2]] <= order[layer] for u in used), name
        if layer == DERIVED:
            assert not columns(dax), f"{name}: a derived measure must not read columns"


def test_no_measure_depends_on_itself():
    def walk(n, path=()):
        assert n not in path, " > ".join((*path, n))
        for u in b.calls(b.BY_NAME[n][5]): walk(u, (*path, n))
    for n in b.BY_NAME: walk(n)


def test_every_reference_exists_in_measures_and_app_queries():
    texts = {m[0]: m[5] for m in MEASURES} | {f.name: f.read_text() for f in (ROOT / "app/queries").glob("*.dax")}
    for name, dax in texts.items():
        assert columns(dax) <= COLUMNS, (name, columns(dax) - COLUMNS)
        bare = set(re.findall(r"(?<![\w'\]])\[([^\]]+)\]", strip(dax)))
        assert bare <= set(b.BY_NAME), (name, bare - set(b.BY_NAME))
        assert strip(dax).count("(") == strip(dax).count(")"), name


def test_measures_are_documented_and_safe():
    assert len({m[0] for m in MEASURES}) == len(MEASURES)
    for name, _, _, fmt, text, dax in MEASURES:
        assert len(text) > 15 and not text.endswith("."), name
        assert " / " not in strip(dax), f"{name}: use DIVIDE, which returns blank instead of an error"
        assert "IFERROR" not in dax.upper() and "FILTER ( ALL" not in dax.upper(), name


def test_measure_names_need_no_escaping():
    """An apostrophe ends a quoted name early, so the service refuses the whole model."""
    for name, *_ in MEASURES:
        assert not re.search(r"['\"\[\]]", name), name


def test_keyword_table_names_are_quoted():
    """The service accepts a model with an unquoted keyword, then fails every query that touches the measure."""
    for name, *_, dax in MEASURES:
        assert not re.search(r"(?<!')\b(Refresh|Date|Time|Order|Measure|Table|Column|Row|Var|Return|Define|Evaluate)\[", strip(dax), re.I), name


def test_products_guard_every_blank_input():
    """Blank times a number is blank, but blank minus a number is not. Net gain once showed a loss with no race selected."""
    dax = strip(b.BY_NAME["Net gain of one more stop (s)"][5])
    assert all(f"NOT ISBLANK ( [{m}] )" in dax for m in ("Wear used", "Tyre-age laps saved"))


def test_star_schema():
    keys = {t: next((c[1] for c in cols if c[3].get("key")), None) for t, (_, _, cols) in TABLES.items()}
    for many, col, one in RELATIONSHIPS:
        assert TABLES[many][1] == "Fact" and TABLES[one][1] == "Dimension" and (many, col) in COLUMNS and keys[one], (many, one)
    linked = {r[0] for r in RELATIONSHIPS} | {r[2] for r in RELATIONSHIPS}
    assert all((t in linked) == (role != "Standalone") for t, (_, role, _) in TABLES.items())


def test_columns_match_the_business_layer():
    for source, _, cols in TABLES.values():
        assert {c[0] for c in cols} <= set(b.WORDS[source]["columns"]), source
