import argparse
import csv
import hashlib
import html
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

TZ_TAIPEI = timezone(timedelta(hours=8))
MIN_SANE_LAPTOP_NET_PRICE = 10000
MAX_SANE_LAPTOP_NET_PRICE = 120000


def parse_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    return str(val or "").strip().lower() in {"1", "true", "yes", "y"}


def parse_int(val: Any) -> int | None:
    if val is None or str(val).strip() == "":
        return None
    try:
        return int(float(str(val).replace(",", "").strip()))
    except ValueError:
        return None


def load_rows(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix == ".json":
        return json.loads(path.read_text(encoding="utf-8"))
    if suffix == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    raise ValueError(f"不支援的格式：{suffix}（僅支援 .json / .csv）")


def evaluate_gate(row: dict[str, Any]) -> tuple[bool, list[str]]:
    """嚴格閘道檢查：全部通過才允許進入先導卡編譯與 ATL 統計"""
    reasons = []

    status = str(row.get("status", "ACTIVE")).strip().upper()
    if status != "ACTIVE":
        reasons.append(f"STATUS_{status}")

    can_compile_raw = row.get("can_compile_card", row.get("canCompileCard", True))
    if not parse_bool(can_compile_raw):
        reasons.append("CAN_COMPILE_FALSE")

    if "is_comparable" in row and not parse_bool(row.get("is_comparable")):
        reasons.append("NOT_COMPARABLE")

    if parse_bool(row.get("is_custom_upgrade", False)):
        reasons.append("CUSTOM_UPGRADE_EXCLUDED")

    net_price = parse_int(row.get("net_price"))
    if net_price is None or net_price <= 0:
        reasons.append("INVALID_NET_PRICE")
    elif net_price < MIN_SANE_LAPTOP_NET_PRICE or net_price > MAX_SANE_LAPTOP_NET_PRICE:
        reasons.append("PRICE_OUT_OF_SANE_RANGE")

    url = str(row.get("url", "")).strip()
    if not url.startswith(("http://", "https://")):
        reasons.append("INVALID_URL")

    return (len(reasons) == 0), reasons


def compile_cards(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    passed = []
    blocked = []

    for row in rows:
        ok, reasons = evaluate_gate(row)
        fp = str(row.get("fingerprint", "UNKNOWN")).strip()

        if not ok:
            blocked.append({
                "fingerprint": fp,
                "model_code": row.get("model_code", ""),
                "channel": row.get("channel", ""),
                "url": row.get("url", ""),
                "block_reasons": reasons,
            })
            continue

        passed.append({
            "fingerprint": fp,
            "compare_group": row.get("compare_group", row.get("model_code", "UNGROUPED")),
            "model_code": row.get("model_code", ""),
            "mpn": row.get("mpn", ""),
            "cpu": row.get("cpu", ""),
            "ram_gb": parse_int(row.get("ram_gb")) or 0,
            "ssd_tb": str(row.get("ssd_tb", "")),
            "panel_gamut": row.get("panel_gamut", ""),
            "warranty_months": parse_int(row.get("warranty_months")) or 0,
            "channel": row.get("channel", ""),
            "net_price": parse_int(row.get("net_price")),
            "url": str(row.get("url", "")).strip(),
            "is_best_in_group": False,
        })

    groups: dict[str, list[dict[str, Any]]] = {}
    for card in passed:
        groups.setdefault(card["compare_group"], []).append(card)

    for group_cards in groups.values():
        group_cards.sort(key=lambda c: c["net_price"])
        group_cards[0]["is_best_in_group"] = True

    passed.sort(key=lambda c: (c["model_code"], c["net_price"]))
    return passed, blocked


def render_html(cards: list[dict[str, Any]], blocked_count: int, built_at: str) -> str:
    card_blocks = []
    for c in cards:
        badge = '<span class="badge">同規最低</span>' if c["is_best_in_group"] else ""
        card_blocks.append(f"""
        <article class="card">
          <div class="card-head">
            <strong>{html.escape(c['model_code'])}</strong> {badge}
            <span class="channel">{html.escape(c['channel'])}</span>
          </div>
          <div class="price">NT$ {c['net_price']:,}</div>
          <ul class="specs">
            <li>料號：{html.escape(c['mpn'])}</li>
            <li>規格：{html.escape(c['cpu'])} / {c['ram_gb']}G / {html.escape(c['ssd_tb'])}TB</li>
            <li>螢幕／保固：{html.escape(c['panel_gamut'])} ／ {c['warranty_months']} 個月</li>
          </ul>
          <a class="btn" href="{html.escape(c['url'])}" target="_blank" rel="noopener noreferrer">前往賣場</a>
        </article>""")

    cards_html = "\n".join(card_blocks) if card_blocks else "<p>目前無通過閘道驗證的先導卡項目。</p>"

    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>階段二 3C 先導卡預覽</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; max-width: 960px; margin: 24px auto; padding: 0 16px; color: #1f2328; }}
    .meta {{ color: #57606a; font-size: 0.9rem; margin-bottom: 16px; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 14px; }}
    .card {{ border: 1px solid #d0d7de; border-radius: 8px; padding: 14px; display: flex; flex-direction: column; gap: 8px; }}
    .card-head {{ display: flex; align-items: center; gap: 6px; }}
    .channel {{ margin-left: auto; font-size: 0.8rem; background: #eaeef2; padding: 2px 6px; border-radius: 4px; }}
    .badge {{ font-size: 0.75rem; background: #1f883d; color: #fff; padding: 2px 6px; border-radius: 4px; }}
    .price {{ font-size: 1.35rem; font-weight: 700; color: #cf222e; }}
    .specs {{ margin: 0; padding-left: 18px; font-size: 0.88rem; color: #24292f; }}
    .btn {{ margin-top: auto; text-align: center; text-decoration: none; background: #0969da; color: #fff; padding: 7px 10px; border-radius: 6px; font-size: 0.9rem; }}
  </style>
</head>
<body>
  <h1>階段二 3C 先導卡（已通過停售與規格閘道）</h1>
  <div class="meta">編譯時間：{built_at} ｜ 放行：{len(cards)} 張 ｜ 阻擋：{blocked_count} 筆</div>
  <section class="grid">{cards_html}</section>
</body>
</html>
"""


def main() -> None:
    parser = argparse.ArgumentParser(description="階段二 3C 先導卡自動編譯器 (v2.5)")
    parser.add_argument("-i", "--input", required=True, type=Path, help="輸入 CSV 或 JSON 路徑")
    parser.add_argument("-o", "--out-dir", default=Path("dist_cards"), type=Path, help="輸出目錄")
    args = parser.parse_args()

    rows = load_rows(args.input)
    cards, blocked = compile_cards(rows)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    built_at = datetime.now(TZ_TAIPEI).strftime("%Y-%m-%d %H:%M:%S %z")

    payload = {
        "built_at": built_at,
        "total_input": len(rows),
        "compiled_count": len(cards),
        "blocked_count": len(blocked),
        "cards": cards,
    }
    cards_json_str = json.dumps(payload, ensure_ascii=False, indent=2)
    payload["sha256"] = hashlib.sha256(cards_json_str.encode("utf-8")).hexdigest()

    (args.out_dir / "pilot_cards.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (args.out_dir / "blocked_listings.json").write_text(
        json.dumps(blocked, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (args.out_dir / "pilot_cards.html").write_text(
        render_html(cards, len(blocked), built_at), encoding="utf-8"
    )

    print(f"編譯完成：放行 {len(cards)} 張、阻擋 {len(blocked)} 筆 → {args.out_dir}")


if __name__ == "__main__":
    main()
