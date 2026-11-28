import argparse
import json
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

STALE_PATTERNS = [
    re.compile(r"商品已下架"),
    re.compile(r"查無此商品"),
    re.compile(r"此商品不存在"),
    re.compile(r"PROD_NOT_FOUND", re.IGNORECASE),
    re.compile(r"<title>\s*momo購物網\s*</title>", re.IGNORECASE),
]
OOS_PATTERNS = [
    re.compile(r"售完補貨中"),
    re.compile(r"補貨中"),
    re.compile(r"暫無庫存"),
    re.compile(r"已售完"),
]
BUY_BTN_RE = re.compile(r"(加入購物車|直接購買|btn_addcart|buyNow)", re.IGNORECASE)
PCHOME_PROD_RE = re.compile(r"/prod/([A-Za-z0-9\-]+)")
PLACEHOLDER_URL_RE = re.compile(r"(EXAMPLE[-_]?|example[-_])", re.IGNORECASE)


def is_placeholder_url(url: str) -> bool:
    """偵測是否仍為範例佔位網址（避免 --live 模式誤抓假網址產生假 404 停售）"""
    return bool(PLACEHOLDER_URL_RE.search(str(url or "").strip()))


def compute_net_price(list_price: Any, instant_discount: Any = 0, verified_coupon: Any = 0) -> int:
    """嚴格排除 P 幣／紅利回饋：net_price = max(0, listPrice - instantDiscount - verifiedCoupon)"""
    lp = max(0, int(float(list_price or 0)))
    disc = max(0, int(float(instant_discount or 0)))
    cpn = max(0, int(float(verified_coupon or 0)))
    return max(0, lp - disc - cpn)


def extract_pchome_prod_id(url: str) -> str | None:
    """從 PChome 24h 商品網址擷取商品編號（如 DYAD5G-A900H1234）"""
    if "pchome.com.tw" not in str(url or "").lower():
        return None
    m = PCHOME_PROD_RE.search(str(url))
    return m.group(1) if m else None


def parse_pchome_api_json(raw_json: str) -> tuple[int | None, str, str]:
    """解析 PChome 24h ecapi v2 JSON，回傳 (list_price, title, source)"""
    try:
        data = json.loads(raw_json)
    except Exception:
        return None, "", "PCHOME_JSON_ERROR"

    if not isinstance(data, dict) or not data:
        return None, "", "PCHOME_EMPTY_OR_DELISTED"

    first_key = next(iter(data.keys()))
    item = data.get(first_key)
    if not isinstance(item, dict) or not isinstance(item.get("Price"), dict):
        return None, "", "PCHOME_EMPTY_OR_DELISTED"

    price_obj = item["Price"]
    raw_p = price_obj.get("P") or price_obj.get("M") or 0
    try:
        price = int(round(float(raw_p)))
    except Exception:
        price = 0

    title = str(item.get("Name") or "").strip()
    if price <= 0:
        return None, title, "PCHOME_INVALID_PRICE"
    return price, title, "PCHOME_API_V2"


def parse_momo_price_from_html(html: str) -> tuple[int | None, str]:
    for m in re.finditer(r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>([\s\S]*?)</script>', html, re.IGNORECASE):
        try:
            data = json.loads(m.group(1).strip())
            node = next((x for x in data if isinstance(x, dict) and x.get("@type") == "Product"), None) if isinstance(data, list) else data
            if isinstance(node, dict) and node.get("@type") == "Product" and node.get("offers"):
                offer = node["offers"][0] if isinstance(node["offers"], list) else node["offers"]
                cleaned = re.sub(r"[^\d.]", "", str(offer.get("price", "")))
                if cleaned and float(cleaned) > 0:
                    return int(round(float(cleaned))), "MOMO_JSON_LD"
        except Exception:
            pass

    for rx, src in [
        (re.compile(r'property=["\']product:price:amount["\'][^>]*content=["\']([\d,\.]+)["\']', re.IGNORECASE), "MOMO_META"),
        (re.compile(r'content=["\']([\d,\.]+)["\'][^>]*property=["\']product:price:amount["\']', re.IGNORECASE), "MOMO_META"),
        (re.compile(r'id=["\']goodsPrice["\'][^>]*value=["\']([\d,\.]+)["\']', re.IGNORECASE), "MOMO_DOM_REGEX"),
        (re.compile(r'class=["\'][^"\']*seoPrice[^"\']*["\'][^>]*>\s*([\d,]+)', re.IGNORECASE), "MOMO_DOM_REGEX"),
    ]:
        m = rx.search(html)
        if m:
            cleaned = re.sub(r"[^\d.]", "", m.group(1))
            if cleaned and float(cleaned) > 0:
                return int(round(float(cleaned))), src

    return None, "MOMO_NONE"


def parse_shopee_price_from_html(html: str) -> tuple[int | None, str]:
    """解析 Shopee 商品頁（JSON-LD Product / meta / 內嵌 price 微單位）"""
    for m in re.finditer(r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>([\s\S]*?)</script>', html, re.IGNORECASE):
        try:
            data = json.loads(m.group(1).strip())
            node = next((x for x in data if isinstance(x, dict) and x.get("@type") == "Product"), None) if isinstance(data, list) else data
            if isinstance(node, dict) and node.get("@type") == "Product" and node.get("offers"):
                offer = node["offers"][0] if isinstance(node["offers"], list) else node["offers"]
                raw_val = offer.get("price") or offer.get("lowPrice") or ""
                cleaned = re.sub(r"[^\d.]", "", str(raw_val))
                if cleaned and float(cleaned) > 0:
                    return int(round(float(cleaned))), "SHOPEE_JSON_LD"
        except Exception:
            pass

    m_meta = re.search(r'property=["\']product:price:amount["\'][^>]*content=["\']([\d,\.]+)["\']', html, re.IGNORECASE)
    if m_meta:
        cleaned = re.sub(r"[^\d.]", "", m_meta.group(1))
        if cleaned and float(cleaned) > 0:
            return int(round(float(cleaned))), "SHOPEE_META"

    m_json = re.search(r'"price"\s*:\s*(\d{5,12})', html)
    if m_json:
        val = int(m_json.group(1))
        # Shopee API 常見以 100000 為微單位（如 2850000000 -> 28500）
        if val >= 100_000_000:
            val = int(round(val / 100000))
        if val > 0:
            return val, "SHOPEE_EMBED_JSON"

    return None, "SHOPEE_NONE"


def parse_coolpc_price_from_html(html: str) -> tuple[int | None, str]:
    """解析原價屋 CoolPC 報價格式（如 $23,900 / NT$23,900 / 價格：23900）"""
    for rx, src in [
        (re.compile(r'(?:NT\$|\$)\s*([1-9]\d{0,2}(?:,\d{3})+|[1-9]\d{4,5})', re.IGNORECASE), "COOLPC_CURRENCY_REGEX"),
        (re.compile(r'(?:售價|價格|含稅)[：:\s]*([1-9]\d{0,2}(?:,\d{3})+|[1-9]\d{4,5})'), "COOLPC_LABEL_REGEX"),
    ]:
        m = rx.search(html)
        if m:
            cleaned = re.sub(r"[^\d]", "", m.group(1))
            if cleaned and int(cleaned) > 0:
                return int(cleaned), src
    return None, "COOLPC_NONE"


def evaluate_html_status(
    status_code: int,
    html: str,
    prev_oos_streak: int,
    list_price: int | None,
    instant_discount: int = 0,
    verified_coupon: int = 0,
) -> dict[str, Any]:
    oos_streak = int(prev_oos_streak or 0)

    if status_code == 404 or status_code >= 500:
        return {
            "status": "STALE_LINK",
            "oos_streak": oos_streak,
            "net_price": None,
            "can_compile_card": False,
            "reason": f"HTTP_{status_code}",
        }

    if any(rx.search(html) for rx in STALE_PATTERNS):
        return {
            "status": "STALE_LINK",
            "oos_streak": oos_streak,
            "net_price": None,
            "can_compile_card": False,
            "reason": "DOM_STALE_MATCH",
        }

    if any(rx.search(html) for rx in OOS_PATTERNS) or not BUY_BTN_RE.search(html):
        oos_streak += 1
        if oos_streak >= 3:
            return {
                "status": "STALE_LINK",
                "oos_streak": oos_streak,
                "net_price": None,
                "can_compile_card": False,
                "reason": f"OOS_STREAK_{oos_streak}_UPGRADED_TO_STALE",
            }
        return {
            "status": "OUT_OF_STOCK",
            "oos_streak": oos_streak,
            "net_price": None,
            "can_compile_card": False,
            "reason": f"OOS_STREAK_{oos_streak}",
        }

    if not list_price or list_price <= 0:
        return {
            "status": "OUT_OF_STOCK",
            "oos_streak": oos_streak,
            "net_price": None,
            "can_compile_card": False,
            "reason": "INVALID_PRICE_PARSE",
        }

    return {
        "status": "ACTIVE",
        "oos_streak": 0,
        "net_price": compute_net_price(list_price, instant_discount, verified_coupon),
        "can_compile_card": True,
        "reason": "OK",
    }


def fetch_url_with_backoff(url: str, max_retries: int = 3, base_delay: float = 0.6, timeout: int = 12) -> tuple[int, str, int]:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
    )
    last_code = 0
    for attempt in range(1, max_retries + 2):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.getcode(), resp.read().decode("utf-8", errors="replace"), attempt - 1
        except urllib.error.HTTPError as e:
            last_code = e.code
            if 400 <= e.code < 500 and e.code != 429:
                body = e.read().decode("utf-8", errors="replace") if e.fp else ""
                return e.code, body, attempt - 1
        except Exception:
            last_code = 599

        if attempt <= max_retries:
            time.sleep(min(8.0, base_delay * (2 ** (attempt - 1)) + random.uniform(0, 0.25)))

    return last_code, "", max_retries


def fetch_listing_price_live(
    item: dict[str, Any],
    fetcher: Callable[[str], tuple[int, str, int]] = fetch_url_with_backoff,
    skip_placeholder: bool = True,
) -> dict[str, Any]:
    """統一單筆即時查價：支援 PChome 24h API v2、momo、Shopee 與原價屋 CoolPC"""
    rec = dict(item)
    url = str(rec.get("url", "")).strip()
    if not url:
        return rec

    if skip_placeholder and is_placeholder_url(url):
        rec["fetch_retries"] = 0
        rec["fetch_source"] = "PLACEHOLDER_GUARD"
        rec["fetch_reason"] = "PLACEHOLDER_URL_SKIPPED"
        return rec

    instant_disc = int(float(rec.get("instant_discount", 0) or 0))
    verified_coupon = int(float(rec.get("verified_coupon", 0) or 0))
    prev_oos = int(rec.get("oos_streak", 0) or 0)

    pchome_id = extract_pchome_prod_id(url)
    if pchome_id:
        api_url = f"https://ecapi.pchome.com.tw/ecshop/prodapi/v2/prod/{urllib.parse.quote(pchome_id)}&fields=Name,Price"
        code, body, retries = fetcher(api_url)
        rec["fetch_retries"] = retries
        if code == 404 or code >= 500:
            rec["status"] = "STALE_LINK"
            rec["can_compile_card"] = False
            rec["fetch_source"] = "PCHOME_API_V2"
            rec["fetch_reason"] = f"HTTP_{code}"
            return rec

        parsed_p, title, src = parse_pchome_api_json(body)
        rec["fetch_source"] = src
        if parsed_p is None:
            rec["status"] = "STALE_LINK" if src == "PCHOME_EMPTY_OR_DELISTED" else "OUT_OF_STOCK"
            rec["oos_streak"] = prev_oos + (0 if rec["status"] == "STALE_LINK" else 1)
            rec["can_compile_card"] = False
            rec["fetch_reason"] = src
            return rec

        rec["list_price"] = parsed_p
        if title and not rec.get("title"):
            rec["title"] = title
        rec["net_price"] = compute_net_price(parsed_p, instant_disc, verified_coupon)
        rec["status"] = "ACTIVE"
        rec["oos_streak"] = 0
        rec["can_compile_card"] = not bool(rec.get("is_custom_upgrade", False))
        rec["fetch_reason"] = "OK"
        return rec

    code, html, retries = fetcher(url)
    list_price = rec.get("list_price", rec.get("net_price"))
    fetch_source = "HTML_GENERIC"
    lower_url = url.lower()
    if code == 200:
        if "momoshop.com.tw" in lower_url:
            parsed_p, src = parse_momo_price_from_html(html)
            fetch_source = src
            if parsed_p:
                list_price = parsed_p
                rec["list_price"] = parsed_p
        elif "shopee.tw" in lower_url:
            parsed_p, src = parse_shopee_price_from_html(html)
            fetch_source = src
            if parsed_p:
                list_price = parsed_p
                rec["list_price"] = parsed_p
        elif "coolpc.com.tw" in lower_url:
            parsed_p, src = parse_coolpc_price_from_html(html)
            fetch_source = src
            if parsed_p:
                list_price = parsed_p
                rec["list_price"] = parsed_p

    ev = evaluate_html_status(code, html, prev_oos, list_price, instant_disc, verified_coupon)
    rec["status"] = ev["status"]
    rec["oos_streak"] = ev["oos_streak"]
    rec["can_compile_card"] = ev["can_compile_card"] and not bool(rec.get("is_custom_upgrade", False))
    if ev["net_price"] is not None:
        rec["net_price"] = ev["net_price"]
    rec["fetch_retries"] = retries
    rec["fetch_source"] = fetch_source
    rec["fetch_reason"] = ev["reason"]
    return rec


def run_live_batch(
    input_path: Path,
    output_path: Path,
    sleep_sec: float = 0.8,
    fetcher: Callable[[str], tuple[int, str, int]] = fetch_url_with_backoff,
) -> list[dict[str, Any]]:
    """批次即時查價（PChome 24h API v2 + momo + Shopee + CoolPC），供 CLI 與 run_daily_local.py 共用"""
    items = json.loads(input_path.read_text(encoding="utf-8"))
    updated = []
    for idx, item in enumerate(items):
        updated.append(fetch_listing_price_live(item, fetcher=fetcher))
        if sleep_sec > 0 and idx < len(items) - 1:
            time.sleep(sleep_sec)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(updated, ensure_ascii=False, indent=2), encoding="utf-8")
    return updated


def run_mock_batch(input_path: Path, output_path: Path) -> list[dict[str, Any]]:
    """離線確定性模擬模式：不發起真實網路請求，直接驗證淨價與停售閘道欄位"""
    items = json.loads(input_path.read_text(encoding="utf-8"))
    results = []
    for item in items:
        rec = dict(item)
        if rec.get("status", "ACTIVE").upper() == "STALE_LINK":
            ev = evaluate_html_status(404, "", rec.get("oos_streak", 0), rec.get("net_price"))
            rec["status"] = ev["status"]
            rec["can_compile_card"] = ev["can_compile_card"]
            rec["fetch_reason"] = ev["reason"]
        else:
            net_p = compute_net_price(
                rec.get("list_price", rec.get("net_price", 0)),
                rec.get("instant_discount", 0),
                rec.get("verified_coupon", 0),
            )
            rec["net_price"] = net_p
            rec["status"] = rec.get("status", "ACTIVE").upper()
            rec["can_compile_card"] = rec["status"] == "ACTIVE" and not bool(rec.get("is_custom_upgrade", False))
            rec["fetch_reason"] = "MOCK_OK"
        results.append(rec)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="筆電 #2 本地查價與淨價檢核 CLI (v2.8 — 支援 PChome/momo/Shopee/CoolPC 與範例網址防呆)")
    parser.add_argument("-i", "--input", required=True, type=Path, help="輸入候選筆電 JSON")
    parser.add_argument("-o", "--output", required=True, type=Path, help="輸出查價結果 JSON")
    parser.add_argument("--mock", action="store_true", help="離線模擬模式（供測試與無網路環境驗證）")
    args = parser.parse_args()

    if args.mock:
        res = run_mock_batch(args.input, args.output)
        print(f"離線模擬查價完成：共 {len(res)} 筆 → {args.output}")
        return

    updated = run_live_batch(args.input, args.output)
    print(f"本地查價完成：共 {len(updated)} 筆 → {args.output}")


if __name__ == "__main__":
    main()
