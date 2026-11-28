#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
url_health_check.py — 複核卡網址自動化存活監測工具（v23：併發多卡監測＋跨次退化警報）
- 嚴守 F5 規則 1：本工具僅偵測 HTTP 連線存活狀態（監控高變動頁如 8f 是否下架），絕不取代人工跨日截圖複核。
- v23 升級：
  * 支援同時傳入多張 8 欄 Markdown 複核卡（例如階段一 26 列＋階段二 18 列＝44 列）
  * ThreadPoolExecutor 併發偵測，大幅縮短全站巡檢時間並維持原始列序
  * 支援 --prev <上次 url_health_report.json> 跨次比對，自動標出從 ALIVE 退化為 DOWN / REDIRECT / WAF_OR_BLOCKED 的警報條目
- 支援 --self-test：啟動本機暫時 HTTP 伺服器實測 200 / 301 / 403 / 404 與退化警報。
"""
import argparse
import concurrent.futures
import http.server
import json
import re
import socketserver
import tempfile
import threading
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

URL_RE = re.compile(r"https?://[^\s\)\"'>]+")
DEFAULT_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"


def extract_card_urls(card_path: Path) -> list:
    items = []
    for line in card_path.read_text(encoding="utf-8").splitlines():
        if line.startswith("|") and not line.startswith("|---") and not line.startswith("| # "):
            parts = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(parts) == 8:
                m = URL_RE.search(parts[3])
                if m:
                    items.append({"id": parts[0], "url": m.group(0), "card": card_path.name})
    return items


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def check_url(url: str, timeout: float = 10.0, user_agent: str = DEFAULT_UA) -> dict:
    opener = urllib.request.build_opener(_NoRedirect)
    for method in ("HEAD", "GET"):
        req = urllib.request.Request(url, method=method, headers={"User-Agent": user_agent})
        try:
            with opener.open(req, timeout=timeout) as resp:
                code = resp.status
                return {"url": url, "http_status": code, "state": "ALIVE" if 200 <= code < 300 else "OTHER", "location": resp.headers.get("Location", "")}
        except urllib.error.HTTPError as e:
            code = e.code
            if method == "HEAD" and code in (403, 405, 501):
                continue
            if 300 <= code < 400:
                return {"url": url, "http_status": code, "state": "REDIRECT", "location": e.headers.get("Location", "")}
            if code in (403, 429):
                return {"url": url, "http_status": code, "state": "WAF_OR_BLOCKED", "location": ""}
            return {"url": url, "http_status": code, "state": "DOWN", "location": ""}
        except Exception as e:
            return {"url": url, "http_status": 0, "state": "DOWN", "location": str(e)[:120]}
    return {"url": url, "http_status": 0, "state": "DOWN", "location": ""}


def check_items_concurrent(items: list, timeout: float = 10.0, max_workers: int = 6) -> list:
    if not items:
        return []
    workers = max(1, min(max_workers, len(items)))
    ordered = [None] * len(items)
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        fut_map = {ex.submit(check_url, it["url"], timeout): (idx, it) for idx, it in enumerate(items)}
        for fut in concurrent.futures.as_completed(fut_map):
            idx, it = fut_map[fut]
            res = fut.result()
            ordered[idx] = {"id": it["id"], "card": it.get("card", ""), **res}
    return ordered


def compute_degradation_alerts(prev_results: list, curr_results: list) -> list:
    prev_map = {r["id"]: r for r in (prev_results or []) if "id" in r}
    alerts = []
    for r in curr_results:
        old = prev_map.get(r["id"])
        if not old:
            continue
        if old.get("state") == "ALIVE" and r.get("state") != "ALIVE":
            alerts.append({
                "id": r["id"],
                "prev_state": old.get("state"),
                "curr_state": r.get("state"),
                "http_status": r.get("http_status"),
                "url": r.get("url"),
            })
    return alerts


def run_self_test():
    class Handler(http.server.BaseHTTPRequestHandler):
        def _send(self, code, headers=None):
            self.send_response(code)
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()

        def do_HEAD(self):
            if self.path == "/ok":
                self._send(200)
            elif self.path == "/moved":
                self._send(301, {"Location": "/ok"})
            elif self.path == "/waf":
                self._send(403)
            else:
                self._send(404)

        def do_GET(self):
            self.do_HEAD()

        def log_message(self, format, *args):
            pass

    with socketserver.TCPServer(("127.0.0.1", 0), Handler) as httpd:
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        try:
            items = [
                {"id": "1a", "url": f"http://127.0.0.1:{port}/ok", "card": "p1.md"},
                {"id": "2a", "url": f"http://127.0.0.1:{port}/moved", "card": "p1.md"},
                {"id": "5a", "url": f"http://127.0.0.1:{port}/waf", "card": "p1.md"},
                {"id": "8f", "url": f"http://127.0.0.1:{port}/gone", "card": "p1.md"},
            ]
            curr = check_items_concurrent(items, timeout=3.0, max_workers=4)
            by_id = {r["id"]: r for r in curr}
            assert by_id["1a"]["state"] == "ALIVE" and by_id["1a"]["http_status"] == 200
            assert by_id["2a"]["state"] == "REDIRECT" and by_id["2a"]["http_status"] == 301
            assert by_id["5a"]["state"] == "WAF_OR_BLOCKED" and by_id["5a"]["http_status"] == 403
            assert by_id["8f"]["state"] == "DOWN" and by_id["8f"]["http_status"] == 404

            prev = [{"id": "8f", "state": "ALIVE", "http_status": 200}, {"id": "1a", "state": "ALIVE", "http_status": 200}]
            alerts = compute_degradation_alerts(prev, curr)
            assert len(alerts) == 1 and alerts[0]["id"] == "8f" and alerts[0]["curr_state"] == "DOWN"
        finally:
            httpd.shutdown()
    print("URL_HEALTH_CHECK_SELF_TEST_PASSED")


def main():
    ap = argparse.ArgumentParser(description="複核卡網址併發存活監測與退化警報（依 F5 規則 1 僅供存活偵測，不取代人工截圖）")
    ap.add_argument("cards", nargs="*", help="一或多張複核卡 Markdown 路徑")
    ap.add_argument("-o", "--out-dir", default="health_out", help="輸出報告資料夾")
    ap.add_argument("--prev", default="", help="前一次 url_health_report.json 路徑（選填，用於偵測下架退化警報）")
    ap.add_argument("--timeout", type=float, default=10.0, help="單頁逾時秒數")
    ap.add_argument("--workers", type=int, default=6, help="併發執行緒數")
    ap.add_argument("--self-test", action="store_true", help="執行本機 HTTP 200/301/403/404 與退化警報自測")
    args = ap.parse_args()

    if args.self_test:
        run_self_test()
        return
    if not args.cards:
        ap.error("請指定至少一張複核卡路徑，或使用 --self-test")

    items = []
    for cp in args.cards:
        items.extend(extract_card_urls(Path(cp)))

    prev_results = []
    if args.prev and Path(args.prev).exists():
        try:
            prev_results = json.loads(Path(args.prev).read_text(encoding="utf-8")).get("results", [])
        except Exception:
            prev_results = []

    results = check_items_concurrent(items, timeout=args.timeout, max_workers=args.workers)
    alerts = compute_degradation_alerts(prev_results, results)

    ts = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S %z")
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = {
        "checked_at": ts,
        "f5_notice": "自動化 HTTP 連線存活偵測，依 F5 規則 1 絕不取代人工跨日截圖複核。",
        "cards": [Path(c).name for c in args.cards],
        "total": len(results),
        "alive": sum(1 for r in results if r["state"] == "ALIVE"),
        "redirect": sum(1 for r in results if r["state"] == "REDIRECT"),
        "waf_or_blocked": sum(1 for r in results if r["state"] == "WAF_OR_BLOCKED"),
        "down": sum(1 for r in results if r["state"] == "DOWN"),
        "alerts_count": len(alerts),
        "alerts": alerts,
        "results": results,
    }
    (out_dir / "url_health_report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# 複核卡網址存活偵測報告（v23 併發多卡版）",
        "",
        f"- 偵測時間：`{ts}`",
        f"- 涵蓋複核卡：{', '.join(summary['cards'])}",
        f"- 總計：{summary['total']}｜存活：{summary['alive']}｜轉址：{summary['redirect']}｜WAF 擋爬：{summary['waf_or_blocked']}｜失效/異常：{summary['down']}｜退化警報：{summary['alerts_count']}",
        "- 聲明：本報表僅供監測頁面是否下架（如高變動頁 `8f`），依 F5 規則 1 不可取代人工跨日截圖。",
        "",
    ]
    if alerts:
        lines += [
            "## ⚠ 跨次狀態退化警報（原 ALIVE 現已異動）",
            "| 編號 | 前次狀態 | 本次狀態 | HTTP | 網址 |",
            "|---|---|---|---|---|",
        ]
        for a in alerts:
            lines.append(f"| `{a['id']}` | `{a['prev_state']}` | `{a['curr_state']}` | `{a['http_status']}` | {a['url']} |")
        lines.append("")

    lines += [
        "## 全量明細",
        "| 編號 | 狀態 | HTTP | 網址 |",
        "|---|---|---|---|",
    ]
    for r in results:
        lines.append(f"| `{r['id']}` | `{r['state']}` | `{r['http_status']}` | {r['url']} |")
    (out_dir / "url_health_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"HEALTH_CHECK_DONE: total={summary['total']} alive={summary['alive']} down={summary['down']} alerts={summary['alerts_count']} -> {out_dir}")


if __name__ == "__main__":
    main()
