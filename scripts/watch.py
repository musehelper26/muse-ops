#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""muse-ops 探针（GitHub Actions 常开主机版）

做三件事：
  1. 读 ntfy 公告板（muse-t4-cluster-5f2c9b），找出最新的 agg / colab 公网地址；
  2. 探测这些地址（聚合入口状态页、Colab vLLM /v1/models）；
  3. 生成 status.json 交给 workflow 推到 status 分支（raw.githubusercontent.com 可直接读）。

环境变量（都可选）：
  NTFY_TOPIC   公告板主题，默认 muse-t4-cluster-5f2c9b
  NTFY_BASE    默认 https://ntfy.sh
  AGG_URL      覆盖公告板里的聚合入口，如 https://xxx.free.pinggy.net
  COLAB_URL    覆盖公告板里的 Colab 直连地址，如 https://yyy.free.pinggy.net/v1
  COLAB_API_KEY Colab vLLM 的 api key（secret），有就带 Authorization 探测
"""
import datetime
import json
import os
import platform
import sys
import time
import urllib.error
import urllib.request

NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "muse-t4-cluster-5f2c9b")
NTFY_BASE = os.environ.get("NTFY_BASE", "https://ntfy.sh").rstrip("/")
UA = "muse-ops-watch/1.0 (github-actions)"


def req(url, timeout=15, headers=None):
    h = {"User-Agent": UA}
    if headers:
        h.update(headers)
    r = urllib.request.Request(url, headers=h)
    t0 = time.time()
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            body = resp.read(300000)
            return {
                "ok": 200 <= resp.status < 400,
                "http": resp.status,
                "ms": int((time.time() - t0) * 1000),
                "bytes": len(body),
                "body": body,
            }
    except urllib.error.HTTPError as e:
        return {
            "ok": False,
            "http": e.code,
            "ms": int((time.time() - t0) * 1000),
            "bytes": 0,
            "body": b"",
            "error": "HTTP %s" % e.code,
        }
    except Exception as e:  # noqa: BLE001
        return {
            "ok": False,
            "http": None,
            "ms": int((time.time() - t0) * 1000),
            "bytes": 0,
            "body": b"",
            "error": "%s: %s" % (type(e).__name__, str(e)[:200]),
        }


def read_board():
    """读公告板最近 12h 的消息，抽出最新的 agg / colab 地址。"""
    out = {"topic": NTFY_TOPIC, "ok": False, "count": 0, "agg": None, "colab": None}
    r = req("%s/%s/json?poll=1" % (NTFY_BASE, NTFY_TOPIC), timeout=20)
    out["http"] = r["http"]
    if not r["ok"] and r["http"] is None:
        out["error"] = r.get("error")
        return out
    out["ok"] = True
    msgs = []
    for line in r["body"].decode("utf-8", "replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            m = json.loads(line)
        except Exception:  # noqa: BLE001
            continue
        if m.get("event") == "message" and m.get("message"):
            msgs.append(m)
    out["count"] = len(msgs)
    for m in msgs:
        text = m["message"].strip()
        t = m.get("time")
        if text.startswith("agg http"):
            out["agg"] = {"url": text.split(None, 1)[1].strip(), "time": t}
        elif text.startswith("colab http"):
            out["colab"] = {"url": text.split(None, 1)[1].strip(), "time": t}
    out["last_messages"] = [
        {"time": m.get("time"), "text": m["message"][:160]} for m in msgs[-6:]
    ]
    return out


def probe_agg(url):
    url = url.rstrip("/")
    r = req(url + "/status")
    text = r["body"].decode("utf-8", "replace") if r["body"] else ""
    return {
        "url": url + "/status",
        "ok": bool(r["ok"] and r["bytes"] > 200),
        "http": r["http"],
        "ms": r["ms"],
        "bytes": r["bytes"],
        "error": r.get("error"),
        "has_status_word": ("状态" in text) or ("status" in text.lower()),
    }


def probe_colab(url, api_key):
    base = url.rstrip("/")
    if not base.endswith("/v1"):
        base += "/v1"
    headers = {}
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    r = req(base + "/models", timeout=20, headers=headers)
    model_ids = []
    if r["body"]:
        try:
            d = json.loads(r["body"].decode("utf-8", "replace"))
            model_ids = [x.get("id") for x in d.get("data", []) if isinstance(x, dict)]
        except Exception:  # noqa: BLE001
            pass
    return {
        "url": base + "/models",
        "ok": bool(r["ok"]),
        "http": r["http"],
        "ms": r["ms"],
        "models": model_ids,
        "error": r.get("error"),
    }


def main():
    now = datetime.datetime.now(datetime.timezone.utc)
    cst = datetime.timezone(datetime.timedelta(hours=8))
    status = {
        "updated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "updated_at_cst": now.astimezone(cst).strftime("%Y-%m-%d %H:%M:%S +0800"),
        "runner": {
            "host": platform.node(),
            "os": platform.platform(),
            "run_id": os.environ.get("GITHUB_RUN_ID"),
            "event": os.environ.get("GITHUB_EVENT_NAME"),
            "repo": os.environ.get("GITHUB_REPOSITORY"),
        },
    }

    board = read_board()
    status["board"] = board

    agg = os.environ.get("AGG_URL", "").strip() or ((board.get("agg") or {}).get("url"))
    colab = os.environ.get("COLAB_URL", "").strip() or ((board.get("colab") or {}).get("url"))

    probes = {}
    if agg:
        probes["agg_status"] = probe_agg(agg)
    else:
        probes["agg_status"] = {"ok": None, "note": "no agg url (board empty & AGG_URL unset)"}
    if colab:
        probes["colab_models"] = probe_colab(colab, os.environ.get("COLAB_API_KEY", "").strip())
    else:
        probes["colab_models"] = {"ok": None, "note": "no colab url (board empty & COLAB_URL unset)"}
    status["probes"] = probes
    status["inputs"] = {
        "agg_from_env": bool(os.environ.get("AGG_URL", "").strip()),
        "colab_from_env": bool(os.environ.get("COLAB_URL", "").strip()),
        "colab_api_key_set": bool(os.environ.get("COLAB_API_KEY", "").strip()),
    }

    with open("status.json", "w", encoding="utf-8") as f:
        json.dump(status, f, ensure_ascii=False, indent=1)

    # 给 Actions 页面看的摘要
    def mark(v):
        return "未探测" if v is None else ("✅" if v else "❌")

    lines = [
        "## muse-ops 探针",
        "",
        "- 时间：%s" % status["updated_at_cst"],
        "- 公告板 %s：%s 条消息（agg：%s / colab：%s）"
        % (NTFY_TOPIC, board.get("count"), (board.get("agg") or {}).get("url") or "—",
           (board.get("colab") or {}).get("url") or "—"),
        "- 聚合入口 /status：%s %s" % (mark(probes["agg_status"].get("ok")), probes["agg_status"]),
        "- Colab /v1/models：%s %s" % (mark(probes["colab_models"].get("ok")), probes["colab_models"]),
        "",
    ]
    summary = "\n".join(lines)
    print(summary)
    sp = os.environ.get("GITHUB_STEP_SUMMARY")
    if sp:
        with open(sp, "a", encoding="utf-8") as f:
            f.write(summary + "\n")


if __name__ == "__main__":
    main()
