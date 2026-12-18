"""Actions through the game (5.0): fetch the list, TriggerGameAction, fall back to keyboard/js3."""
import time

from google.protobuf import descriptor_pb2

from bridge import gameactions
from bridge.joystick import FakeJoystick
from bridge.keyboard import ActionRunner, FakeKeyboard, load_actions
from bridge.telemetry import Schema
from conftest import SCHEMA, live_fds

F = descriptor_pb2.FieldDescriptorProto
STATUSES = ["UNSPECIFIED", "OK", "UNKNOWN_ACTION", "MAP_INACTIVE", "RATE_LIMITED", "FAILED",
            "HOLD_NOT_ALLOWED", "FILTERED"]


def schema_50(tmp_path):
    """The LIVE schema extended with the two calls from 5.0 (same names and fields)."""
    fds = live_fds()
    api = next(f for f in fds.file if f.name.endswith("api.proto"))
    pkg = ".sc.game.telemetry.v1."
    e = api.enum_type.add(name="TriggerGameActionStatus")
    for i, n in enumerate(STATUSES):
        e.value.add(name="TRIGGER_GAME_ACTION_STATUS_" + n, number=i)
    m = api.message_type.add(name="TriggerGameActionRequest")
    m.field.add(name="action_name", number=1, type=F.TYPE_STRING, label=F.LABEL_OPTIONAL)
    m.field.add(name="hold_ms", number=2, type=F.TYPE_UINT32, label=F.LABEL_OPTIONAL)
    m = api.message_type.add(name="TriggerGameActionResponse")
    m.field.add(name="status", number=1, type=F.TYPE_ENUM, type_name=pkg + "TriggerGameActionStatus", label=F.LABEL_OPTIONAL)
    m.field.add(name="message", number=2, type=F.TYPE_STRING, label=F.LABEL_OPTIONAL)
    api.message_type.add(name="ListTriggerableActionsRequest")
    m = api.message_type.add(name="TriggerableAction")
    m.field.add(name="action_name", number=1, type=F.TYPE_STRING, label=F.LABEL_OPTIONAL)
    m.field.add(name="category", number=2, type=F.TYPE_STRING, label=F.LABEL_OPTIONAL)
    m.field.add(name="holdable", number=3, type=F.TYPE_BOOL, label=F.LABEL_OPTIONAL)
    m = api.message_type.add(name="ListTriggerableActionsResponse")
    m.field.add(name="actions", number=1, type=F.TYPE_MESSAGE, type_name=pkg + "TriggerableAction", label=F.LABEL_REPEATED)
    svc = api.service[0]
    svc.method.add(name="TriggerGameAction", input_type=pkg + "TriggerGameActionRequest",
                   output_type=pkg + "TriggerGameActionResponse")
    svc.method.add(name="ListTriggerableActions", input_type=pkg + "ListTriggerableActionsRequest",
                   output_type=pkg + "ListTriggerableActionsResponse")
    path = tmp_path / "sc-PTU.desc"
    path.write_bytes(fds.SerializeToString())
    return Schema(path)


class FakeGame:
    """Plays the gRPC service: which actions exist and what the game answers."""

    def __init__(self, schema, actions, answer="OK"):
        self.schema = schema
        self.actions = actions          # [(name, category, holdable)]
        self.answer = answer
        self.calls = []
        self.metadata = []              # what every call sent along (the passphrase from 5.0)

    def __call__(self, address):        # channel_factory
        return self

    def unary_unary(self, path, request_serializer, response_deserializer):
        game = self
        if path.endswith("ListTriggerableActions"):
            def lst(req, timeout=None, metadata=None):
                game.metadata.append(metadata)
                resp = response_deserializer(b"")
                for n, c, h in game.actions:
                    resp.actions.add(action_name=n, category=c, holdable=h)
                return resp
            return lst

        def trig(req, timeout=None, metadata=None):
            game.metadata.append(metadata)
            game.calls.append((req.action_name, req.hold_ms))
            resp = response_deserializer(b"")
            resp.status = STATUSES.index(game.answer)
            return resp
        return trig

    def close(self):
        pass


ACTIONS = [("v_toggle_landing_system", "spaceship_movement", False),
           ("pl_exit", "default", True), ("v_lights", "lights_controller", False)]


def make(tmp_path, answer="OK"):
    schema = schema_50(tmp_path)
    game = FakeGame(schema, ACTIONS, answer)
    ga = gameactions.GameActions(schema, "127.0.0.1:2942", channel_factory=game)
    return ga, game


def test_supported_only_with_50_schema(tmp_path):
    assert gameactions.supported(schema_50(tmp_path))
    assert not gameactions.supported(Schema(SCHEMA))       # LIVE 4.10
    assert not gameactions.GameActions(Schema(SCHEMA), "x").enabled


def test_list_and_resolve(tmp_path):
    ga, _ = make(tmp_path)
    counts = []
    ga.on_count = counts.append
    assert ga.refresh(tries=1) == 3 and counts == [3]
    assert ga.resolve("spaceship_movement/v_toggle_landing_system").name == "v_toggle_landing_system"
    assert ga.resolve("other_map/v_lights").name == "v_lights"            # only the name counts too
    assert ga.resolve("spaceship_power/v_power_toggle") is None
    ga.on_link(False)
    assert ga.count == 0 and counts[-1] == 0 and not ga.can("default/pl_exit")


def test_trigger_ok_and_hold_only_if_holdable(tmp_path):
    ga, game = make(tmp_path)
    ga.refresh(tries=1)
    assert ga.trigger("default/pl_exit", 1200)
    assert ga.trigger("spaceship_movement/v_toggle_landing_system", 500)
    assert game.calls == [("pl_exit", 1200), ("v_toggle_landing_system", 0)]


def test_refused_means_fallback(tmp_path):
    ga, game = make(tmp_path, answer="MAP_INACTIVE")
    ga.refresh(tries=1)
    assert ga.trigger("lights_controller/v_lights") is False


def runner_with(ga):
    actions = load_actions({"actions": {
        "gear": {"key": "rctrl+np_1", "sc_action": "spaceship_movement/v_toggle_landing_system"},
        "lights": {"key": "rctrl+np_2", "sc_action": "lights_controller/v_lights"},
        "power": {"key": "rctrl+np_8", "sc_action": "spaceship_power/v_power_toggle"},
        "no_route": {"sc_action": "default/pl_exit"},
    }})
    kb, joy = FakeKeyboard(), FakeJoystick()
    r = ActionRunner(actions, kb, joy, tap_ms=10)
    r.game = ga
    return r, kb


def test_runner_uses_game_first(tmp_path):
    ga, game = make(tmp_path)
    ga.refresh(tries=1)
    r, kb = runner_with(ga)
    r.trigger("gear", wait=True)
    r.trigger("power", wait=True)                       # not in the list: keyboard
    r.trigger("no_route", wait=True)                    # no route, but the game can do it
    assert ("v_toggle_landing_system", 0) in game.calls and ("pl_exit", 0) in game.calls
    pressed = [k for k, down in kb.log if down]
    assert "np_8" in pressed and "np_1" not in pressed


def test_runner_falls_back_to_keys(tmp_path):
    ga, game = make(tmp_path, answer="FILTERED")
    ga.refresh(tries=1)
    r, kb = runner_with(ga)
    r.trigger("lights", wait=True)
    time.sleep(0.05)
    assert game.calls == [("v_lights", 0)]
    assert ("np_2", True) in kb.log


def test_runner_without_game_unchanged():
    r, kb = runner_with(None)
    r.trigger("gear", wait=True)
    assert ("np_1", True) in kb.log
    r.trigger("no_route", wait=True)                    # 'off' and no game: nothing
    assert all(k != "pl_exit" for k, _ in kb.log)


def test_the_list_the_game_offers_is_written_as_a_table(tmp_path):
    """cache/sc-<CHANNEL>/game-actions.tsv: which buttons can go through the game, also without the game."""
    schema = schema_50(tmp_path)
    out = tmp_path / "cache" / "sc-PTU" / "game-actions.tsv"
    ga = gameactions.GameActions(schema, "127.0.0.1:2942", channel_factory=FakeGame(schema, ACTIONS), list_file=out)
    assert ga.refresh(tries=1) == 3
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "category\taction\tholdable"
    assert lines[1:] == ["default\tpl_exit\t1", "lights_controller\tv_lights\t0",
                         "spaceship_movement\tv_toggle_landing_system\t0"]
    stamp = out.stat().st_mtime_ns
    ga.refresh(tries=1)                                    # the same list: not written again
    assert out.stat().st_mtime_ns == stamp
