#!/usr/bin/env python3
"""Reads Star Citizen's telemetry stream and writes it out as JSONL.

Usage (in the project folder, with the venv active):
    python capture.py --head 3                 # 3 messages on screen (test)
    python capture.py --seconds 120            # record 2 minutes to capture.jsonl
    python capture.py --seconds 120 --out combat.jsonl

The channel, the schema (sc.desc, sc-PTU.desc …), the address and the 5.0 passphrase come from
config.yaml, as for the bridge; --channel, --desc and --addr override them. The passphrase is read
where the bridge reads it (bridge/passphrase.py) and never printed.
Read-only; sends nothing to the game but the passphrase.
"""
import argparse
import json
import sys
import time

import grpc
from google.protobuf import descriptor_pb2, descriptor_pool, json_format, message_factory

from bridge import config
from bridge.passphrase import Passphrase
from bridge.privacy import scrub    # your handle (5.0) never goes into a recording

SERVICE = "sc.game.telemetry.v1.GameTelemetryService"
METHOD = f"/{SERVICE}/TelemetryStream"


def load_types(desc_path):
    fds = descriptor_pb2.FileDescriptorSet.FromString(open(desc_path, "rb").read())
    pool = descriptor_pool.DescriptorPool()
    for f in fds.file:
        pool.Add(f)
    req = message_factory.GetMessageClass(pool.FindMessageTypeByName("sc.game.telemetry.v1.TelemetryStreamRequest"))
    resp = message_factory.GetMessageClass(pool.FindMessageTypeByName("sc.game.telemetry.v1.TelemetryStreamResponse"))
    return req, resp


def main():
    ap = argparse.ArgumentParser(description="Record Star Citizen telemetry")
    ap.add_argument("--config", help="other config file (default: config.yaml)")
    ap.add_argument("--channel", help="LIVE, PTU … (default: the channel in config.yaml)")
    ap.add_argument("--desc", help="schema (default: sc.desc, or sc-<CHANNEL>.desc for another channel)")
    ap.add_argument("--addr", help="address of the telemetry server (default: telemetry.address in config.yaml)")
    ap.add_argument("--seconds", type=float, default=0, help="record this many seconds (0 = no limit)")
    ap.add_argument("--head", type=int, default=0, help="only show the first N messages and stop")
    ap.add_argument("--out", default="capture.jsonl", help="output file (not used with --head)")
    args = ap.parse_args()

    cfg = config.load(args.config)
    if args.channel:
        cfg["channel"] = args.channel.upper()
    desc = args.desc or str(config.channel_path(cfg, cfg["paths"]["schema"]))
    addr = args.addr or cfg["telemetry"]["address"]
    passphrase = Passphrase(cfg["telemetry"].get("passphrase") or "", lambda: config.game_dir(cfg))
    metadata = passphrase.metadata()             # 5.0: 'authorization: Bearer …'; 4.x: nothing

    req_cls, resp_cls = load_types(desc)
    channel = grpc.insecure_channel(addr)
    try:
        grpc.channel_ready_future(channel).result(timeout=5)
    except grpc.FutureTimeoutError:
        sys.exit(f"No connection to {addr}. Is the game running and listening there?")
    print(f"{cfg['channel']}: schema {desc}, {addr}"
          + (f", passphrase from {passphrase.source}" if metadata else ", no passphrase (fine before 5.0)"),
          file=sys.stderr)

    stream = channel.unary_stream(
        METHOD,
        request_serializer=lambda m: m.SerializeToString(),
        response_deserializer=resp_cls.FromString,
    )
    call = stream(req_cls(), metadata=metadata or None)

    count = 0
    start = time.monotonic()
    out = None if args.head else open(args.out, "w", encoding="utf-8")
    try:
        for msg in call:
            data = json_format.MessageToDict(msg, preserving_proto_field_name=True)
            scrub(data)
            data["_t"] = round(time.time(), 3)  # receive timestamp
            count += 1
            if args.head:
                print(json.dumps(data, indent=2, ensure_ascii=False))
                if count >= args.head:
                    break
            else:
                out.write(json.dumps(data, ensure_ascii=False) + "\n")
                if count % 100 == 0:
                    print(f"\r{count} messages, {time.monotonic() - start:.0f} s", end="", flush=True)
            if args.seconds and time.monotonic() - start >= args.seconds:
                break
    except KeyboardInterrupt:
        pass
    except grpc.RpcError as e:
        print(f"\nStream stopped: {e.code().name} {e.details()}", file=sys.stderr)
    finally:
        call.cancel()
        if out:
            out.close()
            print(f"\nDone: {count} messages in {args.out}")


if __name__ == "__main__":
    main()
