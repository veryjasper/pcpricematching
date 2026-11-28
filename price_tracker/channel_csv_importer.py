import argparse
import csv
import json
import re
from pathlib import Path
from typing import Any

HEADER_ALIASES = {
    "model_code": ["model_code", "機型", "機型代碼", "model"],
    "mpn": ["mpn", "料號", "原廠料號"],
    "cpu": ["cpu", "處理器"],
    "ram_gb": ["ram_gb", "ram", "記憶體", "記憶體gb"],
    "ssd_tb": ["ssd_tb", "ssd", "硬碟tb", "容量tb"],
    "panel_gamut": ["panel_gamut", "色域", "螢幕色域", "gamut"],
    "channel": ["channel", "通路", "平台", "電商"],
    "list_price": ["list_price", "標價", "原價", "售價"],
    "instant_discount": ["instant_discount", "現折", "結帳現折", "折扣"],
    "verified_coupon": ["verified_coupon", "折價券", "實領折價券", "coupon"],
    "net_price": ["net_price", "淨價", "實付淨價"],
    "ignored_pcoin": ["p幣", "p幣回饋", "p幣回饋_不計入淨價", "紅利", "紅利點數", "mo幣", "蝦幣", "pcoin"],
    "is_custom_upgrade": ["is_custom_upgrade", "客製拆封機", "客製機", "拆封加裝"],
    "warranty_months": ["warranty_months", "保固月數", "保固"],
    "tax_included": ["tax_included", "含稅", "開發票"],
    "status": ["status", "狀態", "賣場狀態"],
    "url": ["url", "賣場連結", "連結", "網址"],
}


def _pick(row: dict[str, Any], field: str, default: Any = "") -> Any:
    lower_map = {str(k).strip().lower(): v for k, v in row.items() if k is not None}
    for alias in HEADER_ALIASES[field]:
        if alias.lower() in lower_map and str(lower_map[alias.lower()]).strip() != "":
            return lower_map[alias.lower()]
    return default


def _to_int(val: Any, default: int = 0) -> int:
    if val is None or str(val).strip() == "":
        return default
    cleaned = re.sub(r"[^\d.]", "", str(val))
    return int(round(float(cleaned))) if cleaned else default


def _to_bool(val: Any, default: bool = False) -> bool:
    if isinstance(val, bool):
        return val
    s = str(val or "").strip().lower()
    if s == "":
        return default
    return s in {"1", "true", "yes", "y", "是", "有"}


def convert_csv_to_laptop_records(csv_path: Path) -> tuple[list[dict[str, Any]], dict[str, int]]:
    records: list[dict[str, Any]] = []
    ignored_pcoin_rows = 0
    ignored_pcoin_total = 0

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            model = str(_pick(row, "model_code", "")).strip()
            if not model:
                continue

            list_price = _to_int(_pick(row, "list_price", 0), 0)
            instant_disc = _to_int(_pick(row, "instant_discount", 0), 0)
            verified_coupon = _to_int(_pick(row, "verified_coupon", 0), 0)
            raw_net = _to_int(_pick(row, "net_price", 0), 0)

            # 嚴格排除 P 幣／紅利點數回饋：只扣除現折與實領折價券
            pcoin_val = _to_int(_pick(row, "ignored_pcoin", 0), 0)
            if pcoin_val > 0:
                ignored_pcoin_rows += 1
                ignored_pcoin_total += pcoin_val

            net_price = max(0, list_price - instant_disc - verified_coupon) if list_price > 0 else raw_net
            status = str(_pick(row, "status", "ACTIVE")).strip().upper() or "ACTIVE"
            is_custom = _to_bool(_pick(row, "is_custom_upgrade", False), False)

            records.append({
                "model_code": model,
                "mpn": str(_pick(row, "mpn", "UNKNOWN")).strip() or "UNKNOWN",
                "cpu": str(_pick(row, "cpu", "")).strip(),
                "ram_gb": _to_int(_pick(row, "ram_gb", 16), 16),
                "ssd_tb": str(_pick(row, "ssd_tb", "1")).strip() or "1",
                "panel_gamut": str(_pick(row, "panel_gamut", "100sRGB")).strip(),
                "channel": str(_pick(row, "channel", "")).strip(),
                "list_price": list_price if list_price > 0 else net_price,
                "instant_discount": instant_disc,
                "verified_coupon": verified_coupon,
                "net_price": net_price,
                "is_custom_upgrade": is_custom,
                "warranty_months": _to_int(_pick(row, "warranty_months", 24), 24),
                "tax_included": _to_bool(_pick(row, "tax_included", True), True),
                "status": status,
                "can_compile_card": status == "ACTIVE" and not is_custom,
                "url": str(_pick(row, "url", "")).strip(),
            })

    stats = {
        "converted_count": len(records),
        "ignored_pcoin_rows": ignored_pcoin_rows,
        "ignored_pcoin_total": ignored_pcoin_total,
    }
    return records, stats


def main() -> None:
    parser = argparse.ArgumentParser(description="中文／英文賣場 CSV 轉換為標準筆電追蹤 JSON (v2.3)")
    parser.add_argument("-i", "--input", required=True, type=Path, help="輸入 CSV 路徑（如 laptops_template.csv）")
    parser.add_argument("-o", "--output", required=True, type=Path, help="輸出 JSON 路徑")
    args = parser.parse_args()

    records, stats = convert_csv_to_laptop_records(args.input)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"CSV 轉換完成：共 {stats['converted_count']} 筆 → {args.output}"
        f"（已嚴格排除 {stats['ignored_pcoin_rows']} 筆 P 幣／紅利回饋，累計忽略 {stats['ignored_pcoin_total']:,} 點）"
    )


if __name__ == "__main__":
    main()
