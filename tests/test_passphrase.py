"""Star Citizen 5.0's telemetry passphrase: read from the game's profile, sent as 'authorization: Bearer …',
read again when the game refuses it, and never in a log."""
import logging
import os
import threading
import time
from concurrent import futures

import pytest
from google.protobuf import json_format

from bridge import gameactions
from bridge.passphrase import ATTRIBUTES, MAX_LENGTH, Passphrase, from_attributes, from_user_cfg, profile_attribute
from bridge.telemetry import SERVICE, TelemetryClient
from conftest import load_capture
from test_gameactions import ACTIONS, FakeGame, schema_50
from test_telemetry import clamp

SECRET = "amber-falcon-quietly-orbits-7"


def write_profile(channel, passphrase, enabled="1"):
    path = channel.joinpath(*ATTRIBUTES)
    path.parent.mkdir(parents=True, exist_ok=True)
    attrs = [("Resolution", "-1"), ("GameTelemetryEnabled", enabled)]
    if passphrase is not None:
        attrs.append(("GameTelemetryPassphrase", passphrase))
    body = "".join(f' <Attr name="{n}" value="{v}"/>\n' for n, v in attrs)
    path.write_text(f'<Attributes Version="35">\n{body}</Attributes>\n', encoding="utf-8")
    st = path.stat()                       # a new time, also within the same tick of the clock
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    return path


@pytest.fixture
def channel(tmp_path):
    d = tmp_path / "PTU"
    d.mkdir()
    return d


# ---------------------------------------------------------------- reading
def test_profile_attributes(channel):
    path = write_profile(channel, SECRET)
    assert from_attributes(path) == SECRET
    assert profile_attribute(path, "GameTelemetryEnabled") == "1"
    assert profile_attribute(path, "Nothing") is None
    assert from_attributes(channel / "missing.xml") == "" and profile_attribute(channel / "x.xml", "a") is None
    (channel / "broken.xml").write_text("<Attributes><Attr", encoding="utf-8")
    assert from_attributes(channel / "broken.xml") == ""


def test_user_cfg(channel):
    (channel / "user.cfg").write_text("r_displayInfo = 0\nserver.game.telemetry.passphrase = typed-by-hand ; mine\n")
    assert from_user_cfg(channel / "user.cfg") == "typed-by-hand"
    assert from_user_cfg(channel / "nothing.cfg") == ""


def test_where_it_comes_from(channel):
    p = Passphrase("", lambda: channel)
    assert p.get() == "" and p.metadata() is None and p.source == ""              # 4.x: nothing extra
    (channel / "user.cfg").write_text("server.game.telemetry.passphrase = from-user-cfg\n")
    assert p.get() == "from-user-cfg" and p.source == "user.cfg"
    write_profile(channel, SECRET)                                                # the profile comes first
    assert p.metadata() == [("authorization", f"Bearer {SECRET}")]
    assert "profile" in p.source
    assert Passphrase("pasted-in-config", lambda: channel).get() == "pasted-in-config"   # config.yaml first
    assert Passphrase("", lambda: None).get() == ""                               # no game folder (yet)


def test_regenerated_in_the_game(channel):
    write_profile(channel, SECRET)
    p = Passphrase("", lambda: channel)
    assert p.get() == SECRET
    write_profile(channel, "a-brand-new-one")
    assert p.get() == "a-brand-new-one"


def test_what_cannot_be_sent_is_ignored(channel, caplog):
    write_profile(channel, "x" * (MAX_LENGTH + 1))
    with caplog.at_level(logging.WARNING):
        assert Passphrase("", lambda: channel).get() == ""
        assert Passphrase("tab\tinside", lambda: channel).get() == ""
    assert "cannot be sent" in caplog.text


def test_never_in_a_log(channel, caplog):
    write_profile(channel, SECRET)
    p = Passphrase("", lambda: channel)
    with caplog.at_level(logging.DEBUG):
        p.get()
        p.refused()
        write_profile(channel, None)
        p.refused()
    assert SECRET not in caplog.text and SECRET not in repr(p)
    assert "switch Game Telemetry on" in caplog.text


# ---------------------------------------------------------------- the stream
def auth_server(schema, frames, expected):
    """A game that wants 'authorization: Bearer <expected[0]>'; expected is a list, so a test can regenerate."""
    seen = []

    def stream(request, context):
        got = dict(context.invocation_metadata()).get("authorization")
        seen.append(got)
        if got != f"Bearer {expected[0]}":
            context.abort(grpc.StatusCode.UNAUTHENTICATED, "Invalid unauthenticated peer.")
        for f in frames:
            yield json_format.ParseDict(clamp({k: v for k, v in f.items() if k != "_t"}), schema.response_cls())
            time.sleep(0.01)

    handler = grpc.method_handlers_generic_handler(SERVICE, {
        "TelemetryStream": grpc.unary_stream_rpc_method_handler(
            stream, request_deserializer=schema.request_cls.FromString,
            response_serializer=lambda m: m.SerializeToString())})
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=2))
    server.add_generic_rpc_handlers((handler,))
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    return server, port, seen


grpc = pytest.importorskip("grpc")


def test_stream_sends_the_passphrase_and_follows_a_new_one(live_schema, channel, caplog):
    frames = load_capture("recording_hyun.jsonl.gz")[:5]
    expected = ["old-passphrase"]
    server, port, seen = auth_server(live_schema, frames, expected)
    write_profile(channel, "old-passphrase")
    got = []
    first, second = threading.Event(), threading.Event()

    def on_frame(frame, now):
        got.append(frame)
        (second if first.is_set() else first).set()

    p = Passphrase("", lambda: channel)
    client = TelemetryClient(live_schema, f"127.0.0.1:{port}", on_frame, lambda up: None, reconnect_s=0.3,
                             passphrase=p)
    try:
        with caplog.at_level(logging.INFO):
            client.start()
            assert first.wait(10) and seen[0] == "Bearer old-passphrase"
            time.sleep(0.3)                                    # the stream of 5 frames ends; the client reconnects
            expected[0] = "new-passphrase"                     # Regenerate in the game's options
            time.sleep(0.8)
            assert seen[-1] == "Bearer old-passphrase"         # refused: the profile still has the old one
            got.clear()
            write_profile(channel, "new-passphrase")           # the game saves its profile
            deadline = time.time() + 10
            while not got and time.time() < deadline:
                time.sleep(0.05)
            assert got and seen[-1] == "Bearer new-passphrase"
        assert "refuses the telemetry passphrase" in caplog.text
        assert "new-passphrase" not in caplog.text and "old-passphrase" not in caplog.text
    finally:
        client.stop()
        client.join(timeout=3)
        server.stop(0)


# ---------------------------------------------------------------- the actions
def test_actions_carry_the_passphrase(tmp_path, channel):
    write_profile(channel, SECRET)
    schema = schema_50(tmp_path)
    game = FakeGame(schema, ACTIONS)
    ga = gameactions.GameActions(schema, "127.0.0.1:2942", channel_factory=game,
                                 passphrase=Passphrase("", lambda: channel))
    assert ga.refresh(tries=1) == 3
    assert ga.trigger("v_lights")
    assert game.metadata == [[("authorization", f"Bearer {SECRET}")]] * 2


class Refused(Exception):
    def code(self):
        return grpc.StatusCode.UNAUTHENTICATED


def test_actions_refused_read_the_passphrase_again(tmp_path, channel, caplog):
    schema = schema_50(tmp_path)
    game = FakeGame(schema, ACTIONS)
    ga = gameactions.GameActions(schema, "127.0.0.1:2942", channel_factory=game,
                                 passphrase=Passphrase("", lambda: channel))
    ga.refresh(tries=1)

    def refuse(req, timeout=None, metadata=None):
        raise Refused("Invalid unauthenticated peer.")
    ga._trigger = refuse
    with caplog.at_level(logging.WARNING):
        assert not ga.trigger("v_lights")
    assert "switch Game Telemetry on" in caplog.text and "TriggerGameAction v_lights failed" not in caplog.text


# ---------------------------------------------------------------- capture.py
def test_capture_sends_the_passphrase_and_never_prints_it(live_schema, channel, monkeypatch, capsys, tmp_path):
    """capture.py reads the passphrase where the bridge does (a 5.0 game refuses a recording without it)."""
    import sys

    import capture
    from bridge import config
    from conftest import SCHEMA

    frames = load_capture("recording_hyun.jsonl.gz")[:3]
    server, port, seen = auth_server(live_schema, frames, [SECRET])
    write_profile(channel, SECRET)
    monkeypatch.setattr(config, "game_dir", lambda cfg: channel)
    out = tmp_path / "rec.jsonl"
    monkeypatch.setattr(sys, "argv", ["capture.py", "--channel", "PTU", "--desc", str(SCHEMA),
                                      "--addr", f"127.0.0.1:{port}", "--seconds", "5", "--out", str(out)])
    try:
        capture.main()
    finally:
        server.stop(0)
    assert seen == [f"Bearer {SECRET}"]
    assert len(out.read_text().splitlines()) == 3
    printed = capsys.readouterr()
    assert "passphrase from the game's profile" in printed.err
    assert SECRET not in printed.out + printed.err + out.read_text()
