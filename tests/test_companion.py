import json

import httpx

from bridge.plugins.links.companion.client import CompanionClient, InputPoller, parse_value


class FakeCompanion:
    """Fake Companion API: keeps custom variables; unknown names give 404."""

    def __init__(self, names=()):
        self.vars = {n: "" for n in names}
        self.posts = []
        self.up = True

    def handler(self, request: httpx.Request) -> httpx.Response:
        if not self.up:
            raise httpx.ConnectError("gone", request=request)
        parts = request.url.path.split("/")
        name = parts[3]
        if name not in self.vars:
            return httpx.Response(404, text="Not found")
        if request.method == "POST":
            value = json.loads(request.content)
            self.vars[name] = value
            self.posts.append((name, value))
            return httpx.Response(200, text="ok")
        return httpx.Response(200, text=str(self.vars[name]))


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def client(fake, clock, rate=10):
    return CompanionClient(transport=httpx.MockTransport(fake.handler), clock=clock, max_rate_hz=rate)


def test_only_changes_are_sent():
    fake, clock = FakeCompanion(["sc_gear", "sc_speed"]), Clock()
    c = client(fake, clock)
    c.update({"sc_gear": 1, "sc_speed": 100})
    assert c.flush() == 2
    clock.t = 1
    c.update({"sc_gear": 1, "sc_speed": 100})
    assert c.flush() == 0
    c.update({"sc_speed": 101})
    assert c.flush() == 1 and fake.vars["sc_speed"] == 101


def test_rate_limit_sends_latest_value():
    fake, clock = FakeCompanion(["sc_speed"]), Clock()
    c = client(fake, clock, rate=10)
    c.update({"sc_speed": 1})
    c.flush()
    clock.t = 0.05
    c.update({"sc_speed": 2})
    assert c.flush() == 0             # too fast
    c.update({"sc_speed": 3})
    clock.t = 0.11
    assert c.flush() == 1 and fake.vars["sc_speed"] == 3
    assert [v for _, v in fake.posts] == [1, 3]


def test_text_and_numbers_keep_their_type():
    fake, clock = FakeCompanion(["sc_ship", "sc_h2_pct"]), Clock()
    c = client(fake, clock)
    c.update({"sc_ship": 'GAMA "Hyun"', "sc_h2_pct": 99})
    c.flush()
    assert fake.vars == {"sc_ship": 'GAMA "Hyun"', "sc_h2_pct": 99}


def test_missing_variable_is_skipped_and_retried():
    fake, clock = FakeCompanion(["sc_gear"]), Clock()
    c = client(fake, clock)
    c.update({"sc_gear": 1, "sc_new": 5})
    c.flush()
    assert "sc_new" in c.missing and fake.vars["sc_gear"] == 1
    fake.vars["sc_new"] = ""         # the user creates it
    clock.t = 10
    assert c.flush() == 0             # still within the waiting time
    clock.t = 31
    assert c.flush() == 1 and fake.vars["sc_new"] == 5 and not c.missing


def test_unreachable_then_resync():
    fake, clock = FakeCompanion(["sc_gear", "sc_lights"]), Clock()
    c = client(fake, clock)
    c.update({"sc_gear": 1, "sc_lights": 1})
    c.flush()
    fake.up = False
    clock.t = 1
    c.update({"sc_gear": 0})
    assert c.flush() == 0 and c.reachable is False
    fake.up = True
    fake.vars = {"sc_gear": "", "sc_lights": ""}   # Companion restarted: everything empty
    clock.t = 4
    c.flush()
    assert c.reachable is True
    clock.t = 5
    c.flush()                         # everything again, also what did not change
    assert fake.vars == {"sc_gear": 0, "sc_lights": 1}


def test_send_once_is_not_resent():
    fake, clock = FakeCompanion(["sc_caution_ack"]), Clock()
    c = client(fake, clock)
    fake.vars["sc_caution_ack"] = 1
    c.send_once({"sc_caution_ack": 0})
    c.flush()
    assert fake.vars["sc_caution_ack"] == 0
    fake.vars["sc_caution_ack"] = 1    # the user acknowledges
    clock.t = 5
    c.flush()
    assert fake.vars["sc_caution_ack"] == 1


def test_dry_run_sends_nothing():
    fake = FakeCompanion(["sc_gear"])
    c = CompanionClient(transport=httpx.MockTransport(fake.handler), dry_run=True)
    c.update({"sc_gear": 1})
    assert c.flush() == 1 and fake.posts == []


def test_parse_value():
    assert parse_value("128") == 128
    assert parse_value("12.5") == 12.5
    assert parse_value('"mining"') == "mining"
    assert parse_value("mining") == "mining"


def test_poller_reports_changes():
    fake, clock = FakeCompanion(["sc_fader_left", "sc_fader_right", "sc_op_mode"]), Clock()
    fake.vars.update({"sc_fader_left": 100, "sc_fader_right": 0, "sc_op_mode": "none"})
    c = client(fake, clock)
    seen = []
    p = InputPoller(c, lambda n, v: seen.append((n, v)))
    p.poll_once(slow=True)
    fake.vars["sc_fader_left"] = 140
    p.poll_once(slow=False)
    p.poll_once(slow=False)
    assert seen == [("sc_fader_left", 100), ("sc_fader_right", 0), ("sc_op_mode", "none"), ("sc_fader_left", 140)]
