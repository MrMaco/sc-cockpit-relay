"""The links to the outside: what may go out (share.py), Discord, the RSI org and the webhook."""
import json
import socket
import struct
import threading

import pytest

from bridge import config, settings
from bridge.plugins import Host, known
from bridge.plugins import share
from bridge.plugins.links.discord import ipc
from bridge.plugins.sources.rsi import parse
from bridge.plugins.links.webhook import body, is_discord
from test_setup import call, env, server  # noqa: F401  (fixtures)

SEATED = {"sc_seated": 1, "sc_ship_label": "Gatac Hyūn", "sc_master_mode": "SCM", "sc_landed": 1,
          "sc_op_mode": "mining", "sc_location": "Area18 › Stanton", "sc_org": "TEST"}


def test_share_sends_only_what_you_chose_and_never_your_handle():
    assert share.what(SEATED, ["ship", "doing"]) == {"ship": "Gatac Hyūn", "doing": "SCM · mining · landed"}
    assert share.what(SEATED, []) == {}
    got = share.what(dict(SEATED, sc_ship_label="Manuel_W's Hyun"), ["ship", "location", "org"], 1000, handle="manuel_w")
    assert "manuel_w" not in json.dumps(got).lower() and got["location"] == "Area18 › Stanton" and got["org"] == "TEST"
    assert share.doing({"sc_on_foot": 1}) == "On foot"
    assert share.doing(dict(SEATED, sc_qt_state="TRAVELING", sc_qt_dest="Daymar")) == "Quantum to Daymar"
    assert share.check_share(["ship", "handle", "doing"]) == ["ship", "doing"]      # no such item as your handle


def test_discord_activity_and_where_the_socket_is(tmp_path):
    act = ipc.activity({"ship": "Gatac Hyūn", "doing": "SCM", "since": 1700000000})
    assert act["details"] == "Gatac Hyūn" and act["state"] == "SCM" and act["timestamps"] == {"start": 1700000000}
    assert ipc.activity({}) is None
    (tmp_path / "app" / "com.discordapp.Discord").mkdir(parents=True)
    (tmp_path / "app" / "com.discordapp.Discord" / "discord-ipc-0").write_text("")
    (tmp_path / "discord-ipc-1").write_text("")
    found = ipc.candidates({"XDG_RUNTIME_DIR": str(tmp_path)}, windows=False)
    assert found[0].endswith("com.discordapp.Discord/discord-ipc-0") and found[1].endswith("/discord-ipc-1")
    assert ipc.candidates({}, windows=True)[0] == r"\\.\pipe\discord-ipc-0"


def fake_discord(path, seen):
    """A Discord app on a socket: READY on the hello, an answer per SET_ACTIVITY."""
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(path))
    srv.listen(1)

    def serve():
        conn, _ = srv.accept()
        with conn:
            while True:
                head = conn.recv(8)
                if len(head) < 8:
                    return
                op, n = struct.unpack("<II", head)
                data = json.loads(conn.recv(n) or b"{}")
                seen.append((op, data))
                if op == ipc.OP_CLOSE:
                    return
                reply = {"evt": "READY", "data": {"v": 1}} if op == ipc.OP_HANDSHAKE else {"cmd": "SET_ACTIVITY", "nonce": data.get("nonce")}
                conn.sendall(ipc.pack(ipc.OP_FRAME, reply))
    threading.Thread(target=serve, daemon=True).start()
    return srv


def test_discord_client_talks_the_protocol(tmp_path):
    path = tmp_path / "discord-ipc-0"
    seen = []
    srv = fake_discord(path, seen)
    c = ipc.Client("123456789", places=[str(path)])
    assert c.connect() == "discord-ipc-0"
    c.set_activity({"details": "Gatac Hyūn"})
    c.set_activity(None)
    c.close()
    srv.close()
    assert seen[0] == (ipc.OP_HANDSHAKE, {"v": 1, "client_id": "123456789"})
    assert seen[1][1]["cmd"] == "SET_ACTIVITY" and seen[1][1]["args"]["activity"] == {"details": "Gatac Hyūn"}
    assert seen[2][1]["args"]["activity"] is None
    with pytest.raises(ipc.DiscordError, match="Application ID"):
        ipc.Client("").connect()


def host(cfg, handle="Manuel_W"):
    return Host(cfg=cfg, engine=None, lock=threading.Lock(), publish=lambda v, once=False: None,
                set_input=lambda n, v: v, identity=lambda: {"handle": handle, "source": "telemetry"})


def test_discord_plugin_changes_the_status_at_most_every_15_s(monkeypatch):
    cfg = config.load("/nonexistent.yaml")
    cfg["discord"]["app_id"] = "123"
    sent = []

    class Fake:
        def __init__(self, app_id):
            self.connected, self.place = False, "discord-ipc-0"

        def connect(self):
            self.connected = True
            return self.place

        def set_activity(self, act):
            sent.append(act)

        def close(self):
            self.connected = False

    monkeypatch.setattr(ipc, "Client", Fake)
    p = known()["discord"](host(cfg))
    p.values(dict(SEATED, sc_connected=1), False)
    p.step(1000.0)
    assert sent[-1]["details"] == "Gatac Hyūn" and "Manuel" not in json.dumps(sent)
    p.values({"sc_master_mode": "NAV", "sc_landed": 0, "sc_op_mode": "none"}, False)
    p.step(1005.0)
    assert len(sent) == 1                                   # changed, but within 15 s
    p.step(1016.0)
    assert len(sent) == 2 and sent[-1]["state"] == "NAV"
    p.values({"sc_connected": 0}, False)
    p.down_at = 0.0                                         # the game is gone long enough
    p.step(1100.0)
    assert sent[-1] is None and p.client is None            # cleared, and Discord let go


PAGE = '''<div class="main-org right-col visibility-V"><div class="inner">
<a href="/orgs/TESTORG"><img src="x"></a>
<p class="entry"><a href="/orgs/TESTORG" class="value">Test &amp; Org</a></p>
<p class="entry"><span class="label">Spectrum Identification (SID)</span> <strong class="value">TESTORG</strong></p>
<p class="entry"><span class="label">Organization rank</span> <strong class="value">Pilot</strong></p></div></div>'''


def test_rsi_reads_the_main_org_and_respects_a_hidden_one():
    assert parse(PAGE) == {"sid": "TESTORG", "name": "Test & Org", "rank": "Pilot"}
    assert parse(PAGE.replace("visibility-V", "visibility-R")) == {}
    assert parse("<html>no org</html>") == {}


def test_webhook_body_and_queue():
    assert is_discord("https://discord.com/api/webhooks/1/abc") and not is_discord("https://example.org/hook")
    d = json.loads(body("https://discord.com/api/webhooks/1/abc", "dead", {"ship": "Gatac Hyūn"}))
    assert d["content"] == "**You died** · Gatac Hyūn" and d["allowed_mentions"] == {"parse": []}
    g = json.loads(body("https://example.org/hook", "contract_done", {"ship": "Gatac Hyūn"}, 0))
    assert g["event"] == "contract_done" and g["ship"] == "Gatac Hyūn" and g["app"] == "sc-cockpit-relay"

    cfg = config.load("/nonexistent.yaml")
    cfg["webhook"].update(url="https://example.org/hook", events=["dead", "contract_done"], share=["ship"])
    w = known()["webhook"](host(cfg))
    w._thread = object()                                    # as if started (no real thread here)
    w.values(dict(SEATED, sc_connected=1, sc_contract_done=1, sc_contract_total=2), False)
    w.values({"sc_last_event": "dead"}, True)
    w.values({"sc_last_event": "dead"}, False)              # every frame has the last event: not again
    w.values({"sc_contract_done": 2}, False)
    assert [q["event"] for q in w.queue] == ["dead", "contract_done"]
    answers = iter([503, 204])
    w.flush(0.0, sender=lambda url, data: next(answers))    # dead: 503, contract_done: 204
    assert [q["event"] for q in w.queue] == ["dead"] and w.queue[0]["next"] == 5.0 and w.sent == 1
    w.flush(1.0, sender=lambda url, data: 500)              # not yet: waits until 5 s
    assert w.queue[0]["tries"] == 1
    w.flush(6.0, sender=lambda url, data: 404)              # the address refuses: given up
    assert not w.queue and w.failed == 1 and "example.org" not in w.last


def test_the_window_never_shows_the_webhook_address_and_checks_the_app_id():
    cfg = config.load("/nonexistent.yaml")
    cfg["webhook"]["url"] = "https://discord.com/api/webhooks/1/tok3n"
    d = settings.describe(cfg)
    assert "tok3n" not in json.dumps(d)
    assert next(s for s in d["plugins"]["webhook"] if s["path"] == "webhook.url")["set"] is True
    with pytest.raises(ValueError):
        settings.coerce("discord.app_id", "my app")
    assert settings.coerce("discord.app_id", "123456789012345678") == "123456789012345678"
    assert settings.coerce("discord.share", ["org", "ship"]) == ["ship", "org"]
    assert config._hide_secrets("    url: https://discord.com/api/webhooks/1/secret") == "    url: <hidden>"


def test_the_window_tries_a_link_only_when_it_is_set_up(server):  # noqa: F811
    tok = {"X-Setup-Token": server.token}
    code, _, b = call(server, "/api/webhook/test", {}, tok)
    assert code == 400 and b"no address" in b
    code, _, b = call(server, "/api/discord/test", {}, tok)
    assert code == 400 and b"Application ID" in b
    assert call(server, "/api/webhook/test", {})[0] == 403
