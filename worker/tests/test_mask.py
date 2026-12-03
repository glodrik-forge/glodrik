# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
import base64
import json
from urllib.parse import quote

from glodrik_worker.mask import MASK, Masker
from glodrik_worker.runner import EventFollower

PW = 'b3c0me/p@ss "x"'
KEY = (
    "-----BEGIN OPENSSH PRIVATE KEY-----\n"
    "b3BlbnNzaC1rZXktdjEAAAAABG5vbmUAAAAEbm9uZQAAAAAAAAABAAAAMwAAAAtzc2gtZW\n"
    "QyNTUxOQAAACBb0dJ8xB1Pv4k6lF3m2N9cY0XoQ8rXy5cW1vN2aJbKZwAAAJgx\n"
    "-----END OPENSSH PRIVATE KEY-----\n"
)


def test_masks_plain_and_encoded_forms():
    m = Masker([PW])
    b64 = base64.b64encode(PW.encode()).decode()
    for form in (
        PW,
        json.dumps(PW)[1:-1],
        repr(PW)[1:-1],
        quote(PW, safe=""),
        b64,
        b64.rstrip("="),
        base64.urlsafe_b64encode(PW.encode()).decode(),
    ):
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


def test_no_secrets_leaves_plain_text():
    m = Masker([None, ""])
    ev = {"event": "x", "stdout": "y"}
    assert m.event(ev) == ev and m.text("y") == "y"


def test_event_structure_untouched():
    m = Masker(["ok", PW])
    ev = {
        "event": "runner_on_ok",
        "uuid": "u",
        "counter": 3,
        "stdout": f"ok: [h] => {PW}",
        "event_data": {"host": "h", "res": {"msg": PW, "list": [PW, 1, None], PW: True}},
    }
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


GH = "ghp_" + "a1B2" * 9
JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyMSJ9.c2lnbmF0dXJlLXZhbHVl"


def test_detectors_mask_what_looks_like_a_secret():
    m = Masker([])
    cases = {
        f"token {GH} here": f"token {MASK} here",
        "key AKIAIOSFODNN7EXAMPLE used": f"key {MASK} used",
        f"glpat-{'x' * 20} ok": f"{MASK} ok",
        f"jwt {JWT}": f"jwt {MASK}",
        "Authorization: Bearer abcdefgh12345678": f"Authorization: Bearer {MASK}",
        '"Authorization": "Basic dXNlcjpwYXNzd29yZA=="': f'"Authorization": "Basic {MASK}"',
        "https://deploy:s3cret@git.example.com/x.git": f"https://deploy:{MASK}@git.example.com/x.git",
        "mysql --password=hunter2 -u root": f"mysql --password={MASK} -u root",
        '"ansible_become_password": "hunter2",': f'"ansible_become_password": "{MASK}",',
        '{\\"db_password\\": \\"hunter2\\"}': f'{{\\"db_password\\": \\"{MASK}\\"}}',
        "  api_key: hunter2  ": f"  api_key: {MASK}  ",
        "https://x/?token=abc123&a=b": f"https://x/?token={MASK}&a=b",
    }
    for given, expected in cases.items():
        assert m.text(given) == expected, given


def test_private_key_block_masked():
    out = Masker([]).text(json.dumps({"k": KEY}))
    assert "b3BlbnNzaC1rZXktdjEAAAAA" not in out and "BEGIN OPENSSH PRIVATE KEY" in out and MASK in out


def test_what_isnt_a_secret_stays():
    m = Masker([])
    for text in (
        '"update_password": "always"',
        '"ansible_become_password": "VARIABLE IS NOT DEFINED!"',
        '"password": "VALUE_SPECIFIED_IN_NO_LOG_PARAMETER"',
        '"password": "$masked$"',
        "TASK [Set password: rotate]",
        "password_hash: sha512",
        '"token_validity": 3600',
        "ok: [web1] => basic configuration done",
        "ssh://git@host/x.git",
        "a" * 50_000 + "password",
    ):
        assert m.text(text) == text, text[:60]


def test_event_data_under_a_secrets_name():
    ev = {
        "event": "runner_on_ok",
        "event_data": {
            "res": {
                "db_password": "hunter2",
                "user": "admin",
                "update_password": "always",
                "token": 5,
                "ansible_become_password": "VARIABLE IS NOT DEFINED!",
            }
        },
    }
    assert Masker([]).event(ev)["event_data"]["res"] == {
        "db_password": MASK,
        "user": "admin",
        "update_password": "always",
        "token": 5,
        "ansible_become_password": "VARIABLE IS NOT DEFINED!",
    }


def test_custom_patterns_mask_their_group_or_match():
    m = Masker([], ["CUST-[0-9]{6}", r"pin (\d{4})"])
    assert m.text("id CUST-123456, pin 1234") == f"id {MASK}, pin {MASK}"


def test_check_pattern():
    import pytest

    from glodrik_worker.mask import check_pattern

    with pytest.raises(ValueError, match="matches empty"):
        check_pattern("x*")
    with pytest.raises(ValueError):
        check_pattern("(")
