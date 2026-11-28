import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

import laptop_normalizer as ln  # noqa: E402
import pilot_card_compiler as pcc  # noqa: E402

TZ_TAIPEI = timezone(timedelta(hours=8))


def compute_diff_rows(prev_rows: list[dict], curr_rows: list[dict]) -> list[dict]:
    prev_map = {r["fingerprint"]: r for r in prev_rows}
    curr_map = {r["fingerprint"]: r for r in curr_rows}
    diff_rows = []
    for fp in sorted(set(prev_map.keys()) | set(curr_map.keys())):
        old = prev_map.get(fp)
        new = curr_map.get(fp)
        if old is None:
            diff_rows.append({"fingerprint": fp, "change_type": "ADDED", "detail": f"新賣場 淨價={new.get('net_price')}"})
            continue
        if new is None:
            diff_rows.append({"fingerprint": fp, "change_type": "REMOVED", "detail": f"已消失 原淨價={old.get('net_price')}"})
            continue

        old_p = ln.parse_price(old.get("net_price"))
        new_p = ln.parse_price(new.get("net_price"))
        if old_p is not None and new_p is not None and old_p != new_p:
            delta = new_p - old_p
            ctype = "PRICE_DROP" if delta < 0 else "PRICE_UP"
            diff_rows.append({
                "fingerprint": fp,
                "change_type": ctype,
                "detail": f"{old_p} -> {new_p} ({delta:+d})",
            })

        for field in ("warranty_months", "tax_included", "is_comparable", "status"):
            if str(old.get(field)) != str(new.get(field)):
                diff_rows.append({
                    "fingerprint": fp,
                    "change_type": "SPEC_CHANGED",
                    "detail": f"{field}: {old.get(field)} -> {new.get(field)}",
                })
    return diff_rows


def build_daily_report(built_at: str, cards: list[dict], blocked: list[dict], diff_rows: list[dict]) -> str:
    lines = [
        f"# 筆電 #2 每日追蹤與階段二先導卡編排簡報",
        f"- 產生時間：{built_at}",
        f"- 放行先導卡：{len(cards)} 張 ｜ 閘道阻擋：{len(blocked)} 筆 ｜ 跨輪次異動：{len(diff_rows)} 筆",
        "",
        "## 1. 通過閘道之先導卡清單",
    ]
    if cards:
        lines.append("| 機型 | 通路 | 規格 | 色域／保固 | 實付淨價 | 同規最低 |")
        lines.append("| :--- | :--- | :--- | :--- | ---: | :---: |")
        for c in cards:
            best = "YES" if c["is_best_in_group"] else "-"
            lines.append(
                f"| {c['model_code']} | {c['channel']} | {c['cpu']} / {c['ram_gb']}G / {c['ssd_tb']}TB | "
                f"{c['panel_gamut']} / {c['warranty_months']}m | NT$ {c['net_price']:,} | {best} |"
            )
    else:
        lines.append("（目前無放行項目）")

    lines.append("")
    lines.append("## 2. 閘道阻擋清單（客製拆封機 / STALE_LINK / 非白名單）")
    if blocked:
        for b in blocked:
            lines.append(f"- `{b['model_code']}` ({b['channel']}) — 原因：`{', '.join(b['block_reasons'])}`")
    else:
        lines.append("（無阻擋項目）")

    lines.append("")
    lines.append("## 3. 跨輪次異動摘要")
    if diff_rows:
        for d in diff_rows:
            lines.append(f"- **[{d['change_type']}]** `{d['fingerprint']}`：{d['detail']}")
    else:
        lines.append("（與前一輪次相比無異動，或為首次基準快照）")

    return "\n".join(lines) + "\n"


def run_orchestrator(input_path: Path, out_dir: Path, prev_normalized_path: Path | None = None) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    built_at = datetime.now(TZ_TAIPEI).strftime("%Y-%m-%d %H:%M:%S %z")

    # 1. Normalize
    raw_items = ln.load_records(input_path)
    normalized = [ln.normalize_laptop_record(item) for item in raw_items]
    seen = set()
    for row in normalized:
        fp = row["fingerprint"]
        if fp in seen:
            row["validation_errors"].append("重複指紋")
            row["is_comparable"] = False
        seen.add(fp)

    norm_json_path = out_dir / "normalized.json"
    ln.save_records(normalized, norm_json_path)

    # 2. Diff (if previous snapshot provided)
    diff_rows = []
    if prev_normalized_path and prev_normalized_path.exists():
        prev_rows = ln.load_records(prev_normalized_path)
        diff_rows = compute_diff_rows(prev_rows, normalized)
    (out_dir / "diff_report.json").write_text(json.dumps(diff_rows, ensure_ascii=False, indent=2), encoding="utf-8")

    # 3. Compile pilot cards
    cards, blocked = pcc.compile_cards(normalized)
    cards_payload = {
        "built_at": built_at,
        "total_input": len(normalized),
        "compiled_count": len(cards),
        "blocked_count": len(blocked),
        "cards": cards,
    }
    cards_payload["sha256"] = hashlib.sha256(
        json.dumps(cards_payload, ensure_ascii=False, indent=2).encode("utf-8")
    ).hexdigest()

    (out_dir / "pilot_cards.json").write_text(json.dumps(cards_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "blocked_listings.json").write_text(json.dumps(blocked, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "pilot_cards.html").write_text(pcc.render_html(cards, len(blocked), built_at), encoding="utf-8")

    # 4. Dashboard unified bundle & daily markdown report
    dashboard_bundle = {
        "built_at": built_at,
        "summary": {
            "total_input": len(normalized),
            "compiled_count": len(cards),
            "blocked_count": len(blocked),
            "diff_count": len(diff_rows),
        },
        "cards": cards,
        "blocked": blocked,
        "diff": diff_rows,
    }
    (out_dir / "dashboard_bundle.json").write_text(json.dumps(dashboard_bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "daily_report.md").write_text(build_daily_report(built_at, cards, blocked, diff_rows), encoding="utf-8")

    return dashboard_bundle


def main() -> None:
    parser = argparse.ArgumentParser(description="筆電 #2 單鍵本地編排器 (normalize → diff → pilot_cards → daily_report)")
    parser.add_argument("-i", "--input", required=True, type=Path, help="原始筆電 JSON/CSV 路徑")
    parser.add_argument("-o", "--out-dir", default=Path("dist_ops"), type=Path, help="輸出目錄")
    parser.add_argument("--prev", type=Path, default=None, help="前一輪 normalized.json 路徑（選填，用於價差比對）")
    args = parser.parse_args()

    bundle = run_orchestrator(args.input, args.out_dir, args.prev)
    s = bundle["summary"]
    print(
        f"編排完成：輸入 {s['total_input']} 筆｜放行 {s['compiled_count']} 張｜阻擋 {s['blocked_count']} 筆｜"
        f"異動 {s['diff_count']} 筆 → {args.out_dir}"
    )


if __name__ == "__main__":
    main()
