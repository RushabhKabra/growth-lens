"""Buyer deck: one .pptx per retailer, opens in Keynote and PowerPoint, buyer-safe numbers only."""
import re
import zipfile

import pytest
from fastapi.testclient import TestClient
from lxml import etree
from pptx import Presentation

from api.main import app
from growthlens import deck

client = TestClient(app)
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"

# Words that only appear with our own economics: decks get forwarded, so none may reach the file.
INTERNAL = re.compile(r"\bROI\b|break[- ]?even|our net|net margin|our margin|trade spend|funding|"
                      r"year1|COGS|cost of goods|profit to us", re.I)


@pytest.fixture(scope="module")
def decks(tmp_path_factory):
    d = tmp_path_factory.mktemp("decks")
    return {b: deck.build(b, d / f"{b}.pptx") for b in deck.banners()}


def all_text(path):
    prs = Presentation(path)
    out = []
    for s in prs.slides:
        for sh in s.shapes:
            if sh.has_text_frame:
                out.append(sh.text_frame.text)
            if sh.has_table:
                out += [c.text for r in sh.table.rows for c in r.cells]
            if sh.has_chart:
                ch = sh.chart
                out += [str(c) for c in ch.plots[0].categories]
                out += [ch.chart_title.text_frame.text] if ch.has_title else []
        if s.has_notes_slide:
            out.append(s.notes_slide.notes_text_frame.text)
    return "\n".join(out)


def test_every_retailer_gets_eight_slides(decks):
    assert len(decks) == 4
    for b, path in decks.items():
        prs = Presentation(path)
        assert len(prs.slides) == 8, b
        assert b in all_text(path), b


def test_opens_in_keynote(decks):
    """Keynote rejects a deck whose notes master isn't listed in presentation.xml."""
    for b, path in decks.items():
        with zipfile.ZipFile(path) as z:
            pres = etree.fromstring(z.read("ppt/presentation.xml"))
        kids = [c.tag for c in pres]
        assert P + "notesMasterIdLst" in kids, b
        assert kids.index(P + "sldMasterIdLst") < kids.index(P + "notesMasterIdLst") < kids.index(P + "sldIdLst")
        assert "type" not in pres.find(P + "sldSz").attrib


def test_no_internal_economics_anywhere(decks):
    for b, path in decks.items():
        hits = INTERNAL.findall(all_text(path))
        assert not hits, f"{b}: {hits}"


def test_asks_are_up_to_three_and_specific(decks):
    for b in decks:
        a = deck.asks(deck.gather(b))
        assert 1 <= len(a) <= 3, b
        titles = [headline for headline, _ in a]
        assert len(set(titles)) == len(titles)
        for t in titles:   # never "English Muffins and English Muffins"
            words = t.split(" and ")
            assert len(words) == len(set(words)), t


def test_unknown_retailer_refused():
    with pytest.raises(ValueError):
        deck.gather("Nowhere Mart")
    r = client.get("/api/deck", params={"banner": "Nowhere Mart"})
    assert r.status_code == 400


def test_endpoint_downloads_a_pptx():
    r = client.get("/api/deck", params={"banner": "ValuMax"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument.presentationml")
    assert 'filename="buyer_deck_valumax_' in r.headers["content-disposition"]
    assert r.content[:2] == b"PK"
