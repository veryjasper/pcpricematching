import argparse
import json
import urllib.request
from datetime import date, datetime, timezone, timedelta
from pathlib import Path
from typing import Any

TZ_TAIPEI = timezone(timedelta(hours=8))
VALID_MODELS = {"16IMH10", "16AKP10", "ThinkBook16G8", "OmniBook3_16"}


def _alert_dedup_key(alert: dict[str, Any]) -> str:
    return f"{alert.get('type', '')}|{alert.get('fingerprint', '')}|{alert.get('net_price', '')}"


def evaluate_alerts(
    dashboard_bundle: dict[str, Any],
    price_trends: dict[str, Any] | None,
    rules: dict[str, Any],
) -> dict[str, Any]:
    targets = rules.get("target_net_prices", {})
    alerts: list[dict[str, Any]] = []

    # 1. Target price hit — strictly ONLY on gate-passed ACTIVE whitelist cards
    if rules.get("notify_on_target_hit", True):
        for card in dashboard_bundle.get("cards", []):
            model = card.get("model_code", "")
            if model not in VALID_MODELS:
                continue
            target_p = targets.get(model)
            net_p = card.get("net_price")
            if isinstance(target_p, (int, float)) and isinstance(net_p, (int, float)) and 0 < net_p <= target_p:
                alerts.append({
                    "severity": "HIGH",
                    "type": "TARGET_PRICE_HIT",
                    "model_code": model,
                    "channel": card.get("channel", ""),
                    "fingerprint": card.get("fingerprint", ""),
                    "net_price": int(net_p),
                    "target_price": int(target_p),
                    "url": card.get("url", ""),
                    "message": f"[達標] {model} ({card.get('channel', '')}) 實付淨價 NT$ {int(net_p):,} <= 目標 NT$ {int(target_p):,}",
                })

    # 2. New All-Time Low (ATL) — strictly ONLY on eligible series from history_tracker
    if rules.get("notify_on_new_atl", True) and price_trends:
        for s in price_trends.get("series", []):
            if s.get("is_new_atl") and s.get("atl_net_price") is not None and s.get("model_code") in VALID_MODELS:
                alerts.append({
                    "severity": "MEDIUM",
                    "type": "NEW_ATL",
                    "model_code": s["model_code"],
                    "channel": s.get("channel", ""),
                    "fingerprint": s.get("fingerprint", ""),
                    "net_price": int(s["atl_net_price"]),
                    "delta_from_prev": s.get("delta_from_prev", 0),
                    "message": f"[歷史新低] {s['model_code']} ({s.get('channel', '')}) 實付淨價 NT$ {int(s['atl_net_price']):,}（較前次 {s.get('delta_from_prev', 0):+d}）",
                })

    # 3. STALE_LINK alerts from blocked list
    if rules.get("notify_on_stale_link", True):
        for b in dashboard_bundle.get("blocked", []):
            reasons = b.get("block_reasons", [])
            if "STATUS_STALE_LINK" in reasons:
                alerts.append({
                    "severity": "WARN",
                    "type": "STALE_LINK_BLOCKED",
                    "model_code": b.get("model_code", ""),
                    "channel": b.get("channel", ""),
                    "fingerprint": b.get("fingerprint", ""),
                    "url": b.get("url", ""),
                    "message": f"[停售阻擋] {b.get('model_code', '')} ({b.get('channel', '')}) 已標記 STALE_LINK 並排除先導卡",
                })

    return {
        "evaluated_at": datetime.now(TZ_TAIPEI).strftime("%Y-%m-%d %H:%M:%S %z"),
        "alert_count": len(alerts),
        "suppressed_count": 0,
        "alerts": alerts,
        "suppressed_alerts": [],
    }


def apply_cooldown(
    payload: dict[str, Any],
    state_path: Path,
    cooldown_days: int = 3,
    run_date: str | None = None,
) -> dict[str, Any]:
    """警示去重與冷卻防洗版：冷卻期內相同 (type, fingerprint, net_price) 僅派發一次，價格變動立即解除冷卻"""
    cd_days = max(0, int(cooldown_days or 0))
    today_str = run_date or datetime.now(TZ_TAIPEI).strftime("%Y-%m-%d")
    today_d = date.fromisoformat(today_str)

    state: dict[str, str] = {}
    if state_path.exists():
        try:
            loaded = json.loads(state_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                state = {str(k): str(v) for k, v in loaded.items()}
        except Exception:
            state = {}

    active_alerts: list[dict[str, Any]] = []
    suppressed_alerts: list[dict[str, Any]] = []

    for alert in payload.get("alerts", []):
        key = _alert_dedup_key(alert)
        last_sent_str = state.get(key)
        is_suppressed = False
        if cd_days > 0 and last_sent_str:
            try:
                last_d = date.fromisoformat(last_sent_str)
                if 0 <= (today_d - last_d).days < cd_days:
                    is_suppressed = True
            except ValueError:
                pass

        if is_suppressed:
            sup_item = dict(alert)
            sup_item["suppressed_reason"] = f"COOLDOWN_{cd_days}D_LAST_SENT_{last_sent_str}"
            suppressed_alerts.append(sup_item)
        else:
            active_alerts.append(alert)
            state[key] = today_str

    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    updated = dict(payload)
    updated["alerts"] = active_alerts
    updated["alert_count"] = len(active_alerts)
    updated["suppressed_alerts"] = suppressed_alerts
    updated["suppressed_count"] = len(suppressed_alerts)
    updated["cooldown_days"] = cd_days
    return updated


def format_digest(payload: dict[str, Any]) -> str:
    sup_cnt = int(payload.get("suppressed_count", 0) or 0)
    sup_note = f"（另有 {sup_cnt} 則重複警示於冷卻期內已略過）" if sup_cnt > 0 else ""
    lines = [
        f"筆電 #2 每日警示摘要（{payload['evaluated_at']}）",
        f"共觸發 {payload['alert_count']} 則新通知{sup_note}：",
    ]
    if not payload["alerts"]:
        lines.append("- 本輪次無新增達標、歷史新低或停售警示。")
    else:
        for a in payload["alerts"]:
            lines.append(f"- {a['message']}")
    return "\n".join(lines) + "\n"


def build_webhook_body(
    payload: dict[str, Any],
    digest_text: str,
    webhook_format: str = "generic",
    telegram_chat_id: str = "",
) -> dict[str, Any]:
    """依目標平台組裝 Webhook JSON body：generic / discord / telegram"""
    fmt = str(webhook_format or "generic").strip().lower()
    if fmt == "discord":
        return {"content": digest_text[:1990]}
    if fmt == "telegram":
        body: dict[str, Any] = {"text": digest_text[:4000], "disable_web_page_preview": True}
        if telegram_chat_id:
            body["chat_id"] = telegram_chat_id
        return body
    return {"text": digest_text, "payload": payload}


def post_webhook(
    webhook_url: str,
    payload: dict[str, Any],
    digest_text: str,
    webhook_format: str = "generic",
    telegram_chat_id: str = "",
) -> int:
    body_dict = build_webhook_body(payload, digest_text, webhook_format=webhook_format, telegram_chat_id=telegram_chat_id)
    body = json.dumps(body_dict, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        webhook_url,
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.getcode()


def main() -> None:
    parser = argparse.ArgumentParser(description="筆電 #2 目標價／ATL／停售警示派發器 (v2.7 — 支援冷卻防洗版與 Discord/Telegram)")
    parser.add_argument("--bundle", required=True, type=Path, help="dashboard_bundle.json 路徑")
    parser.add_argument("--trends", type=Path, default=None, help="price_trends.json 路徑（選填）")
    parser.add_argument("--rules", required=True, type=Path, help="alert_rules.json 路徑")
    parser.add_argument("--state", type=Path, default=None, help="選填：alert_state.json 冷卻記憶檔路徑")
    parser.add_argument("--date", default=None, help="選填：指定評估日期 YYYY-MM-DD")
    parser.add_argument("--out-json", default=Path("alerts_out.json"), type=Path)
    parser.add_argument("--out-txt", default=Path("alerts_digest.txt"), type=Path)
    parser.add_argument("--webhook-url", default="", help="選填：接收 JSON POST 的 Webhook URL")
    parser.add_argument("--webhook-format", choices=["generic", "discord", "telegram"], default="generic")
    parser.add_argument("--telegram-chat-id", default="", help="Telegram 模式選填 chat_id")
    parser.add_argument("--dry-run", action="store_true", help="僅產生檔案，不發送外部 Webhook")
    args = parser.parse_args()

    bundle = json.loads(args.bundle.read_text(encoding="utf-8"))
    trends = json.loads(args.trends.read_text(encoding="utf-8")) if (args.trends and args.trends.exists()) else None
    rules = json.loads(args.rules.read_text(encoding="utf-8"))

    payload = evaluate_alerts(bundle, trends, rules)
    if args.state:
        payload = apply_cooldown(payload, args.state, cooldown_days=int(rules.get("cooldown_days", 3)), run_date=args.date)
    digest = format_digest(payload)

    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    args.out_txt.write_text(digest, encoding="utf-8")

    if args.webhook_url and not args.dry_run and payload["alert_count"] > 0:
        code = post_webhook(
            args.webhook_url,
            payload,
            digest,
            webhook_format=args.webhook_format,
            telegram_chat_id=args.telegram_chat_id,
        )
        print(f"Webhook ({args.webhook_format}) 已送出（HTTP {code}），共 {payload['alert_count']} 則警示")
    else:
        print(f"警示評估完成（新觸發 {payload['alert_count']} 則、冷卻略過 {payload['suppressed_count']} 則）→ {args.out_txt}")


if __name__ == "__main__":
    main()
