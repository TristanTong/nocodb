#!/usr/bin/env python3
"""Probe Data API vs UI ACL (ModelRoleVisibility) — no secrets in repo.

Env:
  NC_BACKEND          default http://192.168.100.93
  NC_VIEWER_TOKEN     API token for a Base viewer (required)
  NC_TABLE_ID         table/model id (required)
  NC_VIEW_ID          accessible view id for that viewer (required)
  NC_DISABLED_VIEW_ID optional: a view on same table that UI ACL disables for viewer
  NC_OWNER_TOKEN      optional: owner/creator token — expect full-table without viewId

Exit 0 when assertions pass.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)

BACKEND = os.environ.get("NC_BACKEND", "http://192.168.100.93").rstrip("/")
VIEWER = os.environ.get("NC_VIEWER_TOKEN", "").strip()
OWNER = os.environ.get("NC_OWNER_TOKEN", "").strip()
TABLE = os.environ.get("NC_TABLE_ID", "").strip()
VIEW = os.environ.get("NC_VIEW_ID", "").strip()
DISABLED = os.environ.get("NC_DISABLED_VIEW_ID", "").strip()


def req(path: str, token: str, query: dict | None = None):
    q = urllib.parse.urlencode(query or {})
    url = f"{BACKEND}{path}" + (f"?{q}" if q else "")
    r = urllib.request.Request(
        url,
        headers={
            "xc-token": token,
            "Accept": "application/json",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            body = resp.read()
            return resp.status, json.loads(body.decode("utf-8", "replace") or "{}")
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            data = json.loads(raw) if raw else {}
        except Exception:
            data = {"raw": raw[:500]}
        return e.code, data


def count_list(data) -> int | None:
    if isinstance(data, dict):
        if "pageInfo" in data and "totalRows" in (data.get("pageInfo") or {}):
            return int(data["pageInfo"]["totalRows"])
        lst = data.get("list")
        if isinstance(lst, list):
            return len(lst)
    return None


def main() -> int:
    if not VIEWER or not TABLE or not VIEW:
        print(
            "Set NC_VIEWER_TOKEN, NC_TABLE_ID, NC_VIEW_ID "
            "(optional NC_DISABLED_VIEW_ID, NC_OWNER_TOKEN, NC_BACKEND)",
            file=sys.stderr,
        )
        return 2

    fails = []

    # 1) no viewId — expect auto-bind (200 + filtered) OR 400 if multi-view
    st, data = req(f"/api/v2/tables/{TABLE}/records", VIEWER, {"limit": 1})
    print("NO_VIEWID", st, "count?", count_list(data), "msg", str(data)[:200])
    if st == 200:
        n0 = count_list(data)
        st2, data2 = req(
            f"/api/v2/tables/{TABLE}/records",
            VIEWER,
            {"limit": 1, "viewId": VIEW},
        )
        n1 = count_list(data2)
        print("WITH_VIEWID", st2, "count?", n1)
        if st2 != 200:
            fails.append("explicit viewId should be 200")
        # pageInfo totalRows preferred
        stc, datac = req(f"/api/v2/tables/{TABLE}/records/count", VIEWER, {})
        stc2, datac2 = req(
            f"/api/v2/tables/{TABLE}/records/count", VIEWER, {"viewId": VIEW}
        )
        print("COUNT_NO_VIEW", stc, datac)
        print("COUNT_VIEW", stc2, datac2)
        c0 = datac.get("count") if isinstance(datac, dict) else None
        c1 = datac2.get("count") if isinstance(datac2, dict) else None
        if c0 is not None and c1 is not None and c0 != c1:
            fails.append(f"auto-bind count {c0} != view count {c1}")
    elif st == 400:
        print("NO_VIEWID_MULTI_OK (requires viewId)")
    else:
        fails.append(f"no viewId expected 200(auto) or 400, got {st}")

    # 2) explicit good viewId
    st, data = req(
        f"/api/v2/tables/{TABLE}/records", VIEWER, {"limit": 1, "viewId": VIEW}
    )
    if st != 200:
        fails.append(f"good viewId expected 200 got {st}")

    # 3) disabled viewId
    if DISABLED:
        st, data = req(
            f"/api/v2/tables/{TABLE}/records",
            VIEWER,
            {"limit": 1, "viewId": DISABLED},
        )
        print("DISABLED_VIEW", st, str(data)[:200])
        if st not in (403, 401):
            fails.append(f"disabled viewId expected 403 got {st}")

    # 4) owner regression
    if OWNER:
        st, data = req(f"/api/v2/tables/{TABLE}/records", OWNER, {"limit": 1})
        print("OWNER_NO_VIEWID", st, "count?", count_list(data))
        if st != 200:
            fails.append(f"owner no viewId expected 200 got {st}")
        stc, datac = req(f"/api/v2/tables/{TABLE}/records/count", OWNER, {})
        stc2, datac2 = req(
            f"/api/v2/tables/{TABLE}/records/count", OWNER, {"viewId": VIEW}
        )
        c0 = datac.get("count") if isinstance(datac, dict) else None
        c1 = datac2.get("count") if isinstance(datac2, dict) else None
        print("OWNER_COUNTS", c0, c1)
        if c0 is not None and c1 is not None and c0 < c1:
            fails.append("owner full-table count should be >= view count")

    if fails:
        print("FAILS", fails)
        return 1
    print("PROBE_VIEW_ACL_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
