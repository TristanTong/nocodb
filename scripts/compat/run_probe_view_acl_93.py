#!/usr/bin/env python3
"""Resolve 商务部 candidate view IDs + sign in bd/owner, then run probe_view_acl_api assertions.

Does not print full API tokens. Uses xc-auth JWT from signin (not xc-token).
"""
from __future__ import annotations

import json
import os
import sys
import textwrap
import urllib.error
import urllib.parse
import urllib.request

import paramiko

sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)

HOST = "192.168.100.93"
PWD = os.environ.get("REMOTE_SSH_PASSWORD_93", "MedLinket@2025")
BACKEND = os.environ.get("NC_BACKEND", "http://192.168.100.93").rstrip("/")
BASE_BIZ = "pqmup1dix76axfz"

JS = textwrap.dedent(
    r"""
    const { Client } = require('pg');
    (async () => {
      const c = new Client({
        host: '192.168.100.97', port: 5432, user: 'postgres',
        password: 'Pass@w0rd', database: 'mlnoco',
      });
      await c.connect();
      const r = await c.query(`
        SELECT v.id AS view_id, v.title AS view_title, v.fk_model_id AS model_id,
               m.title AS model_title,
               EXISTS (
                 SELECT 1 FROM nc_disabled_models_for_role_v2 d
                 WHERE d.fk_view_id = v.id AND d.role = 'viewer' AND d.disabled
               ) AS viewer_disabled
        FROM nc_views_v2 v
        JOIN nc_models_v2 m ON m.id = v.fk_model_id
        WHERE v.base_id = 'pqmup1dix76axfz'
          AND (
            v.title ILIKE '%销售%'
            OR m.title ILIKE '%candidate%'
            OR m.title ILIKE '%简历%'
            OR m.table_name ILIKE '%candidate%'
          )
        ORDER BY m.title, v.title
        LIMIT 80
      `);
      console.log(JSON.stringify({ rows: r.rows }));
      const u = await c.query(
        `SELECT id, email FROM nc_users_v2 WHERE email ILIKE '%bd@%' LIMIT 5`
      );
      console.log(JSON.stringify({ users: u.rows }));
      await c.end();
    })().catch((e) => { console.error(String(e)); process.exit(1); });
    """
)


def ssh_meta():
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PWD, timeout=30)
    try:
        sftp = c.open_sftp()
        with sftp.file("/tmp/probe_acl_ids.js", "w") as f:
            f.write(JS)
        sftp.close()
        _, o, e = c.exec_command(
            "docker cp /tmp/probe_acl_ids.js mlnocodb-api:/usr/src/app/probe_acl_ids.js && "
            "docker exec -w /usr/src/app mlnocodb-api node probe_acl_ids.js",
            timeout=90,
            get_pty=True,
        )
        out = o.read().decode("utf-8", "replace")
        print(out[-8000:], flush=True)
        return out
    finally:
        c.close()


def req(method, path, data=None, auth=None, token_hdr="xc-auth"):
    url = BACKEND + path
    body = None if data is None else json.dumps(data).encode()
    r = urllib.request.Request(url, data=body, method=method)
    r.add_header("Accept", "application/json")
    if body is not None:
        r.add_header("Content-Type", "application/json")
    if auth:
        r.add_header(token_hdr, auth)
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            j = json.loads(raw) if raw else {}
        except Exception:
            j = {"raw": raw[:500]}
        return e.code, j


def signin(email, password):
    code, j = req("POST", "/api/v1/auth/user/signin", {"email": email, "password": password})
    if code != 200 or not j.get("token"):
        return None
    return j["token"]


def count_via(auth, table, view=None, hdr="xc-auth"):
    q = {"limit": 1}
    if view:
        q["viewId"] = view
    st, data = req(
        "GET",
        f"/api/v2/tables/{table}/records?" + urllib.parse.urlencode(q),
        auth=auth,
        token_hdr=hdr,
    )
    stc, datac = req(
        "GET",
        f"/api/v2/tables/{table}/records/count"
        + (("?" + urllib.parse.urlencode({"viewId": view})) if view else ""),
        auth=auth,
        token_hdr=hdr,
    )
    return st, data, stc, datac


def main() -> int:
    out = ssh_meta()
    rows = []
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("{") and "rows" in line:
            rows = json.loads(line).get("rows") or []
            break
    if not rows:
        # try last JSON object
        for line in reversed(out.splitlines()):
            if '"rows"' in line:
                try:
                    rows = json.loads(line).get("rows") or []
                    break
                except Exception:
                    pass
    if not rows:
        print("NO_META_ROWS", flush=True)
        return 1

    # pick model with 销售类简历
    sales = [r for r in rows if "销售" in (r.get("view_title") or "")]
    if not sales:
        sales = [r for r in rows if not r.get("viewer_disabled")]
    if not sales:
        print("NO_SALES_VIEW", rows[:5], flush=True)
        return 1
    good = sales[0]
    table = good["model_id"]
    view = good["view_id"]
    disabled = next(
        (
            r
            for r in rows
            if r["model_id"] == table and r.get("viewer_disabled") and r["view_id"] != view
        ),
        None,
    )
    print(
        "PICK",
        {
            "table": table,
            "view": view,
            "view_title": good.get("view_title"),
            "disabled": disabled["view_id"] if disabled else None,
        },
        flush=True,
    )

    viewer_tok = None
    for email, pw in [
        ("bd@ml.com", "Pass@w0rd"),
        ("bd@ml.com", "MedLinket@2025"),
        ("bd@ml.com", "bd@ml.com"),
    ]:
        viewer_tok = signin(email, pw)
        if viewer_tok:
            print("VIEWER_SIGNIN_OK", email, flush=True)
            break
    if not viewer_tok:
        print("VIEWER_SIGNIN_FAIL — set NC_VIEWER_JWT or use env probe", flush=True)
        return 2

    owner_tok = None
    for email, pw in [
        ("tongronghui@ml.com", "Pass@w0rd"),
        ("linnanxing@ml.com", "Pass@w0rd"),
        ("tristantong@qq.com", "Pass@w0rd"),
    ]:
        owner_tok = signin(email, pw)
        if owner_tok:
            print("OWNER_SIGNIN_OK", email, flush=True)
            break

    fails = []

    st, data, stc, datac = count_via(viewer_tok, table)
    print("NO_VIEWID", st, stc, datac, flush=True)
    if st not in (200, 400):
        fails.append(f"no viewId status {st}")
    if st == 200:
        st2, _, stc2, datac2 = count_via(viewer_tok, table, view)
        print("WITH_VIEWID", st2, stc2, datac2, flush=True)
        c0 = datac.get("count") if isinstance(datac, dict) else None
        c1 = datac2.get("count") if isinstance(datac2, dict) else None
        if c0 is not None and c1 is not None and c0 != c1:
            fails.append(f"auto-bind count {c0} != view {c1}")

    st, _, _, _ = count_via(viewer_tok, table, view)
    if st != 200:
        fails.append(f"good viewId {st}")

    if disabled:
        st, data, _, _ = count_via(viewer_tok, table, disabled["view_id"])
        print("DISABLED", st, str(data)[:160], flush=True)
        if st not in (403, 401):
            fails.append(f"disabled expected 403 got {st}")

    if owner_tok:
        st, _, stc, datac = count_via(owner_tok, table)
        print("OWNER_NO_VIEWID", st, stc, datac, flush=True)
        if st != 200:
            fails.append(f"owner no viewId {st}")

    if fails:
        print("FAILS", fails, flush=True)
        return 1
    print("PROBE_VIEW_ACL_LIVE_OK", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
