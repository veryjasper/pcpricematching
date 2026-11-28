#!/usr/bin/env python3
"""
samename_build_v02.py — 電腦規格查證紀錄靜態頁面產生器（v0.5 / v22 強化版）
- 零外部套件（僅用 Python 3 標準庫），零 JavaScript（100% 符合 _headers CSP）
- 唯一資料來源：8 欄 Markdown 複核卡（# | 區 | 說法 | 來源 | 欄位 | 目前記的值 | 第1次 | 第2次）
- 支援宣告式設定檔（site_config.json）、公開更正歸檔紀錄（corrections_log.json）與 CLI 覆寫參數
- v22 修正：支援動態 data_filename（讓 phase2.html 正確連結 data_phase2.json 而非硬編碼 data.json）
- 嚴格執行看板 F10 規則：
  1. 第 1、2 次皆須為「✔ MM/DD」或「✔ YYYY-MM-DD」且日期不同，方計為已複核。
  2. 每個案例在每一區至少須有 2 條已複核項目，正式版才會輸出該案例卡。
  3. 用詞紅線檢查：同時掃描複核卡與更正紀錄（corrections_log.json），命中價格或指控字眼即中止輸出。
  4. --self-test 執行內建 7 項自動化回歸測試。
"""
import re
import sys
import html
import argparse
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_SITE_NAME = "電腦規格查證紀錄（暫名：對號 / 同名不同機）"
DEFAULT_CONTACT = "[待填入正式更正聯絡信箱]"
SITE_NAME = DEFAULT_SITE_NAME
CONTACT = DEFAULT_CONTACT

REDLINE_RULES = [
    ("價格字眼", re.compile(r"(NT\$|\$\s*\d|\d+\s*元|萬元|便宜|較貴)")),
    ("指控性字眼", re.compile(r"(誤植|寫錯|錯誤|不實|詐欺|騙人|標錯|假貨)")),
]

VERIFIED_RE = re.compile(r"✔\s*(\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}/\d{1,2})")
MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)]+)\)")


def load_site_config(config_path: Path = None) -> dict:
    p = config_path or (SCRIPT_DIR / "site_config.json")
    if p and p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {}


def load_corrections(corr_path: Path = None) -> list:
    p = corr_path or (SCRIPT_DIR / "corrections_log.json")
    if p and p.exists():
        data = json.loads(p.read_text(encoding="utf-8"))
        return list(data.get("entries", []))
    return []


def parse_date_token(cell: str):
    m = VERIFIED_RE.search(cell or "")
    return m.group(1) if m else None


def is_double_verified(c1: str, c2: str) -> bool:
    d1 = parse_date_token(c1)
    d2 = parse_date_token(c2)
    return bool(d1 and d2 and d1 != d2)


def render_inline_md(text: str) -> str:
    parts = []
    last = 0
    for m in MD_LINK_RE.finditer(text):
        parts.append(html.escape(text[last:m.start()]))
        parts.append(
            f'<a href="{html.escape(m.group(2), quote=True)}" target="_blank" rel="noopener">'
            f'{html.escape(m.group(1))}</a>'
        )
        last = m.end()
    parts.append(html.escape(text[last:]))
    return "".join(parts)


def parse_card(md_text: str):
    cases = []
    cur = None
    for raw_line in md_text.splitlines():
        line = raw_line.strip()
        if line.startswith("## "):
            if cur:
                cases.append(cur)
            cur = {"title": line[3:].strip(), "summary": "", "rows": []}
        elif cur and line.startswith("> 摘要："):
            cur["summary"] = line[len("> 摘要："):].strip()
        elif cur and line.startswith("|") and line.endswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) != 8:
                continue
            if cells[0] in ("#", "---") or set(cells[0]) <= set("-: "):
                continue
            cur["rows"].append({
                "id": cells[0],
                "zone": cells[1],
                "claim": cells[2],
                "source": cells[3],
                "field": cells[4],
                "value": cells[5],
                "v1": cells[6],
                "v2": cells[7],
                "verified": is_double_verified(cells[6], cells[7]),
            })
    if cur:
        cases.append(cur)
    return cases


def check_redlines(cases, draft: bool):
    hits = []
    for c in cases:
        for text_label, txt in [("標題", c["title"]), ("摘要", c["summary"])]:
            for rname, pat in REDLINE_RULES:
                m = pat.search(txt)
                if m:
                    hits.append(f"{c['title']} ({text_label}) 命中 {rname}: {m.group(0)}")
        for r in c["rows"]:
            if not draft and not r["verified"]:
                continue
            for col in ("claim", "field", "value"):
                for rname, pat in REDLINE_RULES:
                    m = pat.search(r[col])
                    if m:
                        hits.append(f"{r['id']} ({col}) 命中 {rname}: {m.group(0)}")
    return hits


def check_corrections_redlines(corrections: list):
    hits = []
    for idx, entry in enumerate(corrections or [], 1):
        for field in ("case_id", "status", "note"):
            txt = str(entry.get(field, ""))
            for rname, pat in REDLINE_RULES:
                m = pat.search(txt)
                if m:
                    hits.append(f"corrections[{idx}].{field} 命中 {rname}: {m.group(0)}")
    return hits


def build_corrections_html(corrections: list) -> str:
    if not corrections:
        body = '<p class="empty">目前尚無異議或來源頁更新歸檔紀錄；若發現來源頁已修正，歡迎附上網址來信通知，我們將於 48 小時內複核加註。</p>'
    else:
        rows = []
        for e in corrections:
            url = str(e.get("source_url", "")).strip()
            link_html = (
                f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener">原頁連結</a>'
                if url.startswith("http")
                else "—"
            )
            rows.append(
                f"<tr>"
                f"<td>{html.escape(str(e.get('date', '')))}</td>"
                f"<td><strong>{html.escape(str(e.get('case_id', '')))}</strong></td>"
                f"<td>{html.escape(str(e.get('status', '')))}</td>"
                f"<td>{html.escape(str(e.get('note', '')))}</td>"
                f"<td>{link_html}</td>"
                f"</tr>"
            )
        body = (
            '<div class="table-wrap"><table><thead>'
            '<tr><th>複查日期</th><th>條目</th><th>狀態</th><th>客觀更新紀錄</th><th>來源</th></tr>'
            f'</thead><tbody>{"".join(rows)}</tbody></table></div>'
        )
    return (
        '<section class="card" id="corrections" style="margin-top:24px;border-left:4px solid #0f766e;">\n'
        '  <h2 style="margin-top:0;">48 小時異議與來源頁更新歸檔紀錄</h2>\n'
        f'  {body}\n'
        '</section>'
    )


def build_disclaimer_html(draft: bool, data_filename: str = "data.json") -> str:
    safe_fn = html.escape(data_filename, quote=True)
    draft_fn = safe_fn.replace(".json", "_DRAFT.json") if not safe_fn.endswith("_DRAFT.json") else safe_fn
    data_link = (
        f'<code>{safe_fn}</code>（預覽草案版：<code>{draft_fn}</code>）'
        if draft
        else f'<a href="{safe_fn}" download><code>{safe_fn}</code></a>'
    )
    return (
        '<section class="card" id="methodology" style="margin-top:24px;border-left:4px solid #1e3a8a;">\n'
        '  <h2 style="margin-top:0;">查證方法論、公開法規脈絡與免責聲明</h2>\n'
        '  <ul style="margin:8px 0;padding-left:20px;line-height:1.65;">\n'
        '    <li><strong>雙次跨日人工複核標準</strong>：正式公開之每筆紀錄均須由人工間隔至少 24 小時完成兩次本機頁面核對並留存帶日期與 SHA-256 雜湊之截圖檔案；單次觀察或自動化預查不列入正式公開條目。</li>\n'
        '    <li><strong>客觀並陳與利益迴避</strong>：本站為非營利個人公共紀錄，無廣告、無聯盟分潤連結、不提供購買推薦或價格比較，僅忠實並列公開網頁於查證當下之規格文字。</li>\n'
        '    <li><strong>公開法規脈絡與免責聲明</strong>：台灣法制於<a href="https://law.moj.gov.tw/LawClass/LawSingle.aspx?pcode=J0170001&amp;flno=4" target="_blank" rel="noopener">《消費者保護法》第 4 條</a>、<a href="https://law.moj.gov.tw/LawClass/LawSingle.aspx?pcode=J0170001&amp;flno=22" target="_blank" rel="noopener">第 22 條</a>及<a href="https://law.moj.gov.tw/LawClass/LawSingle.aspx?pcode=J0150002&amp;flno=21" target="_blank" rel="noopener">《公平交易法》第 21 條</a>均肯認充分與正確商品資訊之重要性。本站僅紀錄公開頁面之文字差異供消費者識讀參考，不對任何品牌、代理商或通路是否構成違法、違約或故意行為作法律認定。</li>\n'
        '    <li><strong>48 小時異議與更新回報</strong>：若品牌、通路或讀者發現來源頁面已更新規格或本站紀錄有疏漏，請附上公開網址來信通知；我們將於 48 小時內重新複核並於保留歷史查證日期的前提下加註最新標示。</li>\n'
        f'    <li><strong>開放資料授權</strong>：本站結構化查證資料集（{data_link}）採 CC BY 4.0 授權釋出，歡迎學術、消保與公民科技專案引用。</li>\n'
        '  </ul>\n'
        '</section>'
    )


def build_html(
    cases,
    draft: bool,
    site_name: str = None,
    contact: str = None,
    corrections: list = None,
    data_filename: str = "data.json",
    feed_href: str = "",
) -> str:
    eff_site = site_name or SITE_NAME
    eff_contact = contact or CONTACT
    safe_data_fn = html.escape(data_filename or "data.json", quote=True)
    zones = [
        ("①", "zone-1", "區①：同名不同機", "相同商品名稱或系列型號下，對應不同原廠料號，且關鍵硬體或保固規格不同。", "z1"),
        ("②", "zone-2", "區②：同一台、寫法不同", "相同原廠料號或同一商品頁面中，不同來源或同一頁不同區塊所刊載之規格文字不一致。", "z2"),
    ]
    sections_html = []
    total_cards = 0
    total_verified_rows = sum(1 for c in cases for r in c["rows"] if r["verified"])

    for z_key, z_anchor, z_title, z_desc, z_cls in zones:
        cards_html = []
        for c in cases:
            z_rows = [r for r in c["rows"] if z_key in r["zone"]]
            if not z_rows:
                continue
            v_rows = [r for r in z_rows if r["verified"]]
            show_rows = z_rows if draft else v_rows
            if not draft and len(v_rows) < 2:
                continue
            total_cards += 1
            badge = (
                f'<span class="tag-ok">已複核 {len(v_rows)}/{len(z_rows)}</span>'
                if len(v_rows) >= 2 and len(v_rows) == len(z_rows)
                else f'<span class="tag-draft">未複核（已核 {len(v_rows)}/{len(z_rows)}）</span>'
            )
            tr_list = []
            for r in show_rows:
                st_tag = "✔ 雙次確認" if r["verified"] else "⚠ 未複核"
                tr_list.append(
                    f"<tr>"
                    f"<td><strong>{html.escape(r['id'])}</strong></td>"
                    f"<td>{render_inline_md(r['source'])}</td>"
                    f"<td>{html.escape(r['field'])}</td>"
                    f"<td>{render_inline_md(r['value'])}</td>"
                    f"<td>{html.escape(st_tag)}</td>"
                    f"</tr>"
                )
            cards_html.append(
                f'<article class="card">'
                f'<div class="card-top"><h3>{html.escape(c["title"])}</h3>{badge}</div>'
                f'<p class="summary">{html.escape(c["summary"])}</p>'
                f'<div class="table-wrap"><table><thead><tr><th>#</th><th>來源</th><th>欄位</th><th>觀察紀錄</th><th>複核</th></tr></thead>'
                f'<tbody>{"".join(tr_list)}</tbody></table></div>'
                f'</article>'
            )
        if not cards_html:
            cards_html.append('<p class="empty">（目前本區尚無達標之已複核案例）</p>')
        sections_html.append(
            f'<div class="zone-head {z_cls}" id="{z_anchor}"><h2>{z_title}</h2><p>{z_desc}</p></div>'
            + "\n".join(cards_html)
        )

    robots = '<meta name="robots" content="noindex,nofollow">' if draft else ""
    banner = (
        '<div class="draft-bar">⚠ 預覽草案版（DRAFT / noindex）— 含未完成兩次隔日人工截圖複核之項目，僅供內部檢視。</div>'
        if draft
        else ""
    )
    lead_desc = "本頁僅記錄特定觀察日期於公開網頁見得之規格文字及其不一致處；不含售價、不含導購連結、不提供購買建議。"
    footer_json = f'｜<a href="{safe_data_fn}" download>下載 CC BY 4.0 開放資料（{safe_data_fn}）</a>' if not draft else ""
    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
{robots}
<meta name="description" content="{html.escape(lead_desc)}">
<meta property="og:title" content="{html.escape(eff_site)}">
<meta property="og:description" content="{html.escape(lead_desc)}">
<meta property="og:type" content="website">
{f'<link rel="alternate" type="application/atom+xml" title="{html.escape(eff_site, quote=True)} Atom Feed" href="{html.escape(feed_href, quote=True)}">' if (feed_href and not draft) else ''}
<title>{html.escape(eff_site)}</title>
<style>
  :root {{ --bg:#fafaf9; --card:#fff; --ink:#1c1917; --muted:#57534e; --line:#e7e5e4; --z1:#1d4ed8; --z2:#0f766e; --draft:#b91c1c; --ok:#15803d; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans TC",sans-serif; background:var(--bg); color:var(--ink); line-height:1.65; }}
  .draft-bar {{ background:#fef2f2; color:var(--draft); border-bottom:2px solid #fecaca; padding:10px 16px; text-align:center; font-size:0.9rem; font-weight:700; }}
  header, main, footer {{ max-width:960px; margin:0 auto; padding:0 16px; }}
  header {{ margin-top:26px; margin-bottom:18px; }}
  h1 {{ margin:0 0 8px; font-size:1.7rem; }}
  .lead {{ color:var(--muted); margin:0 0 14px; font-size:0.95rem; }}
  .notice {{ background:#fff; border:1px solid var(--line); border-radius:12px; padding:14px 18px; font-size:0.89rem; }}
  .jump-nav {{ display:flex; flex-wrap:wrap; gap:8px; margin-top:12px; }}
  .jump-nav a {{ display:inline-block; font-size:0.84rem; padding:4px 11px; border-radius:999px; background:#fff; border:1px solid var(--line); color:var(--ink); }}
  .jump-nav a:hover {{ background:#f5f5f4; text-decoration:none; }}
  .zone-head {{ margin:28px 0 12px; padding:13px 16px; border-radius:12px; background:#fff; border:1px solid var(--line); border-left:5px solid var(--z1); }}
  .zone-head.z2 {{ border-left-color:var(--z2); }}
  .zone-head h2 {{ margin:0 0 4px; font-size:1.18rem; }}
  .zone-head p {{ margin:0; font-size:0.89rem; color:var(--muted); }}
  .card {{ background:var(--card); border:1px solid var(--line); border-radius:12px; padding:16px 18px; margin-bottom:14px; }}
  .card-top {{ display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:8px; margin-bottom:6px; }}
  .card h3 {{ margin:0; font-size:1.05rem; }}
  .tag-draft {{ font-size:0.78rem; font-weight:700; color:var(--draft); background:#fee2e2; padding:2px 8px; border-radius:999px; }}
  .tag-ok {{ font-size:0.78rem; font-weight:700; color:var(--ok); background:#dcfce7; padding:2px 8px; border-radius:999px; }}
  .summary {{ margin:0 0 10px; font-size:0.92rem; color:#292524; }}
  .table-wrap {{ width:100%; overflow-x:auto; -webkit-overflow-scrolling:touch; }}
  table {{ width:100%; border-collapse:collapse; font-size:0.86rem; min-width:560px; }}
  th, td {{ text-align:left; padding:7px 9px; border-top:1px solid var(--line); vertical-align:top; }}
  th {{ background:#f5f5f4; font-weight:600; }}
  a {{ color:#1d4ed8; text-decoration:none; }}
  a:hover {{ text-decoration:underline; }}
  .empty {{ color:var(--muted); font-size:0.9rem; font-style:italic; }}
  .skip-link {{ position:absolute; left:-9999px; top:0; background:#1c1917; color:#fff; padding:8px 14px; z-index:100; }}
  .skip-link:focus {{ left:12px; top:12px; border-radius:8px; }}
  footer {{ margin:32px auto 40px; padding-top:14px; border-top:1px solid var(--line); font-size:0.84rem; color:var(--muted); }}
  @media print {{ .draft-bar, .jump-nav, .skip-link {{ display:none !important; }} body {{ background:#fff; }} .card {{ break-inside:avoid; border-color:#d6d3d1; }} }}
</style>
</head>
<body>
<a class="skip-link" href="#main-content">跳至主要內容</a>
{banner}
<header>
  <h1>{html.escape(eff_site)}</h1>
  <p class="lead">{html.escape(lead_desc)}</p>
  <div class="notice">
    <strong>單人複核聲明：</strong>正式公開條目均經維護者本人隔至少 24 小時兩次開頁核對並留存截圖。「同名」指相同商品名稱或系列型號但料號不同。若原頁已更新或需更正，請聯繫：<code>{html.escape(eff_contact)}</code>。
  </div>
  <nav class="jump-nav" aria-label="頁面區塊導覽">
    <a href="#zone-1">區①：同名不同機</a>
    <a href="#zone-2">區②：同一台、寫法不同</a>
    <a href="#corrections">異議與更正紀錄</a>
    <a href="#methodology">查證方法論與免責聲明</a>
  </nav>
</header>
<main id="main-content">{"".join(sections_html)}{build_corrections_html(corrections or [])}{build_disclaimer_html(draft, data_filename=safe_data_fn)}</main>
<footer>統計：輸出案例卡 {total_cards} 張｜雙次已複核條目 {total_verified_rows} 條｜更正歸檔 {len(corrections or [])} 筆｜模式：{"預覽草案" if draft else "正式公開版"}{footer_json}</footer>
</body>
</html>
"""


def export_open_data_json(cases, draft: bool, site_name: str = None, corrections: list = None) -> dict:
    """輸出 CC BY 4.0 結構化開放資料集（schema v1.2，含更正歸檔陣列）。"""
    out_cases = []
    for c in cases:
        rows = c["rows"] if draft else [r for r in c["rows"] if r["verified"]]
        if not draft and len(rows) < 2:
            continue
        out_cases.append({
            "title": c["title"],
            "summary": c["summary"],
            "rows": [
                {
                    "id": r["id"], "zone": r["zone"], "claim": r["claim"],
                    "source": r["source"], "field": r["field"], "value": r["value"],
                    "v1": r["v1"], "v2": r["v2"], "double_verified": r["verified"],
                }
                for r in rows
            ],
        })
    return {
        "schema_version": "1.2",
        "site_name": site_name or SITE_NAME,
        "generated_at": datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"),
        "license": "CC-BY-4.0",
        "mode": "draft" if draft else "production",
        "case_count": len(out_cases),
        "corrections_count": len(corrections or []),
        "cases": out_cases,
        "corrections": list(corrections or []),
    }


def run_self_test():
    # Test 1: Unverified card produces 0 cards in prod mode
    sample = """## 案例 T1｜測試機型
> 摘要：於某日觀察不同料號規格不同。
| # | 區 | 說法 | 來源 | 欄位 | 目前記的值 | 第1次 | 第2次 |
|---|---|---|---|---|---|---|---|
| t1a | ① | 說法A | [官網](https://example.com/a) | 面板 | IPS 300nits | ✔ 11/25 | |
| t1b | ① | 說法B | [官網](https://example.com/b) | 面板 | TN 250nits | ✔ 11/25 | ✔ 11/25 |
"""
    cases = parse_card(sample)
    assert len(cases) == 1 and len(cases[0]["rows"]) == 2
    assert not cases[0]["rows"][0]["verified"]
    assert not cases[0]["rows"][1]["verified"], "Same-day double check must NOT pass!"
    out_prod = build_html(cases, draft=False)
    assert "輸出案例卡 0 張" in out_prod

    # Test 2: Different-day double verification passes (>=2 rows)
    sample2 = sample.replace("| ✔ 11/25 | |", "| ✔ 11/25 | ✔ 11/26 |").replace("| ✔ 11/25 | ✔ 11/25 |", "| ✔ 11/25 | ✔ 11/26 |")
    cases2 = parse_card(sample2)
    assert all(r["verified"] for r in cases2[0]["rows"])
    out_prod2 = build_html(cases2, draft=False)
    assert "輸出案例卡 1 張" in out_prod2
    assert 'href="data.json"' in out_prod2

    # Test 3: Red-line blocker catches forbidden words & prices
    bad = sample2.replace("IPS 300nits", "通路寫錯且便宜 25000 元")
    hits = check_redlines(parse_card(bad), draft=False)
    assert len(hits) >= 2, f"Expected redline hits, got {hits}"

    # Test 4: Draft mode emits noindex & draft banner
    out_draft = build_html(cases, draft=True)
    assert "noindex,nofollow" in out_draft and "輸出案例卡 1 張" in out_draft

    # Test 5: CLI override + XSS HTML escaping
    xss_sample = sample2.replace("IPS 300nits", "<script>alert(1)</script>")
    out_xss = build_html(parse_card(xss_sample), draft=False, site_name="對號 matchpn", contact="fix@matchpn.tw")
    assert "對號 matchpn" in out_xss and "fix@matchpn.tw" in out_xss
    assert "[待填入正式更正聯絡信箱]" not in out_xss
    assert "<script>alert(1)</script>" not in out_xss and "&lt;script&gt;alert(1)&lt;/script&gt;" in out_xss

    # Test 6: Corrections log rendering + F10 redline blocking on correction entries
    good_corr = [{"date": "2026-12-05", "case_id": "10a", "source_url": "https://example.com/10a", "status": "來源頁已更新", "note": "摘要欄位已調整為 180W"}]
    assert check_corrections_redlines(good_corr) == []
    out_corr = build_html(cases2, draft=False, corrections=good_corr)
    assert "摘要欄位已調整為 180W" in out_corr and "更正歸檔 1 筆" in out_corr
    bad_corr = [{"date": "2026-12-05", "case_id": "10a", "status": "來源頁已更新", "note": "原頁寫錯價格便宜 NT$999"}]
    assert len(check_corrections_redlines(bad_corr)) >= 2

    # Test 7: Dynamic data_filename for Phase 2
    out_p2 = build_html(cases2, draft=False, data_filename="data_phase2.json")
    assert 'href="data_phase2.json"' in out_p2 and 'href="data.json"' not in out_p2
    print("SELF_TEST_ALL_7_PASSED")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("card", nargs="?", help="複核卡 Markdown 路徑")
    ap.add_argument("-o", "--output", default="index.html", help="輸出 HTML 路徑")
    ap.add_argument("--draft", action="store_true", help="輸出預覽草案版（含未複核項目與 noindex）")
    ap.add_argument("--export-json", default="", help="同時輸出 CC BY 4.0 開放資料 JSON 路徑")
    ap.add_argument("--data-filename", default="", help="頁面內開放資料連結檔名（預設由 --export-json 檔名或 data.json 推導）")
    ap.add_argument("--config", default="", help="site_config.json 路徑（未指定時自動讀取同目錄預設檔）")
    ap.add_argument("--corrections", default="", help="corrections_log.json 路徑（未指定時自動讀取同目錄預設檔）")
    ap.add_argument("--site-name", default="", help="覆寫網站名稱（優先於 site_config.json）")
    ap.add_argument("--contact", default="", help="覆寫正式更正聯絡信箱（優先於 site_config.json）")
    ap.add_argument("--self-test", action="store_true", help="執行內建自動化回歸測試")
    args = ap.parse_args()

    if args.self_test:
        run_self_test()
        return

    if not args.card:
        ap.error("請指定複核卡檔案路徑，或使用 --self-test")

    cfg = load_site_config(Path(args.config) if args.config else None)
    corrections = load_corrections(Path(args.corrections) if args.corrections else None)
    md_text = Path(args.card).read_text(encoding="utf-8")
    cases = parse_card(md_text)
    hits = check_redlines(cases, draft=args.draft) + check_corrections_redlines(corrections)
    if hits:
        print("用詞紅線檢查未通過，已中止輸出：", file=sys.stderr)
        for h in hits:
            print("  -", h, file=sys.stderr)
        sys.exit(2)

    site_name = args.site_name or cfg.get("site_name") or SITE_NAME
    contact = args.contact or cfg.get("contact") or CONTACT
    data_fn = args.data_filename or (Path(args.export_json).name if args.export_json else "data.json")
    html_out = build_html(
        cases, draft=args.draft, site_name=site_name, contact=contact,
        corrections=corrections, data_filename=data_fn,
    )
    Path(args.output).write_text(html_out, encoding="utf-8")
    if args.export_json:
        jp = Path(args.export_json)
        jp.write_text(
            json.dumps(export_open_data_json(cases, draft=args.draft, site_name=site_name, corrections=corrections), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    v_cnt = sum(1 for c in cases for r in c["rows"] if r["verified"])
    t_cnt = sum(len(c["rows"]) for c in cases)
    print(f"OK: parsed {len(cases)} cases, {t_cnt} rows ({v_cnt} double-verified) -> {args.output}")


if __name__ == "__main__":
    main()
