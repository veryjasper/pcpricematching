import argparse
import json
import sys
from datetime import date, datetime, timezone, timedelta
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

import laptop_normalizer as ln  # noqa: E402
import pilot_card_compiler as pcc  # noqa: E402

TZ_TAIPEI = timezone(timedelta(hours=8))


def load_history(ledger_path: Path) -> list[dict[str, Any]]:
    if not ledger_path.exists():
        return []
    entries = []
    for line in ledger_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            entries.append(json.loads(line))
    return entries


def append_snapshot(ledger_path: Path, normalized_rows: list[dict[str, Any]], run_date: str | None = None) -> int:
    stamp = run_date or datetime.now(TZ_TAIPEI).strftime("%Y-%m-%d")
    existing = load_history(ledger_path)
    existing_keys = {(e["run_date"], e["fingerprint"]) for e in existing}

    added = 0
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    with ledger_path.open("a", encoding="utf-8") as f:
        for row in normalized_rows:
            fp = row["fingerprint"]
            if (stamp, fp) in existing_keys:
                continue
            ok, reasons = pcc.evaluate_gate(row)
            entry = {
                "run_date": stamp,
                "fingerprint": fp,
                "model_code": row.get("model_code", ""),
                "channel": row.get("channel", ""),
                "net_price": row.get("net_price"),
                "status": row.get("status", "ACTIVE"),
                "is_custom_upgrade": bool(row.get("is_custom_upgrade", False)),
                "passed_gate": ok,
                "block_reasons": reasons,
            }
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            existing_keys.add((stamp, fp))
            added += 1
    return added


def _rolling_min(valid_points: list[dict[str, Any]], latest_date_str: str, window_days: int) -> int | None:
    try:
        latest_d = date.fromisoformat(latest_date_str)
    except ValueError:
        return None
    cutoff = latest_d - timedelta(days=window_days - 1)
    vals = []
    for p in valid_points:
        try:
            d = date.fromisoformat(str(p["run_date"]))
            if cutoff <= d <= latest_d:
                vals.append(int(p["net_price"]))
        except ValueError:
            continue
    return min(vals) if vals else None


def compute_trends(entries: list[dict[str, Any]]) -> dict[str, Any]:
    by_fp: dict[str, list[dict[str, Any]]] = {}
    for e in entries:
        by_fp.setdefault(e["fingerprint"], []).append(e)

    series = []
    alerts = []

    for fp, rows in sorted(by_fp.items()):
        rows_sorted = sorted(rows, key=lambda x: x["run_date"])
        latest = rows_sorted[-1]

        # 嚴格排除客製拆封機、STALE_LINK、異常價格與未通過閘道者污染 ATL
        valid_points = [
            r for r in rows_sorted
            if r.get("passed_gate") and isinstance(r.get("net_price"), (int, float)) and r["net_price"] > 0
        ]

        if not valid_points:
            series.append({
                "fingerprint": fp,
                "model_code": latest.get("model_code", ""),
                "channel": latest.get("channel", ""),
                "latest_status": latest.get("status", ""),
                "passed_gate": False,
                "block_reasons": latest.get("block_reasons", []),
                "atl_net_price": None,
                "latest_net_price": latest.get("net_price"),
                "avg_net_price": None,
                "min_7d": None,
                "min_30d": None,
                "gap_from_atl": None,
                "gap_from_atl_pct": None,
                "delta_from_prev": None,
                "is_new_atl": False,
                "points": [],
            })
            if latest.get("status") == "STALE_LINK":
                alerts.append({"type": "STALE_LINK", "fingerprint": fp, "detail": "最新狀態為 STALE_LINK，已阻擋進入先導卡"})
            continue

        prices = [int(p["net_price"]) for p in valid_points]
        atl = min(prices)
        avg_price = round(sum(prices) / len(prices))
        latest_valid = valid_points[-1]
        latest_price = int(latest_valid["net_price"])
        prev_valid = valid_points[-2] if len(valid_points) >= 2 else None
        delta = (latest_price - int(prev_valid["net_price"])) if prev_valid else 0
        is_new_atl = latest_price == atl and (prev_valid is None or latest_price < min(prices[:-1]))
        min_7d = _rolling_min(valid_points, str(latest_valid["run_date"]), 7)
        min_30d = _rolling_min(valid_points, str(latest_valid["run_date"]), 30)
        gap_from_atl = latest_price - atl
        gap_from_atl_pct = round((gap_from_atl / atl) * 100, 2) if atl > 0 else 0.0

        if is_new_atl and prev_valid is not None:
            alerts.append({
                "type": "NEW_ATL",
                "fingerprint": fp,
                "detail": f"創歷史新低 NT$ {atl:,}（較前次 {delta:+d}）",
            })

        series.append({
            "fingerprint": fp,
            "model_code": latest.get("model_code", ""),
            "channel": latest.get("channel", ""),
            "latest_status": latest.get("status", ""),
            "passed_gate": bool(latest.get("passed_gate")),
            "block_reasons": latest.get("block_reasons", []),
            "atl_net_price": atl,
            "latest_net_price": latest_price,
            "avg_net_price": avg_price,
            "min_7d": min_7d,
            "min_30d": min_30d,
            "gap_from_atl": gap_from_atl,
            "gap_from_atl_pct": gap_from_atl_pct,
            "delta_from_prev": delta,
            "is_new_atl": is_new_atl,
            "points": [{"date": p["run_date"], "net_price": int(p["net_price"])} for p in valid_points],
        })

    return {
        "generated_at": datetime.now(TZ_TAIPEI).strftime("%Y-%m-%d %H:%M:%S %z"),
        "total_fingerprints": len(series),
        "eligible_series_count": sum(1 for s in series if s["atl_net_price"] is not None),
        "alerts": alerts,
        "series": series,
    }


def render_trend_markdown(trends: dict[str, Any]) -> str:
    lines = [
        "# 筆電 #2 歷史淨價趨勢與 ATL 簡報",
        f"- 產生時間：{trends['generated_at']}",
        f"- 追蹤指紋數：{trends['total_fingerprints']}（有效合規序列：{trends['eligible_series_count']}）",
        "",
        "## 合規機型歷史低價（ATL）與買點評估總覽",
        "| 機型 | 通路 | 最新淨價 | 7 日最低 | 歷史最低 (ATL) | 距 ATL 價差 | 較前次變動 | 新低標記 |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :---: |",
    ]
    for s in trends["series"]:
        if s["atl_net_price"] is None:
            continue
        badge = "NEW ATL" if s["is_new_atl"] else "-"
        delta_str = f"{s['delta_from_prev']:+d}" if s["delta_from_prev"] is not None else "-"
        min7_str = f"NT$ {s['min_7d']:,}" if s.get("min_7d") is not None else "-"
        gap = s.get("gap_from_atl") or 0
        gap_pct = s.get("gap_from_atl_pct") or 0.0
        gap_str = "平新低" if gap == 0 else f"+{gap:,} (+{gap_pct:.1f}%)"
        lines.append(
            f"| {s['model_code']} | {s['channel']} | NT$ {s['latest_net_price']:,} | "
            f"{min7_str} | NT$ {s['atl_net_price']:,} | {gap_str} | {delta_str} | {badge} |"
        )
    if trends["alerts"]:
        lines.extend(["", "## 警示摘要"])
        for a in trends["alerts"]:
            lines.append(f"- **[{a['type']}]** `{a['fingerprint']}`：{a['detail']}")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="筆電 #2 歷史淨價帳本與 ATL 趨勢分析器 (v2.5)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_rec = sub.add_parser("record", help="將正規化快照寫入歷史帳本並更新趨勢檔")
    p_rec.add_argument("-i", "--input", required=True, type=Path, help="原始或正規化筆電 JSON/CSV")
    p_rec.add_argument("--ledger", default=Path("price_history.jsonl"), type=Path)
    p_rec.add_argument("--date", default=None, help="覆寫快照日期 YYYY-MM-DD（選填）")
    p_rec.add_argument("--out-trends", default=Path("price_trends.json"), type=Path)
    p_rec.add_argument("--out-md", default=Path("trend_report.md"), type=Path)

    p_rep = sub.add_parser("report", help="從既有歷史帳本重新輸出趨勢 JSON 與 Markdown")
    p_rep.add_argument("--ledger", required=True, type=Path)
    p_rep.add_argument("--out-trends", default=Path("price_trends.json"), type=Path)
    p_rep.add_argument("--out-md", default=Path("trend_report.md"), type=Path)

    args = parser.parse_args()
    if args.command == "record":
        raw = ln.load_records(args.input)
        normalized = [r if "fingerprint" in r else ln.normalize_laptop_record(r) for r in raw]
        added = append_snapshot(args.ledger, normalized, run_date=args.date)
        entries = load_history(args.ledger)
        trends = compute_trends(entries)
        args.out_trends.write_text(json.dumps(trends, ensure_ascii=False, indent=2), encoding="utf-8")
        args.out_md.write_text(render_trend_markdown(trends), encoding="utf-8")
        print(f"已寫入 {added} 筆新快照（帳本累計 {len(entries)} 筆）→ {args.out_trends}")
    elif args.command == "report":
        entries = load_history(args.ledger)
        trends = compute_trends(entries)
        args.out_trends.write_text(json.dumps(trends, ensure_ascii=False, indent=2), encoding="utf-8")
        args.out_md.write_text(render_trend_markdown(trends), encoding="utf-8")
        print(f"已產生趨勢報表（共 {trends['total_fingerprints']} 組指紋）→ {args.out_md}")


if __name__ == "__main__":
    main()
