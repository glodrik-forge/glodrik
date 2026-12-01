# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
import base64
import json
from urllib.parse import quote

from glodrik_worker.mask import MASK, Masker
from glodrik_worker.runner import EventFollower

PW = 'b3c0me/p@ss "x"'
KEY = ("-----BEGIN OPENSSH PRIVATE KEY-----\n"
       "b3BlbnNzaC1rZXktdjEAAAAABG5vbmUAAAAEbm9uZQAAAAAAAAABAAAAMwAAAAtzc2gtZW\n"
       "QyNTUxOQAAACBb0dJ8xB1Pv4k6lF3m2N9cY0XoQ8rXy5cW1vN2aJbKZwAAAJgx\n"
       "-----END OPENSSH PRIVATE KEY-----\n")


def test_masks_plain_and_encoded_forms():
    m = Masker([PW])
    b64 = base64.b64encode(PW.encode()).decode()
    for form in (PW, json.dumps(PW)[1:-1], repr(PW)[1:-1], quote(PW, safe=""), b64, b64.rstrip("="),
                 base64.urlsafe_b64encode(PW.encode()).decode()):
        out = m.text(f"before {form} after")
        assert out == f"before {MASK} after", form


def test_masks_key_lines():
    m = Masker([KEY])
    line = KEY.splitlines()[1]
    assert line not in m.text(f"got: {line}")
    assert "BEGIN OPENSSH PRIVATE KEY" in m.text(KEY.splitlines()[0])  # headers aren't secret


def test_longest_match_wins():
    m = Masker(["abcd", "abcdefgh"])
    assert m.text("xabcdefghx") == f"x{MASK}x"


def test_no_secrets_is_a_no_op():
    m = Masker([None, ""])
    ev = {"event": "x", "stdout": "y"}
    assert not m and m.event(ev) is ev and m.text("y") == "y"


def test_event_structure_untouched():
    m = Masker(["ok", PW])
    ev = {"event": "runner_on_ok", "uuid": "u", "counter": 3, "stdout": f"ok: [h] => {PW}",
          "event_data": {"host": "h", "res": {"msg": PW, "list": [PW, 1, None], PW: True}}}
    out = m.event(ev)
    assert out["event"] == "runner_on_ok"
    assert out["stdout"] == f"{MASK}: [h] => {MASK}"
    assert out["event_data"] == {"host": "h", "res": {"msg": MASK, "list": [MASK, 1, None], MASK: True}}
    assert PW not in json.dumps(out)


def test_follower_masks_before_callback(tmp_path):
    (tmp_path / "1-a.json").write_text(json.dumps({"event": "e", "counter": 1, "stdout": PW}))
    got = []
    f = EventFollower(tmp_path, got.append, Masker([PW]))
    f.poll()
    assert got == f.events == [{"event": "e", "counter": 1, "stdout": MASK}]
