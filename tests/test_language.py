"""Every text a user can see has a Czech translation, and the translations fit their texts."""

import ast
import json
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

import satlapse
from satlapse.pipeline import GONE
from satlapse.sources import SOURCES
from satlapse.views import VIEWS
from satlapse.web.app import BUSY, MODES

ROOT = Path(satlapse.__file__).parent
STATIC = ROOT / "web" / "static"
CS = json.loads((STATIC / "lang" / "cs.json").read_text(encoding="utf-8"))
# The same in every language: names, symbols and formats.
SAME = {"satlapse", "EN", "CZ", "English", "Čeština", "MP4", "WebP", "GIF", "HD", "Full HD", "Studio", "–", "?", "1", "2",
        "3", "4", "5", ".", "github.com/kcow3/satlapse"}
PLACEHOLDER = re.compile(r"\{(\w+)\}")


class Texts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found, self.skip = set(), 0

    def handle_starttag(self, tag, attrs):
        self.skip += tag in ("script", "title")
        self.found |= {v for k, v in attrs if k in ("aria-label", "data-tip", "data-help", "placeholder") and v}

    def handle_endtag(self, tag):
        self.skip -= tag in ("script", "title")

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.found.add(" ".join(data.split()))


def page_texts() -> set[str]:
    p = Texts()
    p.feed((STATIC / "index.html").read_text(encoding="utf-8"))
    return p.found


def script_texts() -> set[str]:
    out = set()
    for path in (STATIC / "js").glob("*.js"):
        if path.name != "i18n.js":
            out |= set(re.findall(r"\bt\('((?:[^'\\]|\\.)+)'", path.read_text(encoding="utf-8")))
    return out | {"clear frames", "months", "years"}  # units named by the estimate


def server_texts() -> set[str]:
    """Messages the server sends to the page, with {} for the values in them."""
    out = {"Coordinates", "Search by Nominatim, © OpenStreetMap contributors", BUSY, GONE}
    for x in [*SOURCES.values(), *VIEWS.values()]:
        out |= {getattr(x, k) for k in ("name", "summary", "explain") if hasattr(x, k)}
    for v in VIEWS.values():
        out |= {v.legend.left, v.legend.right} if v.legend else set()
    for m in MODES.values():
        out |= set(m.values())
    calls = {"RunError", "SearchError", "GeocodeError", "BadCoordinates", "ExportError", "_error", "_msg"}
    for path in ROOT.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") in calls:
                for arg in node.args:
                    if isinstance(arg, ast.JoinedStr):
                        out.add("".join(p.value if isinstance(p, ast.Constant) else "{}" for p in arg.values))
                    elif isinstance(arg, ast.Constant) and isinstance(arg.value, str) and " " in arg.value:
                        out.add(arg.value)
    return out


def blank(text: str) -> str:
    return PLACEHOLDER.sub("{}", text)


def test_the_page_is_translated():
    assert not sorted((page_texts() | script_texts()) - SAME - set(CS["page"]))


def test_server_messages_are_translated():
    known = {blank(k) for k in CS["server"]} | {"Sentinel-2", "Landsat"}
    assert not sorted(server_texts() - known)


def test_no_translation_is_left_over():
    assert not sorted(set(CS["page"]) - page_texts() - script_texts())


@pytest.mark.parametrize("part", ["page", "server"])
def test_translations_fit_their_texts(part):
    for en, cs in CS[part].items():
        forms = cs if isinstance(cs, dict) else {"other": cs}
        if isinstance(cs, dict):
            assert set(cs) == {"one", "few", "other"} and "{n}" in en, en
        for text in forms.values():
            assert set(PLACEHOLDER.findall(text)) <= set(PLACEHOLDER.findall(en)), en
            assert set(PLACEHOLDER.findall(forms["other"])) == set(PLACEHOLDER.findall(en)), en
            assert '"' not in text, en  # they are also put in HTML attributes
            assert en.count("<b>") == text.count("<b>") == text.count("</b>"), en
            assert en.count("\n") == text.count("\n"), en
