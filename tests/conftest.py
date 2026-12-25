import copy
import gzip
import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("SCCR_PRIVATE", "0")       # the public tests leave out private/plugins/ (docs/plugins.md)

from bridge import config
from bridge.engine import Engine
from bridge.mapper import FieldMap
from bridge.ships import Ships

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(__file__).resolve().parent / "data"
SCHEMA = ROOT / "sc.desc"    # extracted from your own game: python -m bridge.schema (not in git)


@pytest.fixture(scope="session", autouse=True)
def example_config():
    """Tests never read your own config.yaml: config.load() gives config.example.yaml (channel LIVE)."""
    real = config.load
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(config, "load", lambda path=None: real(path or ROOT / "config.example.yaml"))
        yield


needs_schema = pytest.mark.skipif(not SCHEMA.exists(), reason="sc.desc is missing; make it with: python -m bridge.schema")


@pytest.fixture
def cfg():
    return copy.deepcopy(config.DEFAULTS)


@pytest.fixture(scope="session")
def fields_spec():
    return config.load_yaml(ROOT / "fields.yaml")


@pytest.fixture(scope="session")
def ships_spec():
    return config.load_yaml(ROOT / "ships.yaml")


def live_fds():
    """The LIVE schema as a FileDescriptorSet; skips the test when sc.desc has not been made yet."""
    from google.protobuf import descriptor_pb2

    if not SCHEMA.exists():
        pytest.skip("sc.desc is missing; make it with: python -m bridge.schema")
    return descriptor_pb2.FileDescriptorSet.FromString(SCHEMA.read_bytes())


@pytest.fixture(scope="session")
def live_schema():
    from bridge.telemetry import Schema

    if not SCHEMA.exists():
        pytest.skip("sc.desc is missing; make it with: python -m bridge.schema")
    return Schema(SCHEMA)


def make_engine(cfg, fields_spec, ships_spec, schema=None):
    t = cfg["thresholds"]
    fm = FieldMap(fields_spec, schema=schema, options={
        "g_clamp_factor": t["g_clamp_factor"], "g_clamp_max": t["g_clamp_max"],
        "shield_scale": cfg["shields"]["scale"], "shield_faces": cfg["shields"]["faces"],
    })
    e = Engine(fm, Ships(ships_spec), cfg)
    e.set_link(True, 0.0)
    return e


@pytest.fixture
def live_engine(cfg, fields_spec, ships_spec, live_schema):
    return make_engine(cfg, fields_spec, ships_spec, live_schema)


@pytest.fixture
def full_engine(cfg, fields_spec, ships_spec):
    """Without a schema: the 5.0 fields take part too (as in --demo)."""
    return make_engine(cfg, fields_spec, ships_spec, None)


def load_capture(name):
    with gzip.open(DATA / name, "rt", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


A = "ANNUNCIATOR_STATE_"


def ship_frame(**over):
    """Small but realistic frame: seated in the Hyūn, SCM, everything normal."""
    ann = {k: A + "NOMINAL" for k in ("pwr", "wpn", "thr", "shld", "radr", "prox", "hit", "misl")}
    ann.update({"cool": A + "OFF", "qdrv": A + "OFF"})
    ann.update(over.pop("ann", {}))
    frame = {
        "vehicle": {"state": {
            "name": over.pop("name", "GAMA_Hyun_1"),
            "class_name": over.pop("class_name", "GAMA_Hyun"),
            "type": "VEHICLE_TYPE_SPACESHIP",
            "annunciators": ann,
            "flight": {
                "state": {"gear": "VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTED"},
                "settings": {"ifcs_speed_limiter": {"enabled": True, "active": True},
                             "ifcs_g_safe": {"enabled": True}},
                "instruments": {"speed": over.pop("speed", 100.0), "g_meter": {"current": 1.0, "max": 6.7}},
            },
            "power": {"powerplants": True, "engines": True, "weapons": True,
                      "shield_generators": over.pop("shields_powered", True)},
        }},
        "weapons": {"countermeasures": [
            {"type": "COUNTERMEASURE_TYPE_DECOY", "amount": over.pop("decoy", 48)},
            {"type": "COUNTERMEASURE_TYPE_NOISE", "amount": over.pop("noise", 5)},
        ]},
        "actor": {"state": {"locomotion": "ACTOR_LOCOMOTION_STATE_SEATED", "crew_role": "ACTOR_CREW_ROLE_PILOT"}},
    }
    st = frame["vehicle"]["state"]
    for key, value in over.items():  # 5.0-velden e.d. direct in vehicle.state
        st[key] = value
    return frame


def foot_frame():
    return {"actor": {"state": {"locomotion": "ACTOR_LOCOMOTION_STATE_ON_FOOT"},
                      "vitals": {"health": {"current": 100.0}}}}


def run(engine, frames, start=100.0, dt=0.1):
    """Frames one after another through the engine; returns the last values and all 'once' updates."""
    out, once = {}, {}
    t = start
    for f in frames:
        up = engine.process(f, t)
        out.update(up.values)
        once.update(up.once)
        t += dt
    return out, once, t
