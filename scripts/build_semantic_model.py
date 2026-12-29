"""Write the semantic model (TMDL) and its documentation from semantic-model/tables.py and measures.py.

TMDL is what Power BI reads and what Git shows. The two Python files are the source because they let
the tests check the design (layers, formats, descriptions) and keep column descriptions identical to
the data dictionary. Run this after any change; a test fails if the output is out of date.
"""
import json, re, sys, uuid
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "semantic-model"))
from measures import BASE, DECISION, DERIVED, MEASURES
from tables import RELATIONSHIPS, TABLES, WHAT_IF

NAME, HOME = "F1 Strategy", "Strategy"  # the model, and the table that holds every measure
OUT = ROOT / "semantic-model" / f"{NAME}.SemanticModel"
NS = uuid.UUID("0a6f0a3e-52b1-4c7e-9a55-6d1f7f1f7f1f")
tag = lambda *p: str(uuid.uuid5(NS, "/".join(p)))  # stable IDs, so a rebuild never looks like a new object
q = lambda n: n if re.fullmatch(r"\w+", n) else f"'{n}'"
WORDS = json.loads((ROOT / "config/dictionary.json").read_text())
BY_NAME = {m[0]: m for m in MEASURES}


def calls(dax):
    """Measures a formula refers to. Columns are always written with their table, so a bare [Name] is a measure."""
    code = re.sub(r"//[^\n]*", "", dax)
    return [n for n in dict.fromkeys(re.findall(r"(?<![\w'])\[([^\]]+)\]", code)) if n in BY_NAME]


def table_tmdl(name):
    source, role, cols = TABLES[name]
    spec = WORDS[source]
    out = [f"/// {spec['description'].split(': ', 1)[-1].capitalize()}. {role}, one row per {spec['grain'][0].lower() + spec['grain'][1:]}.", f"table {q(name)}", f"\tlineageTag: {tag(name)}", ""]
    for src, col, kind, o in cols:
        out += [f"\t/// {spec['columns'][src]}", f"\tcolumn {q(col)}", f"\t\tdataType: {kind}"]
        out += ["\t\tisHidden"] * bool(o.get("hide")) + ["\t\tisKey"] * bool(o.get("key")) + ["\t\tisAvailableInMdx: false"] * bool(o.get("no_mdx"))
        out += [f"\t\tformatString: {o.get('fmt', '0')}"] if "fmt" in o or kind == "int64" else []
        out += [f"\t\tlineageTag: {tag(name, col)}", "\t\tsummarizeBy: none", f"\t\tsourceColumn: {src}"]
        out += [f"\t\tsortByColumn: {q(o['sort'])}"] if "sort" in o else []
        out += ["", "\t\tannotation SummarizationSetBy = User", ""]
    # Only the columns the model uses are read, so a new column upstream can't grow the model unnoticed.
    keep = ", ".join(f'"{c[0]}"' for c in cols)
    return "\n".join(out + [f"\tpartition {q(name)} = m", "\t\tmode: import", "\t\tsource =", "\t\t\t\tlet", "\t\t\t\t\tSource = Sql.Database(LakehouseServer, LakehouseName),",
                            f'\t\t\t\t\tTable = Source{{[Schema="dbo", Item="{source}"]}}[Data],', f"\t\t\t\t\tKept = Table.SelectColumns(Table, {{{keep}}})", "\t\t\t\tin", "\t\t\t\t\tKept", ""])


def what_if_tmdl(name):
    text, dax, cols = WHAT_IF[name]
    out = [f"/// {text}.", f"table {q(name)}", f"\tlineageTag: {tag(name)}", ""]
    for col, kind, fmt, key in cols:
        out += [f"\tcolumn {q(col)}", f"\t\tdataType: {kind}"] + ["\t\tisHidden"] * key + [f"\t\tformatString: {fmt}", f"\t\tlineageTag: {tag(name, col)}", "\t\tsummarizeBy: none", f"\t\tsourceColumn: [{col}]", ""]
    return "\n".join(out + [f"\tpartition {q(name)} = calculated", "\t\tmode: import", f"\t\tsource = {dax}", ""])


def measures_tmdl():
    out = ["/// Home of every measure. It holds no data.", f"table {HOME}", f"\tlineageTag: {tag(HOME)}", ""]
    for name, topic, layer, fmt, text, dax in MEASURES:
        out += [f"\t/// {text}.", f"\tmeasure {q(name)} ="] + ["\t\t\t" + l if l.strip() else "" for l in dax.splitlines()]
        out += [f"\t\tformatString: {fmt}"] if fmt else []
        out += [f"\t\tdisplayFolder: {topic}\\{layer}", f"\t\tlineageTag: {tag(HOME, name)}", ""]
    return "\n".join(out + ["\tcolumn Placeholder", "\t\tdataType: string", "\t\tisHidden", f"\t\tlineageTag: {tag(HOME, 'Placeholder')}", "\t\tsummarizeBy: none", "\t\tsourceColumn: [Placeholder]", "",
                            f"\tpartition {HOME} = calculated", "\t\tmode: import", '\t\tsource = ROW ( "Placeholder", "Measures only" )', ""])


def parts():
    """Every file of the model as {path: text}."""
    names = [HOME, *TABLES, *WHAT_IF]
    rel = []
    for many, col, one in RELATIONSHIPS:
        key = next(c[1] for c in TABLES[one][2] if c[3].get("key"))
        rel += [f"relationship {tag('rel', many, one)}", f"\tfromColumn: {q(many)}.{q(col)}", f"\ttoColumn: {q(one)}.{q(key)}", ""]
    return {
        "definition.pbism": json.dumps({"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/semanticModel/definitionProperties/1.0.0/schema.json", "version": "5.0", "settings": {}}, indent=2),
        ".platform": json.dumps({"$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
                                 "metadata": {"type": "SemanticModel", "displayName": NAME}, "config": {"version": "2.0", "logicalId": tag("model")}}, indent=2),
        "definition/database.tmdl": "database\n\tcompatibilityLevel: 1605\n",
        # Implicit measures are off: a column dragged onto a report can't become an unofficial total.
        "definition/model.tmdl": "\n".join(["model Model", "\tculture: en-US", "\tdefaultPowerBIDataSourceVersion: powerBI_V3", "\tdiscourageImplicitMeasures", "\tsourceQueryCulture: en-US", "",
                                            "annotation __PBI_TimeIntelligenceEnabled = 0", ""] + [f"ref table {q(n)}" for n in names] + [""]),
        # Placeholders. tools/deploy_model.py fills them in, so no address is stored in Git.
        "definition/expressions.tmdl": "\n".join(f'/// {t}\nexpression {n} = "{v}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n\tlineageTag: {tag("expr", n)}\n' for n, v, t in (
            ("LakehouseServer", "SET_ON_DEPLOY", "SQL address of the lakehouse, set on deployment"), ("LakehouseName", "f1_lake", "Lakehouse that holds the business layer"))),
        "definition/relationships.tmdl": "\n".join(rel),
        f"definition/tables/{HOME}.tmdl": measures_tmdl(), **{f"definition/tables/{n}.tmdl": table_tmdl(n) for n in TABLES}, **{f"definition/tables/{n}.tmdl": what_if_tmdl(n) for n in WHAT_IF}}


def docs():
    """The measure catalogue and branching diagrams, generated so they always match the model."""
    out = ["# Measures", "", "Generated by `scripts/build_semantic_model.py`. Don't edit it by hand. The design is explained in [semantic-model.md](semantic-model.md).", "",
           "Arrows run from a measure to the ones built on it. Base measures read columns, derived measures read other measures, and decision measures turn numbers into a call.", ""]
    ident = {n: f"m{i}" for i, n in enumerate(BY_NAME)}
    for topic in dict.fromkeys(m[1] for m in MEASURES):
        group = [m for m in MEASURES if m[1] == topic]
        out += [f"## {topic}", ""]
        links = [(d, m[0]) for m in group for d in calls(m[5])]
        if links:
            used = dict.fromkeys(x for l in links for x in l)
            shape = {BASE: '["{}"]', DERIVED: '("{}")', DECISION: '{{{{"{}"}}}}'}
            out += ["```mermaid", "flowchart LR"] + [f"  {ident[n]}{shape[BY_NAME[n][2]].format(n)}" for n in used] + [f"  {ident[a]} --> {ident[b]}" for a, b in links] + ["```", ""]
        out += ["| Measure | Layer | Meaning | Built on |", "| --- | --- | --- | --- |"]
        out += [f"| {n} | {l[2:]} | {t} | {', '.join(calls(x)) or 'columns'} |" for n, _, l, _, t, x in group] + [""]
    return "\n".join(out)


def build():
    return {**{str((OUT / p).relative_to(ROOT)): t for p, t in parts().items()}, "docs/measures.md": docs()}


if __name__ == "__main__":
    for path, text in build().items():
        f = ROOT / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, newline="\n")
    print(len(MEASURES), "measures,", len(TABLES) + len(WHAT_IF) + 1, "tables")
