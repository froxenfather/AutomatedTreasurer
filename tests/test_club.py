import json

import pytest

from treasurer.club import KEYS, load_club_config


def test_default_config_has_every_key():
    config = load_club_config("data/club_config.json")
    assert all(config[k] for k in KEYS)
    assert config["home_airport"] == "DEN"


def test_missing_value_is_a_clear_error(tmp_path):
    p = tmp_path / "club.json"
    p.write_text(json.dumps({"club_name": "X"}))
    with pytest.raises(ValueError, match="treasurer_cwid"):
        load_club_config(str(p))
