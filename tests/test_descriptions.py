"""Edit descriptions: what is found, removed and added (the real web/descriptions.js, run in Node)."""
import json
import os
import shutil
import subprocess

import pytest

JS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "descriptions.js")
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs Node")

OLD = "25% off for black friday"
NEW = "20% off christmas special"


def js(expression, **values):
    code = ("const LOS = {}; new Function('LOS', require('fs').readFileSync(process.argv[1], 'utf8'))(LOS);"
            "const v = JSON.parse(process.argv[2]), T = LOS.descText;"
            f"console.log(JSON.stringify({expression}));")
    r = subprocess.run(["node", "-e", code, JS, json.dumps(values)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def remove(text, lines=(), phrase=""):
    return js("T.removeText(v.text, new Set(v.lines), v.phrase)", text=text, lines=list(lines), phrase=phrase)


def test_old_offer_is_swapped_for_the_new_one_only_where_it_was():
    out = js("v.texts.map(t => T.addText(T.removeText(t, new Set([v.old]), '').text, v.add, 'start').text)",
             texts=[f"{OLD}\n\nTiger print.\n\nA4 to A1.", "Leopard print."], old=OLD, add=NEW)
    assert out == [f"{NEW}\n\nTiger print.\n\nA4 to A1.", f"{NEW}\n\nLeopard print."]


def test_shared_lines_and_one_off_offers_are_found_offers_first():
    found = js("T.foundLines(v.texts)", texts=[
        "Tiger.\n\nPrinted on 260gsm paper.", "Lion.\r\n\r\nprinted on  260gsm paper.", f"{OLD}\n\nZebra.", "---\n---", "---"])
    assert [(f["text"], f["count"]) for f in found] == [(OLD, 1), ("Printed on 260gsm paper.", 2)]


def test_a_listing_without_the_text_is_untouched():
    text = "  Tiger.\n\n\n\nLion.  \n"
    assert remove(text, [OLD], OLD) == {"text": text, "changed": False}


def test_other_spacing_is_kept_when_a_line_goes():
    assert remove(f"Tiger.\n\n\nLion.\n\n{OLD}\n\nZebra.", [OLD])["text"] == "Tiger.\n\n\nLion.\n\nZebra."
    assert remove(f"Tiger.\n\n{OLD}", [OLD])["text"] == "Tiger."


@pytest.mark.parametrize("line, phrase, left", [
    ("25% OFF for Black Friday! Lovely tiger print.", OLD, "Lovely tiger print."),
    ("Lovely print. 25% off for black friday!", OLD, "Lovely print."),
    ("Our big sale print", "sale", "Our big print"),
    ("Wholesale welcome", "sale", "Wholesale welcome"),
    ("125% off for black friday", OLD, "125% off for black friday"),
    ("What a (great) print", "(great)", "What a print"),
])
def test_typed_words_are_removed_as_whole_words(line, phrase, left):
    assert remove(line, phrase=phrase)["text"] == left


def test_text_already_there_is_not_added_twice():
    text = f"{NEW}\n\nTiger."
    assert js("T.addText(v.text, v.add, 'start')", text=text, add=NEW) == {"text": text, "changed": False}


def test_add_at_the_end_and_to_an_empty_description():
    assert js("T.addText('Tiger.\\n', v.add, 'end').text", add=NEW) == f"Tiger.\n\n{NEW}"
    assert js("T.addText('', v.add, 'end').text", add=NEW) == NEW
