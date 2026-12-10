"""Extract the telemetry schema from StarCitizen.exe (after a patch, or for PTU).

    python -m bridge.schema                       # channel from config.yaml -> sc.desc (LIVE) or sc-PTU.desc
    python -m bridge.schema --channel PTU         # another channel
    python -m bridge.schema --exe PATH --out X.desc
    python -m bridge.schema --report sc-PTU.desc  # only the report of an existing schema

The game does not publish its schema (no gRPC reflection). The protobuf descriptors
(FileDescriptorProto) are stored as blocks of bytes in the exe. This script finds them by their
name ("....proto"), reads each block up to where it ends, and keeps the files that belong to
the telemetry (plus what they import). The result is a FileDescriptorSet, the same
format as sc.desc.

The report shows which services exist (e.g. TriggerGameAction from 5.0) and which fields
from fields.yaml are in this schema.
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

from google.protobuf import descriptor_pb2, descriptor_pool
from google.protobuf.message import DecodeError

from . import config

TELEMETRY_PACKAGE = "sc.game.telemetry.v1"
# Fields of FileDescriptorProto (1 name ... 14 edition); 13 does not exist.
FILE_FIELDS = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14}
NAME_RE = re.compile(rb"\x0a([\x05-\x7f])([A-Za-z0-9_][A-Za-z0-9_/.\-]{2,125}\.proto)")


def _varint(data: bytes, pos: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        if pos >= len(data) or shift > 63:
            raise IndexError
        b = data[pos]
        pos += 1
        value |= (b & 0x7F) << shift
        if not b & 0x80:
            return value, pos
        shift += 7


def boundaries(data: bytes, start: int, limit: int = 2_000_000) -> list[int]:
    """Ends of consecutive fields that look like a FileDescriptorProto, from 'start'."""
    ends = []
    pos, last_field = start, 0
    end_max = min(len(data), start + limit)
    while pos < end_max:
        try:
            tag, p = _varint(data, pos)
        except IndexError:
            break
        field, wt = tag >> 3, tag & 7
        if field not in FILE_FIELDS or field < last_field or (field == 1 and ends):
            break  # another field, out of order or a second name: something else starts here
        try:
            if wt == 2:
                n, p = _varint(data, p)
                p += n
            elif wt == 0:
                _, p = _varint(data, p)
            else:
                break
        except IndexError:
            break
        if p > end_max:
            break
        pos, last_field = p, field
        ends.append(pos)
    return ends


def parse_at(data: bytes, start: int) -> descriptor_pb2.FileDescriptorProto | None:
    """The longest valid FileDescriptorProto that starts at 'start'."""
    for end in reversed(boundaries(data, start)):
        try:
            fd = descriptor_pb2.FileDescriptorProto.FromString(data[start:end])
        except (DecodeError, RuntimeError, ValueError):
            continue
        if fd.name.endswith(".proto") and (fd.message_type or fd.enum_type or fd.service or fd.package):
            return fd
    return None


def scan(data: bytes) -> dict[str, descriptor_pb2.FileDescriptorProto]:
    """All descriptors in the bytes; for duplicate names the largest one wins."""
    found: dict[str, descriptor_pb2.FileDescriptorProto] = {}
    for m in NAME_RE.finditer(data):
        if m.group(1)[0] != len(m.group(2)):
            continue
        fd = parse_at(data, m.start())
        if fd is None:
            continue
        old = found.get(fd.name)
        if old is None or fd.ByteSize() > old.ByteSize():
            found[fd.name] = fd
    return found


def _well_known(name: str) -> descriptor_pb2.FileDescriptorProto | None:
    """google/protobuf/*.proto from the protobuf library itself (not always in the exe)."""
    if not name.startswith("google/protobuf/"):
        return None
    import importlib

    module = "google.protobuf." + Path(name).stem + "_pb2"
    try:
        mod = importlib.import_module(module)
    except ImportError:
        return None
    fd = descriptor_pb2.FileDescriptorProto()
    mod.DESCRIPTOR.CopyToProto(fd)
    return fd


def closure(found: dict[str, descriptor_pb2.FileDescriptorProto], package: str = TELEMETRY_PACKAGE
            ) -> list[descriptor_pb2.FileDescriptorProto]:
    """The files of the package plus everything they import, in load order."""
    order: list[descriptor_pb2.FileDescriptorProto] = []
    seen: set[str] = set()

    def add(name: str) -> None:
        if name in seen:
            return
        seen.add(name)
        fd = found.get(name) or _well_known(name)
        if fd is None:
            raise KeyError(f"import '{name}' not found in the exe")
        for dep in fd.dependency:
            add(dep)
        order.append(fd)

    roots = sorted(n for n, fd in found.items() if fd.package == package)
    if not roots:
        raise KeyError(f"no descriptors of {package} found")
    for name in roots:
        add(name)
    return order


def build_set(files: list[descriptor_pb2.FileDescriptorProto]) -> descriptor_pb2.FileDescriptorSet:
    fds = descriptor_pb2.FileDescriptorSet()
    fds.file.extend(files)
    pool = descriptor_pool.DescriptorPool()  # check: does everything load?
    for f in fds.file:
        pool.Add(f)
    pool.FindMessageTypeByName(f"{TELEMETRY_PACKAGE}.TelemetryStreamResponse")
    return fds


def extract(exe: Path) -> descriptor_pb2.FileDescriptorSet:
    return build_set(closure(scan(exe.read_bytes())))


# ------------------------------------------------------------------ rapport
def methods(fds: descriptor_pb2.FileDescriptorSet) -> list[str]:
    out = []
    for f in fds.file:
        for s in f.service:
            for m in s.method:
                out.append(f"{f.package}.{s.name}/{m.name}" + (" (stream)" if m.server_streaming else ""))
    return out


def _type_label(field) -> str:
    """'bool', 'float', 'enum', 'message': message and enum names are left out on purpose,
    so a renamed type with the same shape does not count as a change."""
    from google.protobuf.descriptor import FieldDescriptor

    if field.type == FieldDescriptor.TYPE_MESSAGE:
        base = "message"
    elif field.type == FieldDescriptor.TYPE_ENUM:
        base = "enum"
    else:
        base = {v: k[5:].lower() for k, v in vars(FieldDescriptor).items()
                if k.startswith("TYPE_") and isinstance(v, int)}.get(field.type, "?")
    repeated = field.is_repeated if hasattr(field, "is_repeated") else field.label == FieldDescriptor.LABEL_REPEATED
    return ("repeated " if repeated else "") + base


def field_types(fds: descriptor_pb2.FileDescriptorSet) -> dict[str, str]:
    """Every field path in a telemetry frame with its type, e.g. 'vehicle.state.power.weapons': 'bool'."""
    pool = descriptor_pool.DescriptorPool()
    for f in fds.file:
        pool.Add(f)
    root = pool.FindMessageTypeByName(f"{TELEMETRY_PACKAGE}.TelemetryStreamResponse")
    out: dict[str, str] = {}

    def walk(desc, prefix: str, chain: tuple) -> None:
        for field in desc.fields:
            path = prefix + field.name
            out[path] = _type_label(field)
            sub = field.message_type
            if sub is not None and sub.full_name not in chain and not sub.GetOptions().map_entry:
                walk(sub, path + ".", chain + (sub.full_name,))

    walk(root, "", (root.full_name,))
    return out


def load_types(path: Path) -> dict[str, str] | None:
    """field_types of a .desc file; None when it is missing or not a schema."""
    try:
        return field_types(descriptor_pb2.FileDescriptorSet.FromString(Path(path).read_bytes()))
    except (OSError, DecodeError, KeyError, TypeError, ValueError):
        return None


def changes(old: dict[str, str], new: dict[str, str]) -> dict[str, list]:
    """What a new schema adds, removes or changes. A new group counts once, not with all its fields."""
    def top(paths, other, here):
        keep = []
        for p in sorted(paths):
            parent = p.rpartition(".")[0]
            if parent and parent in here and parent not in other:
                continue                       # its group is already in the list
            keep.append(p)
        return keep

    return {
        "added": top([p for p in new if p not in old], old, new),
        "removed": top([p for p in old if p not in new], new, old),
        "changed": [[p, old[p], new[p]] for p in sorted(new) if p in old and old[p] != new[p]],
    }


# the game calls the pips an assignment (engineering_assignment, capacitor_assignment) and counts segments
ALLOC_WORDS = {"alloc", "allocated", "allocation", "distribution", "assignment", "assignments", "segment", "segments"}
POWER_CONTEXT = ("power", "resource", "energy")


def power_levels(types: dict[str, str]) -> list[str]:
    """Fields that look like the power distribution (how much power each system gets).

    Until now the game only says on or off per system (vehicle.state.power.*: bool). A number or
    other value about power (or the resource network), or a field about allocation, is what the
    power row waits for. Aiming pips (weapons.settings.use_lag_pips) do not count."""
    out = []
    for path, typ in types.items():
        if typ.endswith("message"):
            continue
        words = set(path.rpartition(".")[2].split("_"))
        if (typ != "bool" and any(w in path for w in POWER_CONTEXT)) or words & ALLOC_WORDS:
            out.append(path)
    return sorted(out)


def field_report(fds: descriptor_pb2.FileDescriptorSet, fields_spec: dict) -> tuple[list[str], list[str]]:
    """(present, missing) for the field paths from fields.yaml."""
    import tempfile

    from .telemetry import Schema

    with tempfile.NamedTemporaryFile(suffix=".desc") as tmp:
        tmp.write(fds.SerializeToString())
        tmp.flush()
        schema = Schema(tmp.name)
    have, missing = [], []
    for name, entry in (fields_spec.get("variables") or fields_spec.get("fields") or {}).items():
        path = entry.get("path") if isinstance(entry, dict) else None
        if not path:
            continue
        label = f"{name} ({path})" + (" [5.0]" if str(entry.get("status")) == "5.0" else "")
        (have if schema.has_path(path) else missing).append(label)
    return have, missing


def report_changes(diff: dict, out=None) -> None:
    out = out or sys.stdout
    n = sum(len(v) for v in diff.values())
    if not n:
        print("Compared with the previous schema: no field changes.", file=out)
        return
    print(f"Compared with the previous schema: {len(diff['added'])} new, {len(diff['changed'])} changed, "
          f"{len(diff['removed'])} removed.", file=out)
    for p in diff["added"]:
        print("  new: " + p, file=out)
    for p, a, b in diff["changed"]:
        print(f"  changed: {p} ({a} -> {b})", file=out)
    for p in diff["removed"]:
        print("  removed: " + p, file=out)


def report(fds: descriptor_pb2.FileDescriptorSet, fields_spec: dict, out=None,
           previous: dict[str, str] | None = None) -> None:
    out = out or sys.stdout
    print(f"{len(fds.file)} files: " + ", ".join(f.name for f in fds.file), file=out)
    print("Services:", file=out)
    for m in methods(fds):
        print("  " + m, file=out)
    trig = any(m.endswith("/TriggerGameAction") for m in methods(fds))
    print("Actions through the game (TriggerGameAction): " + ("YES" if trig else "no"), file=out)
    have, missing = field_report(fds, fields_spec)
    five = [h for h in have if h.endswith("[5.0]")]
    print(f"Fields from fields.yaml: {len(have)} present, {len(missing)} missing; "
          f"{len(five)} of the 5.0 fields present.", file=out)
    for m in missing:
        print("  missing: " + m, file=out)
    types = field_types(fds)
    levels = power_levels(types)
    if levels:
        print("Power distribution: YES, in " + ", ".join(levels), file=out)
    else:
        print("Power distribution: not yet (only on or off per system)", file=out)
    if previous is not None:
        report_changes(changes(previous, types), out)


def save(fds: descriptor_pb2.FileDescriptorSet, out: Path) -> dict[str, str] | None:
    """Write the schema; returns the field types of the one before it (None if there is none).

    Only a real change replaces <out>.previous, so the setup page keeps showing what the last
    patch changed when you extract the same schema twice."""
    data = fds.SerializeToString()
    backup = out.with_suffix(out.suffix + ".previous")
    if out.exists() and out.read_bytes() != data:
        shutil.copy2(out, backup)                # keeps its date: when the old schema was made
        print(f"Old version kept as {backup.name}")
    elif out.exists():
        print("Same schema as before.")
    out.write_bytes(data)                        # also when unchanged: newer than the exe again
    return load_types(backup) if backup.exists() else None


def default_out(channel: str) -> str:
    return "sc.desc" if channel.upper() == "LIVE" else f"sc-{channel.upper()}.desc"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bridge.schema", description=__doc__.split("\n")[0])
    ap.add_argument("--config", help="other config file")
    ap.add_argument("--channel", help="LIVE, PTU, EPTU, ... (default from config.yaml)")
    ap.add_argument("--exe", help="path to StarCitizen.exe (default: Bin64 of the channel)")
    ap.add_argument("--out", help="output (default sc.desc for LIVE, otherwise sc-<CHANNEL>.desc)")
    ap.add_argument("--report", metavar="DESC", help="only show the report of this schema")
    args = ap.parse_args(argv)
    cfg = config.load(args.config)
    if args.channel:
        cfg["channel"] = args.channel.upper()
    fields_spec = config.load_yaml(config.resolve(cfg["paths"]["fields"]))

    if args.report:
        fds = descriptor_pb2.FileDescriptorSet.FromString(Path(args.report).read_bytes())
        prev = Path(args.report + ".previous")
        report(fds, fields_spec, previous=load_types(prev) if prev.exists() else None)
        return 0

    if args.exe:
        exe = Path(args.exe).expanduser()
    else:
        gdir = config.game_dir(cfg)
        exe = config.find_ci(gdir, "Bin64", "StarCitizen.exe") if gdir else None
        if exe is None:
            print(f"StarCitizen.exe for {cfg['channel']} not found; give the path with --exe.", file=sys.stderr)
            return 2
    print(f"Reading: {exe}")
    try:
        fds = extract(exe)
    except (KeyError, TypeError) as err:
        print(f"No usable schema found: {err}", file=sys.stderr)
        return 1
    out = config.resolve(args.out or default_out(cfg["channel"]))
    previous = save(fds, out)
    print(f"Written: {out}")
    report(fds, fields_spec, previous=previous)
    return 0


if __name__ == "__main__":
    sys.exit(main())
