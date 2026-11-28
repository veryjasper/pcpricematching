import argparse
import json
import shutil
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

import alert_dispatcher as ad  # noqa: E402
import channel_csv_importer as cci  # noqa: E402
import history_tracker as ht  # noqa: E402
import laptop_normalizer as ln  # noqa: E402
import local_price_fetcher as lpf  # noqa: E402
import pipeline_orchestrator as po  # noqa: E402

TZ_TAIPEI = timezone(timedelta(hours=8))
DASHBOARD_INJECT_MARKER = "<!-- __INITIAL_DASHBOARD_DATA_SLOT__ -->"
SCORER_INJECT_MARKER = "<!-- __INITIAL_SCORER_BUNDLE_SLOT__ -->"
INDEX_INJECT_MARKER = "<!-- __INITIAL_INDEX_DATA_SLOT__ -->"


def run_doctor(input_path: Path, rules_path: Path) -> dict[str, Any]:
    """上線前環境與資料健檢：檢查輸入檔、規則檔、範例網址比例與白名單合規狀況"""
    issues: list[str] = []
    if not input_path.exists():
        issues.append(f"找不到輸入檔：{input_path}")
    if not rules_path.exists():
        issues.append(f"找不到警示規則檔：{rules_path}")

    records: list[dict[str, Any]] = []
    pcoin_ignored = 0
    if input_path.exists():
        if input_path.suffix.lower() == ".csv":
            records, stats = cci.convert_csv_to_laptop_records(input_path)
            pcoin_ignored = stats["ignored_pcoin_total"]
        else:
            records = json.loads(input_path.read_text(encoding="utf-8"))

    placeholder_cnt = sum(1 for r in records if lpf.is_placeholder_url(str(r.get("url", ""))))
    real_url_cnt = len(records) - placeholder_cnt
    unknown_models = sorted({
        ln.sanitize_token(r.get("model_code", ""))
        for r in records
        if ln.sanitize_token(r.get("model_code", "")) not in ln.VALID_MODELS
    })
    if unknown_models:
        issues.append(f"包含非白名單機型：{unknown_models}")

    rules_ok = False
    if rules_path.exists():
        try:
            rules = json.loads(rules_path.read_text(encoding="utf-8"))
            rules_ok = isinstance(rules.get("target_net_prices"), dict)
        except Exception as exc:
            issues.append(f"警示規則檔 JSON 格式錯誤：{exc}")

    ready_for_live = len(issues) == 0 and rules_ok and real_url_cnt > 0 and placeholder_cnt == 0
    return {
        "python_version": sys.version.split()[0],
        "input_file": str(input_path),
        "total_records": len(records),
        "real_url_count": real_url_cnt,
        "placeholder_url_count": placeholder_cnt,
        "ignored_pcoin_total": pcoin_ignored,
        "unknown_models": unknown_models,
        "rules_valid": rules_ok,
        "ready_for_live": ready_for_live,
        "issues": issues,
        "recommendation": (
            "已就緒，可執行 --live 正式連網查價。"
            if ready_for_live
            else f"目前仍有 {placeholder_cnt} 筆範例網址，請先在 {input_path.name} 填入真實賣場連結再切換 --live。"
        ),
    }


def render_live_dashboard_html(
    template_path: Path,
    bundle: dict[str, Any],
    trends: dict[str, Any],
    alerts_payload: dict[str, Any],
) -> str | None:
    """將最新追蹤資料內嵌進 pilot_dashboard.html，產出零點擊自動載入的獨立儀表板檔"""
    if not template_path.exists():
        return None
    html_text = template_path.read_text(encoding="utf-8")
    payload_json = json.dumps(
        {"bundle": bundle, "trends": trends, "alerts": alerts_payload},
        ensure_ascii=False,
    ).replace("</", "<\\/")
    script_tag = f"<script>window.__INITIAL_DASHBOARD_DATA__ = {payload_json};</script>"
    if DASHBOARD_INJECT_MARKER in html_text:
        return html_text.replace(DASHBOARD_INJECT_MARKER, script_tag, 1)
    return html_text.replace("</head>", f"  {script_tag}\n</head>", 1)


def render_live_scorer_html(
    template_path: Path,
    bundle: dict[str, Any],
) -> str | None:
    """將最新 dashboard_bundle 內嵌進 scorer_app.html，產出零點擊自動載入的筆電評分器"""
    if not template_path.exists():
        return None
    html_text = template_path.read_text(encoding="utf-8")
    payload_json = json.dumps(bundle, ensure_ascii=False).replace("</", "<\\/")
    script_tag = f"<script>window.__INITIAL_SCORER_BUNDLE__ = {payload_json};</script>"
    if SCORER_INJECT_MARKER in html_text:
        return html_text.replace(SCORER_INJECT_MARKER, script_tag, 1)
    return html_text.replace("</head>", f"  {script_tag}\n</head>", 1)


def render_live_index_html(
    template_path: Path,
    run_date: str,
    bundle: dict[str, Any],
    alerts_payload: dict[str, Any],
    placeholder_url_count: int = 0,
) -> str | None:
    """產出一頁白話總控台 index_live.html，集中顯示今日結論、就緒度提醒與快速跳轉連結"""
    if not template_path.exists():
        return None
    html_text = template_path.read_text(encoding="utf-8")
    index_data = {
        "is_live": True,
        "run_date": run_date,
        "built_at": bundle.get("built_at", ""),
        "placeholder_url_count": placeholder_url_count,
        "summary": {
            "compiled_count": bundle.get("summary", {}).get("compiled_count", 0),
            "blocked_count": bundle.get("summary", {}).get("blocked_count", 0),
            "alert_count": alerts_payload.get("alert_count", 0),
            "suppressed_alert_count": alerts_payload.get("suppressed_count", 0),
        },
        "links": {
            "dashboard": "pilot_dashboard_live.html",
            "scorer": "scorer_live.html",
            "packager": "../../handoff_packager.html",
        },
        "cards": bundle.get("cards", []),
        "alerts": alerts_payload.get("alerts", []),
    }
    payload_json = json.dumps(index_data, ensure_ascii=False).replace("</", "<\\/")
    script_tag = f"<script>window.__INITIAL_INDEX_DATA__ = {payload_json};</script>"
    if INDEX_INJECT_MARKER in html_text:
        return html_text.replace(INDEX_INJECT_MARKER, script_tag, 1)
    return html_text.replace("</head>", f"  {script_tag}\n</head>", 1)


def run_daily_pipeline(
    input_path: Path,
    work_dir: Path,
    rules_path: Path,
    run_date: str | None = None,
    mock_fetch: bool = True,
    webhook_url: str = "",
    webhook_format: str = "generic",
    telegram_chat_id: str = "",
) -> dict[str, Any]:
    stamp_date = run_date or datetime.now(TZ_TAIPEI).strftime("%Y-%m-%d")
    run_dir = work_dir / "runs" / stamp_date
    latest_dir = work_dir / "latest"
    ledger_path = work_dir / "price_history.jsonl"
    alert_state_path = work_dir / "alert_state.json"

    run_dir.mkdir(parents=True, exist_ok=True)
    latest_dir.mkdir(parents=True, exist_ok=True)

    # 0. Auto-convert CSV input (strictly stripping P-coins / bonus points)
    effective_input = input_path
    csv_stats: dict[str, int] | None = None
    if input_path.suffix.lower() == ".csv":
        records, csv_stats = cci.convert_csv_to_laptop_records(input_path)
        effective_input = run_dir / "imported_from_csv.json"
        effective_input.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")

    raw_loaded = json.loads(effective_input.read_text(encoding="utf-8"))
    placeholder_cnt = sum(1 for r in raw_loaded if lpf.is_placeholder_url(str(r.get("url", ""))))

    # 1. Fetch (mock or live via unified local_price_fetcher)
    fetched_path = run_dir / "fetched.json"
    if mock_fetch:
        lpf.run_mock_batch(effective_input, fetched_path)
    else:
        lpf.run_live_batch(effective_input, fetched_path)

    # 2. Orchestrate (auto-diff against latest/normalized.json if present)
    prev_norm = latest_dir / "normalized.json"
    bundle = po.run_orchestrator(fetched_path, run_dir, prev_normalized_path=prev_norm if prev_norm.exists() else None)

    # 3. Record history & compute ATL trends
    norm_rows = ln.load_records(run_dir / "normalized.json")
    added_hist = ht.append_snapshot(ledger_path, norm_rows, run_date=stamp_date)
    trends = ht.compute_trends(ht.load_history(ledger_path))
    (run_dir / "price_trends.json").write_text(json.dumps(trends, ensure_ascii=False, indent=2), encoding="utf-8")
    (run_dir / "trend_report.md").write_text(ht.render_trend_markdown(trends), encoding="utf-8")

    # 4. Evaluate alerts + apply cooldown deduplication
    rules = json.loads(rules_path.read_text(encoding="utf-8"))
    raw_alerts = ad.evaluate_alerts(bundle, trends, rules)
    alerts_payload = ad.apply_cooldown(
        raw_alerts,
        alert_state_path,
        cooldown_days=int(rules.get("cooldown_days", 3)),
        run_date=stamp_date,
    )
    digest_text = ad.format_digest(alerts_payload)
    (run_dir / "alerts_out.json").write_text(json.dumps(alerts_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (run_dir / "alerts_digest.txt").write_text(digest_text, encoding="utf-8")

    if webhook_url and alerts_payload["alert_count"] > 0:
        ad.post_webhook(
            webhook_url,
            alerts_payload,
            digest_text,
            webhook_format=webhook_format,
            telegram_chat_id=telegram_chat_id,
        )

    # 5. Render zero-click live dashboard, scorer & hub index HTML
    live_html = render_live_dashboard_html(BASE_DIR / "pilot_dashboard.html", bundle, trends, alerts_payload)
    if live_html:
        (run_dir / "pilot_dashboard_live.html").write_text(live_html, encoding="utf-8")

    live_scorer = render_live_scorer_html(BASE_DIR / "scorer_app.html", bundle)
    if live_scorer:
        (run_dir / "scorer_live.html").write_text(live_scorer, encoding="utf-8")

    live_index = render_live_index_html(
        BASE_DIR / "index.html",
        stamp_date,
        bundle,
        alerts_payload,
        placeholder_url_count=placeholder_cnt,
    )
    if live_index:
        (run_dir / "index_live.html").write_text(live_index, encoding="utf-8")

    # 6. Sync latest/
    for fname in (
        "normalized.json",
        "diff_report.json",
        "pilot_cards.json",
        "pilot_cards.html",
        "blocked_listings.json",
        "dashboard_bundle.json",
        "daily_report.md",
        "price_trends.json",
        "trend_report.md",
        "alerts_out.json",
        "alerts_digest.txt",
        "pilot_dashboard_live.html",
        "scorer_live.html",
        "index_live.html",
    ):
        src = run_dir / fname
        if src.exists():
            shutil.copy2(src, latest_dir / fname)

    summary: dict[str, Any] = {
        "run_date": stamp_date,
        "input_source": str(input_path.name),
        "mock_fetch": mock_fetch,
        "placeholder_url_count": placeholder_cnt,
        "compiled_count": bundle["summary"]["compiled_count"],
        "blocked_count": bundle["summary"]["blocked_count"],
        "diff_count": bundle["summary"]["diff_count"],
        "history_rows_added": added_hist,
        "alert_count": alerts_payload["alert_count"],
        "suppressed_alert_count": alerts_payload["suppressed_count"],
        "live_dashboard_ready": (latest_dir / "pilot_dashboard_live.html").exists(),
        "live_scorer_ready": (latest_dir / "scorer_live.html").exists(),
        "live_index_ready": (latest_dir / "index_live.html").exists(),
        "latest_dir": str(latest_dir),
    }
    if csv_stats is not None:
        summary["csv_import"] = csv_stats

    (latest_dir / "execution_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="筆電 #2 本地端每日一條龍執行器 (v2.8 — 含 --doctor 上線健檢與多平台通知)")
    parser.add_argument("-i", "--input", default=BASE_DIR / "sample_laptops.json", type=Path, help="支援 .json 或中文賣場 .csv")
    parser.add_argument("--work-dir", default=Path("daily_run"), type=Path)
    parser.add_argument("--rules", default=BASE_DIR / "alert_rules.json", type=Path)
    parser.add_argument("--date", default=None, help="指定執行日期 YYYY-MM-DD（選填）")
    parser.add_argument("--live", action="store_true", help="啟用真實網路查價（PChome/momo/Shopee/CoolPC；預設為安全離線模式）")
    parser.add_argument("--doctor", action="store_true", help="執行上線前環境與範例網址健檢（不寫入帳本）")
    parser.add_argument("--webhook-url", default="", help="選填：警示 Webhook URL")
    parser.add_argument("--webhook-format", choices=["generic", "discord", "telegram"], default="generic")
    parser.add_argument("--telegram-chat-id", default="", help="Telegram 模式選填 chat_id")
    args = parser.parse_args()

    if args.doctor:
        report = run_doctor(args.input, args.rules)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return

    summary = run_daily_pipeline(
        input_path=args.input,
        work_dir=args.work_dir,
        rules_path=args.rules,
        run_date=args.date,
        mock_fetch=not args.live,
        webhook_url=args.webhook_url,
        webhook_format=args.webhook_format,
        telegram_chat_id=args.telegram_chat_id,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
