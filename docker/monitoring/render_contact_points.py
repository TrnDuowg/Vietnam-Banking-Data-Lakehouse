#!/usr/bin/env python3
"""Render Grafana 11.4 Telegram contact-points.yml safely from an env file.

Workaround for Grafana 11.4.0 alerting provisioning coercing numeric environment
variables (${TELEGRAM_CHAT_ID}, ${TG_THREAD_VM_HEALTH}) into JSON numbers before
unmarshaling into Go string fields. Writes output atomically with mode 0440 and
owner 472:0 (Grafana UID) when running as root on Linux.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
from pathlib import Path

REQUIRED_KEYS = ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "TG_THREAD_VM_HEALTH")
GRAFANA_UID = 472
GRAFANA_GID = 0
_SIGNED_INT_RE = re.compile(r"^-?\d+$")
_POSITIVE_INT_RE = re.compile(r"^\d+$")


def _load_env_file(env_path: Path) -> dict[str, str]:
    if not env_path.is_file():
        raise FileNotFoundError(f"Env file not found: {env_path}")
    values: dict[str, str] = {}
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        cleaned = val.strip()
        if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ('"', "'"):
            cleaned = cleaned[1:-1]
        values[key.strip()] = cleaned
    return values


def _replace_setting_line(text: str, key: str, value: str) -> str:
    quoted = json.dumps(value, ensure_ascii=False)
    pattern = re.compile(rf"^(\s*{re.escape(key)}:\s*).*$", flags=re.MULTILINE)
    if not pattern.search(text):
        raise ValueError(f"Missing setting key in template: {key}")
    return pattern.sub(lambda m: f"{m.group(1)}{quoted}", text, count=1)


def render_contact_points(
    template_path: Path,
    env_path: Path,
    output_path: Path,
    apply_grafana_owner: bool = True,
) -> None:
    if not template_path.is_file():
        raise FileNotFoundError(f"Template file not found: {template_path}")
    env = _load_env_file(env_path)

    missing = [k for k in REQUIRED_KEYS if not env.get(k)]
    if missing:
        raise ValueError(f"Missing required non-empty key(s) in {env_path}: {', '.join(missing)}")

    chat_id = env["TELEGRAM_CHAT_ID"]
    thread_id = env["TG_THREAD_VM_HEALTH"]
    if not _SIGNED_INT_RE.fullmatch(chat_id):
        raise ValueError("TELEGRAM_CHAT_ID must be a signed integer string")
    if not _POSITIVE_INT_RE.fullmatch(thread_id):
        raise ValueError("TG_THREAD_VM_HEALTH must be a non-negative integer string")

    rendered = template_path.read_text(encoding="utf-8")
    rendered = _replace_setting_line(rendered, "bottoken", env["TELEGRAM_BOT_TOKEN"])
    rendered = _replace_setting_line(rendered, "chatid", chat_id)
    rendered = _replace_setting_line(rendered, "message_thread_id", thread_id)

    if "${" in rendered:
        raise ValueError("Unresolved placeholder left in rendered contact-points.yml")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".contact-points.", suffix=".tmp", dir=str(output_path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(rendered)
            fh.flush()
            os.fsync(fh.fileno())
        if apply_grafana_owner and hasattr(os, "geteuid") and os.geteuid() == 0:
            os.chown(tmp_name, GRAFANA_UID, GRAFANA_GID)
            os.chmod(tmp_name, 0o440)
        os.replace(tmp_name, output_path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description="Render Grafana Telegram contact-points.yml safely.")
    parser.add_argument(
        "--template",
        type=Path,
        default=Path("/opt/da2/repo/docker/monitoring/grafana/provisioning/alerting/contact-points.yml"),
    )
    parser.add_argument("--env-file", type=Path, default=Path("/opt/da2/monitoring/.env"))
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("/opt/da2/monitoring/grafana/provisioning/alerting/contact-points.yml"),
    )
    parser.add_argument("--no-chown", action="store_true", help="Skip chown 472:0 / chmod 0440")
    args = parser.parse_args()

    render_contact_points(
        template_path=args.template,
        env_path=args.env_file,
        output_path=args.output,
        apply_grafana_owner=not args.no_chown,
    )
    print(f"RENDERED_OK: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
