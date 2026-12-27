"""Power BI project checks: fields exist, no PII is loaded and no data cache is shared.

These read the project files only. They do not open Power BI, so they do not check the
figures it draws.
"""

import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DASHBOARD = ROOT / "dashboard"
TABLES = DASHBOARD / "DeliveryBottleneck.SemanticModel" / "definition" / "tables"
PAGES = DASHBOARD / "DeliveryBottleneck.Report" / "definition" / "pages"
PII_COLUMN = re.compile(
    r"^customer_id$|email|password|fname|lname|street|zip_?code|latitude|longitude"
    r"|customer_(city|state|country|name)"
)


def model_fields() -> dict[str, set[str]]:
    """Columns and measures of each table."""
    fields = {}
    for path in TABLES.glob("*.tmdl"):
        text = path.read_text(encoding="utf-8-sig")
        columns = re.findall(r"^\tcolumn '?([^'\n]+?)'?$", text, re.M)
        measures = re.findall(r"^\tmeasure '?([^'=\n]+?)'? =", text, re.M)
        fields[path.stem] = set(columns) | set(measures)
    return fields


def visual_fields(node) -> set[tuple[str, str]]:
    """Every (table, field) pair a visual refers to."""
    found = set()
    if isinstance(node, dict):
        for kind in ("Column", "Measure"):
            if isinstance(node.get(kind), dict) and "Property" in node[kind]:
                table = node[kind]["Expression"]["SourceRef"]["Entity"]
                found.add((table, node[kind]["Property"]))
        node = list(node.values())
    if isinstance(node, list):
        for child in node:
            found |= visual_fields(child)
    return found


def test_visuals_use_fields_that_exist():
    fields = model_fields()
    visuals = list(PAGES.rglob("visual.json"))
    assert len(visuals) >= 20
    used = set()
    for path in visuals:
        used |= visual_fields(json.loads(path.read_text(encoding="utf-8-sig")))
    assert len(used) >= 15
    assert {(t, f) for t, f in used if f not in fields.get(t, set())} == set()


def test_model_loads_no_pii():
    names = {name for fields in model_fields().values() for name in fields}
    assert "customer_segment" in names
    assert [name for name in names if PII_COLUMN.search(name)] == []


def test_loaded_columns_exist_in_the_exports():
    if not (ROOT / "data" / "processed" / "powerbi").exists():
        pytest.skip("run src/07_export_powerbi.py first")
    for path in TABLES.glob("*.tmdl"):
        text = path.read_text(encoding="utf-8-sig")
        source = re.search(r'ProjectFolder & "([^"]+)"', text).group(1)
        kept = re.search(r"SelectColumns\(Headers, \{([^}]+)\}", text).group(1)
        with open(ROOT / source.replace("\\", "/"), encoding="utf-8-sig") as file:
            header = set(file.readline().strip().split(","))
        assert set(re.findall(r'"([^"]+)"', kept)) <= header, path.stem


def test_power_bi_data_cache_is_not_tracked():
    # .pbi/cache.abf holds a copy of all loaded rows.
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "dashboard"],
        cwd=ROOT, capture_output=True, text=True,
    )
    if result.returncode != 0:
        pytest.skip("not a git checkout")
    assert [f for f in result.stdout.splitlines() if "/.pbi/" in f or f.endswith(".abf")] == []
