"""Each tariff's source_url leads to its price list (#156). Links are checked by hand, not here."""

import json
from pathlib import Path

import pytest

SEED = Path(__file__).resolve().parent.parent / "seed"
# A page that is gone, and one that redirects to the company's home page (2027-01-02).
DEAD = {
    "https://www.sapowernetworks.com.au/industry/pricing-and-tariffs/",
    "https://www.ausnetservices.com.au/electricity/tariffs-and-charges/network-tariffs",
}


@pytest.mark.parametrize("folder", [SEED, SEED / "v1"], ids=["v2", "v1"])
def test_no_source_url_is_a_known_dead_link(folder):
    files = [json.loads(path.read_text(encoding="utf-8")) for path in folder.glob("*.json")]
    links = {tariff["source_url"] for data in files for tariff in data["tariffs"]}
    links |= {data["metadata"].get("source_url") for data in files}
    assert len(files) == 13
    assert not links & DEAD
