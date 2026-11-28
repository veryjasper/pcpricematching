import argparse
import csv
import json
import re
from pathlib import Path
from typing import Any

VALID_MODELS = {"16IMH10", "16AKP10", "ThinkBook16G8", "OmniBook3_16"}
VALID_GAMUTS = {"45NTSC", "100sRGB", "100DCIP3"}

CSV_FIELDS = [
    "fingerprint",
    "compare_group",
    "model_code",
    "mpn",
    "cpu",
    "ram_gb",
    "ssd_tb",
    "panel_gamut",
    "channel",
    "net_price",
    "is_custom_upgrade",
    "warranty_months",
    "tax_included",
    "status",
    "can_compile_card",
    "url",
    "is_comparable",
    "validation_errors",
]


def sanitize_token(text: str) -> str:
    # 保留底線 _ 以相容 OmniBook3_16 等合法機型代碼
    return re.sub(r"[^A-Za-z0-9\-_]+", "", str(text or "").strip())


def parse_bool(val: Any, default: bool = False) -> bool:
    if isinstance(val, bool):
        return val
    if val is None or str(val).strip() == "":
        return default
    return str(val).strip().lower() in {"1", "true", "yes", "y"}


def parse_price(val: Any) -> int | None:
    if val is None or str(val).strip() == "":
        return None
    cleaned = re.sub(r"[^\d.]", "", str(val))
    return int(float(cleaned)) if cleaned else None


def normalize_laptop_record(rec: dict[str, Any]) -> dict[str, Any]:
    errors = []

    model = sanitize_token(rec.get("model_code", ""))
    if model not in VALID_MODELS:
        errors.append(f"未知機型代碼:{model}")

    mpn = sanitize_token(rec.get("mpn", "UNKNOWN")) or "UNKNOWN"
    cpu = sanitize_token(rec.get("cpu", ""))
    ram = int(rec.get("ram_gb", 0) or 0)
    ssd = str(rec.get("ssd_tb", "")).strip()
    gamut = sanitize_token(rec.get("panel_gamut", ""))
    channel = sanitize_token(rec.get("channel", ""))
    net_price = parse_price(rec.get("net_price"))

    if gamut not in VALID_GAMUTS:
        errors.append(f"色域不合法({gamut})")

    is_custom = parse_bool(rec.get("is_custom_upgrade"), False)
    warranty = int(rec.get("warranty_months", 0) or 0)
    tax_included = parse_bool(rec.get("tax_included"), True)
    status = str(rec.get("status", "ACTIVE") or "ACTIVE").strip().upper()
    can_compile_raw = rec.get("can_compile_card", rec.get("canCompileCard", status == "ACTIVE"))
    can_compile_card = parse_bool(can_compile_raw, status == "ACTIVE")
    url = str(rec.get("url", "") or "").strip()

    if warranty not in (12, 24, 36):
        errors.append(f"異常保固月數:{warranty}")

    fingerprint = f"{model}_{mpn}_{cpu}_{ram}G_{ssd}T_{gamut}_{channel}"
    if is_custom:
        fingerprint += "_CUSTOM"

    return {
        "fingerprint": fingerprint,
        "compare_group": f"{model}_{cpu}_{ram}G_{ssd}T_{gamut}",
        "model_code": model,
        "mpn": mpn,
        "cpu": cpu,
        "ram_gb": ram,
        "ssd_tb": ssd,
        "panel_gamut": gamut,
        "channel": channel,
        "net_price": net_price,
        "is_custom_upgrade": is_custom,
        "warranty_months": warranty,
        "tax_included": tax_included,
        "status": status,
        "can_compile_card": can_compile_card,
        "url": url,
        "validation_errors": errors,
        "is_comparable": len(errors) == 0 and not is_custom and tax_included,
    }


def load_records(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix == ".json":
        return json.loads(path.read_text(encoding="utf-8"))
    if suffix == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    raise ValueError(f"不支援的輸入格式: {suffix}（僅支援 .json / .csv）")


def save_records(records: list[dict[str, Any]], path: Path) -> None:
    suffix = path.suffix.lower()
    if suffix == ".json":
        path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
        return
    if suffix == ".csv":
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_FIELDS, extrasaction="ignore")
            writer.writeheader()
            for r in records:
                row = dict(r)
                if isinstance(row.get("validation_errors"), list):
                    row["validation_errors"] = "; ".join(row["validation_errors"])
                writer.writerow(row)
        return
    raise ValueError(f"不支援的輸出格式: {suffix}（僅支援 .json / .csv）")


def cmd_normalize(input_path: Path, output_path: Path) -> None:
    raw_items = load_records(input_path)
    results = [normalize_laptop_record(item) for item in raw_items]

    seen = set()
    for row in results:
        fp = row["fingerprint"]
        if fp in seen:
            row["validation_errors"].append("重複指紋")
            row["is_comparable"] = False
        seen.add(fp)

    save_records(results, output_path)
    comparable_cnt = sum(1 for r in results if r["is_comparable"])
    print(f"完成正規化：共 {len(results)} 筆（可比價 {comparable_cnt} 筆）→ {output_path}")


def cmd_diff(prev_path: Path, curr_path: Path, report_path: Path | None) -> None:
    prev_map = {r["fingerprint"]: r for r in load_records(prev_path)}
    curr_map = {r["fingerprint"]: r for r in load_records(curr_path)}

    diff_rows = []
    all_fps = sorted(set(prev_map.keys()) | set(curr_map.keys()))

    for fp in all_fps:
        old = prev_map.get(fp)
        new = curr_map.get(fp)

        if old is None:
            diff_rows.append({"fingerprint": fp, "change_type": "ADDED", "detail": f"新賣場 淨價={new.get('net_price')}"})
            continue
        if new is None:
            diff_rows.append({"fingerprint": fp, "change_type": "REMOVED", "detail": f"已消失 原淨價={old.get('net_price')}"})
            continue

        old_p = parse_price(old.get("net_price"))
        new_p = parse_price(new.get("net_price"))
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

    if report_path:
        report_path.write_text(json.dumps(diff_rows, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"異動報表已輸出至 {report_path}（共 {len(diff_rows)} 筆異動）")
    else:
        print(json.dumps(diff_rows, ensure_ascii=False, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="筆電 #2 候選機正規化與跨輪次比對工具 v2.1")
    sub = parser.add_subparsers(dest="command", required=True)

    p_norm = sub.add_parser("normalize", help="正規化 JSON/CSV 並產出複合指紋")
    p_norm.add_argument("-i", "--input", required=True, type=Path)
    p_norm.add_argument("-o", "--output", required=True, type=Path)

    p_diff = sub.add_parser("diff", help="比對前後兩輪正規化結果")
    p_diff.add_argument("--prev", required=True, type=Path)
    p_diff.add_argument("--curr", required=True, type=Path)
    p_diff.add_argument("-o", "--output", type=Path, default=None)

    args = parser.parse_args()
    if args.command == "normalize":
        cmd_normalize(args.input, args.output)
    elif args.command == "diff":
        cmd_diff(args.prev, args.curr, args.output)


if __name__ == "__main__":
    main()
