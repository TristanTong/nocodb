#!/usr/bin/env python3
"""Hotpatch Data API view-ACL enforce onto 100.89 then 100.93 (API only).

Keeps image tag mlnocodb:0.1.7; backs up main.js; docker cp + commit + recreate api.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import paramiko

sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)

HOST89 = "192.168.100.89"
HOST93 = "192.168.100.93"
PWD89 = os.environ.get("REMOTE_SSH_PASSWORD_89", "Pass@w0rd")
PWD93 = os.environ.get("REMOTE_SSH_PASSWORD_93", "MedLinket@2025")
REMOTE = "/opt/mlnocodb"
IMAGE = "mlnocodb:0.1.7"
LOCAL = Path(__file__).resolve().parents[2] / "packages" / "nocodb" / "docker" / "main.js"
NEEDLES = (
    "No accessible view for this table under current role",
    "viewId is required: multiple views are accessible for this role",
    "View is not accessible for this role",
    # dotted physical table_name → forced FROM alias (getTnPath / getTnRef)
    "nc_t",
)


def ssh(host: str, pwd: str) -> paramiko.SSHClient:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(host, username="root", password=pwd, timeout=30, banner_timeout=60)
    return c


def run(c, cmd, timeout=300, check=True):
    print("$", cmd[:260], flush=True)
    _, o, e = c.exec_command(cmd, timeout=timeout, get_pty=True)
    out = o.read().decode("utf-8", "replace")
    err = e.read().decode("utf-8", "replace")
    code = o.channel.recv_exit_status()
    if out.strip():
        print(out[-4000:], flush=True)
    if check and code:
        raise SystemExit(f"fail {code}: {cmd}\n{err[-800:]}")
    return code, out


def deploy_one(host: str, pwd: str, label: str) -> None:
    print(f"\n=== {label} {host} ===", flush=True)
    c = ssh(host, pwd)
    try:
        backup = f"{REMOTE}/backup-view-acl-api"
        run(c, f"mkdir -p {backup}")
        run(
            c,
            f"docker cp mlnocodb-api:/usr/src/app/docker/main.js {backup}/main.js.pre; "
            f"wc -c {backup}/main.js.pre; sha256sum {backup}/main.js.pre | cut -c1-32",
        )
        remote = f"{REMOTE}/build/docker/main.js"
        run(c, f"mkdir -p {REMOTE}/build/docker")
        sftp = c.open_sftp()
        sftp.put(str(LOCAL), remote)
        sftp.close()
        run(c, f"wc -c {remote}; sha256sum {remote} | cut -c1-32")
        # verify needles on remote file
        for n in NEEDLES:
            run(c, f"grep -F -q {repr(n)} {remote} && echo NEEDLE_OK || (echo NEEDLE_MISS; exit 2)")
        run(c, f"docker cp {remote} mlnocodb-api:/usr/src/app/docker/main.js")
        run(c, f"docker commit -m 'view ACL enforce on Data API' mlnocodb-api {IMAGE}")
        run(
            c,
            f"cd {REMOTE} && "
            f"sed -i 's#image: *mlnocodb:[^[:space:]]*#image: {IMAGE}#' docker-compose.yml && "
            f"grep -n 'image:' docker-compose.yml | head -8",
        )
        run(
            c,
            f"cd {REMOTE} && (docker compose up -d --force-recreate --no-deps api "
            f"|| docker-compose up -d --force-recreate --no-deps api)",
            timeout=180,
        )
        ok = False
        for _ in range(40):
            _, out = run(
                c,
                "curl -sf -m 5 http://127.0.0.1:6080/api/v1/health && echo HEALTH_OK; "
                "curl -s -m 5 http://127.0.0.1:6080/api/v1/version; echo",
                check=False,
            )
            if "HEALTH_OK" in out or "0.301" in out:
                ok = True
                break
            time.sleep(2)
        if not ok:
            raise SystemExit(f"{label} health failed")
        # confirm container has needles
        run(
            c,
            "docker exec mlnocodb-api grep -F -q "
            f"{repr(NEEDLES[0])} /usr/src/app/docker/main.js && echo CONTAINER_NEEDLE_OK",
        )
        print(f"{label}_DEPLOY_OK", flush=True)
    finally:
        c.close()


def main() -> int:
    text = LOCAL.read_text(encoding="utf-8", errors="replace")
    for n in NEEDLES:
        if n not in text:
            raise SystemExit(f"local main.js missing needle: {n}")
    print(f"local main.js size={LOCAL.stat().st_size}", flush=True)

    deploy_one(HOST89, PWD89, "89")
    deploy_one(HOST93, PWD93, "93")
    print("DEPLOY_VIEW_ACL_API_OK", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
