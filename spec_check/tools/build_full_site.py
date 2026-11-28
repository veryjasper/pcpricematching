#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_full_site.py — 全站多頁靜態部署打包器（v25：新增零 JS 開放資料入口頁 opendata.html 與 Atom 探索連結）
- 零外部套件、零 JavaScript（100% 符合 _headers CSP）
- 一次整合產出：
  1. index.html（階段一：筆電與品牌桌機）＋ data.json（CC BY 4.0 v1.2）
  2. phase2.html（階段二：6 大 3C 延伸品類，正確連結 data_phase2.json）＋ data_phase2.json（CC BY 4.0 v1.2）
  3. checklist.html（買電腦前先查料號與特仕機 6 項自檢圖卡，保留 @media print）
  4. opendata.html（零 JS 開放資料下載、JSON Schema、Atom 訂閱與 CC BY 4.0 引用範例入口頁）
  5. schema_v1.2.json（JSON Schema Draft 2020-12 開放資料結構規格）
  6. feed.xml（Atom 1.0 訂閱源，提供 base_url 且正式模式時自動產出）
  7. _headers / 404.html / robots.txt / sitemap.xml（提供 base_url 時自動產出）
  8. deploy_manifest_sha256.json（全站交付檔案雜湊清冊）
- 嚴守 F5 規則 1：正式模式必須明確傳入 --confirm-human，否則拒絕產出正式站。
"""
import argparse
import hashlib
import html
import json
import sys
import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import evidence_manifest as em
import samename_build_v02 as sb
import sync_card_and_build as scb

SITE_NAV_CSS = (
    "<style>.site-top-nav{background:#1c1917;color:#fafaf9;padding:10px 16px;font-size:0.88rem;}"
    ".site-top-nav-inner{max-width:960px;margin:0 auto;display:flex;flex-wrap:wrap;gap:14px;align-items:center;}"
    ".site-top-nav a{color:#e7e5e4;text-decoration:none;font-weight:600;}"
    ".site-top-nav a:hover{color:#fff;text-decoration:underline;}"
    "@media print{.site-top-nav{display:none!important;}}</style>"
)


def make_site_nav(active: str, draft: bool) -> str:
    links = [
        ("index.html", "筆電與桌機紀錄", "p1"),
        ("phase2.html", "3C 延伸品類（6 案）", "p2"),
        ("checklist.html", "買前自檢圖卡（可列印）", "chk"),
        ("opendata.html", "開放資料與授權", "od"),
    ]
    items = []
    for href, label, key in links:
        style = ' style="color:#93c5fd;text-decoration:underline;"' if key == active else ""
        items.append(f'<a href="{href}"{style}>{html.escape(label)}</a>')
    return f'{SITE_NAV_CSS}<nav class="site-top-nav" aria-label="全站主導覽"><div class="site-top-nav-inner">{"".join(items)}</div></nav>'


def inject_top_nav(html_text: str, nav_html: str) -> str:
    idx = html_text.lower().find("<body>")
    if idx == -1:
        return nav_html + html_text
    pos = idx + len("<body>")
    return html_text[:pos] + "\n" + nav_html + "\n" + html_text[pos:]


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def build_json_schema_v12() -> dict:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Public PC & 3C Spec Verification Open Data (v1.2)",
        "type": "object",
        "required": [
            "schema_version", "site_name", "generated_at", "license",
            "mode", "case_count", "corrections_count", "cases", "corrections",
        ],
        "properties": {
            "schema_version": {"const": "1.2"},
            "site_name": {"type": "string", "minLength": 1},
            "generated_at": {"type": "string"},
            "license": {"const": "CC-BY-4.0"},
            "mode": {"enum": ["draft", "production"]},
            "case_count": {"type": "integer", "minimum": 0},
            "corrections_count": {"type": "integer", "minimum": 0},
            "cases": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["title", "summary", "rows"],
                    "properties": {
                        "title": {"type": "string"},
                        "summary": {"type": "string"},
                        "rows": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "required": ["id", "zone", "claim", "source", "field", "value", "v1", "v2", "double_verified"],
                                "properties": {
                                    "id": {"type": "string"},
                                    "zone": {"type": "string"},
                                    "claim": {"type": "string"},
                                    "source": {"type": "string"},
                                    "field": {"type": "string"},
                                    "value": {"type": "string"},
                                    "v1": {"type": "string"},
                                    "v2": {"type": "string"},
                                    "double_verified": {"type": "boolean"},
                                },
                            },
                        },
                    },
                },
            },
            "corrections": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["date", "case_id", "source_url", "status", "note"],
                    "properties": {
                        "date": {"type": "string"},
                        "case_id": {"type": "string"},
                        "source_url": {"type": "string"},
                        "status": {"enum": ["來源頁已更新", "條目暫時隱藏", "說明補充"]},
                        "note": {"type": "string"},
                    },
                },
            },
        },
    }


def build_atom_feed(base_url: str, site_name: str, data_p1: dict, data_p2: dict, corrections: list) -> str:
    clean = base_url.rstrip("/")
    now_iso = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
    entries = []
    for phase_slug, phase_label, dataset in [
        ("index.html", "筆電與桌機", data_p1),
        ("phase2.html", "3C 延伸品類", data_p2),
    ]:
        for idx, c in enumerate(dataset.get("cases", []), 1):
            eid = f"{clean}/{phase_slug}#case-{idx}"
            entries.append(
                "  <entry>\n"
                f"    <id>{html.escape(eid)}</id>\n"
                f"    <title>{html.escape(f'[{phase_label}] ' + c['title'])}</title>\n"
                f"    <link href=\"{html.escape(f'{clean}/{phase_slug}', quote=True)}\"/>\n"
                f"    <updated>{now_iso}</updated>\n"
                f"    <summary>{html.escape(c['summary'])}</summary>\n"
                "  </entry>\n"
            )
    for idx, corr in enumerate(corrections or [], 1):
        eid = f"{clean}/#correction-{idx}-{corr.get('case_id', '')}"
        entries.append(
            "  <entry>\n"
            f"    <id>{html.escape(eid)}</id>\n"
            f"    <title>{html.escape('[更正歸檔] ' + str(corr.get('case_id', '')) + ' — ' + str(corr.get('status', '')))}</title>\n"
            f"    <link href=\"{html.escape(f'{clean}/#corrections', quote=True)}\"/>\n"
            f"    <updated>{now_iso}</updated>\n"
            f"    <summary>{html.escape(str(corr.get('note', '')))}</summary>\n"
            "  </entry>\n"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<feed xmlns="http://www.w3.org/2005/Atom">\n'
        f"  <id>{html.escape(clean)}/</id>\n"
        f"  <title>{html.escape(site_name)}</title>\n"
        f"  <link href=\"{html.escape(clean + '/feed.xml', quote=True)}\" rel=\"self\"/>\n"
        f"  <link href=\"{html.escape(clean + '/', quote=True)}\"/>\n"
        f"  <updated>{now_iso}</updated>\n"
        + "".join(entries)
        + "</feed>\n"
    )


def build_opendata_html(
    site_name: str,
    contact: str,
    base_url: str,
    data_p1: dict,
    data_p2: dict,
    draft: bool,
) -> str:
    robots = '<meta name="robots" content="noindex,nofollow">' if draft else ""
    now_str = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M +0800")
    cite_url = base_url.rstrip("/") if base_url.startswith("http") else "（上線後填入正式網域）"
    feed_row = (
        '<tr><td><strong>Atom 1.0 訂閱源</strong></td><td><a href="feed.xml"><code>feed.xml</code></a></td><td>提供 RSS／Atom 閱讀器追蹤案例與更正歸檔更新</td></tr>'
        if (not draft and base_url.startswith("http"))
        else '<tr><td><strong>Atom 1.0 訂閱源</strong></td><td><code>feed.xml</code>（設定 https:// 網域並產出正式包時自動生成）</td><td>提供 RSS／Atom 閱讀器追蹤更新</td></tr>'
    )
    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
{robots}
<title>開放資料與授權｜{html.escape(site_name)}</title>
<style>
  :root {{ --bg:#fafaf9; --card:#fff; --ink:#1c1917; --muted:#57534e; --line:#e7e5e4; --accent:#1d4ed8; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans TC",sans-serif; background:var(--bg); color:var(--ink); line-height:1.65; }}
  header, main, footer {{ max-width:960px; margin:0 auto; padding:0 16px; }}
  header {{ margin-top:24px; margin-bottom:16px; }}
  h1 {{ margin:0 0 8px; font-size:1.6rem; }}
  .lead {{ color:var(--muted); margin:0; font-size:0.94rem; }}
  .card {{ background:var(--card); border:1px solid var(--line); border-radius:12px; padding:16px 18px; margin-bottom:16px; }}
  table {{ width:100%; border-collapse:collapse; font-size:0.88rem; }}
  th, td {{ text-align:left; padding:8px 10px; border-top:1px solid var(--line); vertical-align:top; }}
  th {{ background:#f5f5f4; }}
  pre {{ background:#f5f5f4; padding:12px; border-radius:8px; overflow-x:auto; font-size:0.84rem; }}
  a {{ color:var(--accent); text-decoration:none; }}
  a:hover {{ text-decoration:underline; }}
  footer {{ margin:28px auto 40px; padding-top:12px; border-top:1px solid var(--line); font-size:0.84rem; color:var(--muted); }}
</style>
</head>
<body>
<header>
  <h1>開放資料與 CC BY 4.0 授權說明</h1>
  <p class="lead">本站為非營利公共規格查證紀錄，所有結構化查證資料採 CC BY 4.0 釋出，歡迎學術研究、消保團體與公民科技專案免費引用。</p>
</header>
<main id="main-content">
  <section class="card">
    <h2 style="margin-top:0;">一、可下載檔案與結構規格（Schema v1.2）</h2>
    <table>
      <thead><tr><th>資料集</th><th>檔案連結</th><th>說明</th></tr></thead>
      <tbody>
        <tr><td><strong>階段一：筆電與品牌桌機</strong></td><td><a href="data.json" download><code>data.json</code></a></td><td>目前收錄 {data_p1['case_count']} 案（模式：{"預覽草案" if draft else "正式公開版"}）</td></tr>
        <tr><td><strong>階段二：6 大 3C 延伸品類</strong></td><td><a href="data_phase2.json" download><code>data_phase2.json</code></a></td><td>目前收錄 {data_p2['case_count']} 案（SSD／GaN／螢幕／路由器／行動電源／USB-C 線）</td></tr>
        <tr><td><strong>JSON Schema 規格</strong></td><td><a href="schema_v1.2.json" download><code>schema_v1.2.json</code></a></td><td>JSON Schema Draft 2020-12 結構驗證定義</td></tr>
        {feed_row}
      </tbody>
    </table>
  </section>
  <section class="card">
    <h2 style="margin-top:0;">二、建議引用格式（CC BY 4.0）</h2>
    <pre>{html.escape(site_name)}（{now_str[:10]}）。電腦與 3C 規格公開查證開放資料集（v1.2，CC BY 4.0）。取自 {html.escape(cite_url)}</pre>
    <p style="margin:8px 0 0;font-size:0.88rem;color:var(--muted);">若發現來源頁面已更新或需更正歸檔，請附上公開網址聯繫：<code>{html.escape(contact)}</code>（48 小時內複核加註）。</p>
  </section>
</main>
<footer>建置時間：{now_str}｜授權：CC BY 4.0（資料）／ MIT（程式碼）</footer>
</body>
</html>
"""


def build_site(
    card_p1: Path,
    card_p2: Path,
    checklist_html: Path,
    out_dir: Path,
    draft: bool = True,
    confirm_human: bool = False,
    config_path: Path = None,
    corrections_path: Path = None,
    base_url_override: str = None,
    scan_dir: Path = None,
) -> dict:
    if not draft and not confirm_human:
        raise PermissionError("依 F5 規則 1，產出正式全站部署包必須加上 --confirm-human（或改用 --draft 產出預覽包）。")

    cfg = sb.load_site_config(config_path)
    corrections = sb.load_corrections(corrections_path)
    site_name = cfg.get("site_name") or sb.SITE_NAME
    contact = cfg.get("contact") or sb.CONTACT
    base_url = (base_url_override if base_url_override is not None else cfg.get("base_url", "")).strip()

    md_p1 = card_p1.read_text(encoding="utf-8")
    md_p2 = card_p2.read_text(encoding="utf-8")
    synced_p1_changes = 0
    synced_p2_changes = 0
    if scan_dir is not None and scan_dir.exists() and confirm_human and not draft:
        rep = em.scan_screenshots(scan_dir)
        md_p1, ch1 = scb.sync_card_markdown(md_p1, rep["id_summary"], confirm_human=True)
        md_p2, ch2 = scb.sync_card_markdown(md_p2, rep["id_summary"], confirm_human=True)
        synced_p1_changes = len(ch1)
        synced_p2_changes = len(ch2)

    cases_p1 = sb.parse_card(md_p1)
    cases_p2 = sb.parse_card(md_p2)
    violations = (
        sb.check_redlines(cases_p1, draft=draft)
        + sb.check_redlines(cases_p2, draft=draft)
        + sb.check_corrections_redlines(corrections)
    )
    if violations:
        raise RuntimeError(f"F10 紅線檢查未通過：{violations}")

    out_dir.mkdir(parents=True, exist_ok=True)
    feed_href = "feed.xml" if (not draft and base_url.startswith("http")) else ""

    data_p1 = sb.export_open_data_json(cases_p1, draft=draft, site_name=site_name, corrections=corrections)
    data_p2 = sb.export_open_data_json(cases_p2, draft=draft, site_name=f"{site_name}｜3C 延伸品類", corrections=corrections)

    p1_html = inject_top_nav(
        sb.build_html(
            cases_p1, draft=draft, site_name=site_name, contact=contact,
            corrections=corrections, data_filename="data.json", feed_href=feed_href,
        ),
        make_site_nav("p1", draft=draft),
    )
    p2_html = inject_top_nav(
        sb.build_html(
            cases_p2, draft=draft, site_name=f"{site_name}｜3C 延伸品類", contact=contact,
            corrections=corrections, data_filename="data_phase2.json", feed_href=feed_href,
        ),
        make_site_nav("p2", draft=draft),
    )
    chk_raw = checklist_html.read_text(encoding="utf-8")
    if draft and "noindex" not in chk_raw.lower():
        chk_raw = chk_raw.replace("<head>", '<head>\n<meta name="robots" content="noindex,nofollow">', 1)
    chk_html = inject_top_nav(chk_raw, make_site_nav("chk", draft=draft))
    od_html = inject_top_nav(
        build_opendata_html(site_name, contact, base_url, data_p1, data_p2, draft=draft),
        make_site_nav("od", draft=draft),
    )

    (out_dir / "index.html").write_text(p1_html, encoding="utf-8")
    (out_dir / "phase2.html").write_text(p2_html, encoding="utf-8")
    (out_dir / "checklist.html").write_text(chk_html, encoding="utf-8")
    (out_dir / "opendata.html").write_text(od_html, encoding="utf-8")
    (out_dir / "data.json").write_text(json.dumps(data_p1, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "data_phase2.json").write_text(json.dumps(data_p2, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "schema_v1.2.json").write_text(
        json.dumps(build_json_schema_v12(), ensure_ascii=False, indent=2), encoding="utf-8"
    )

    dep_src = SCRIPT_DIR / "deploy_static_site"
    if dep_src.exists():
        for df in dep_src.iterdir():
            if df.is_file():
                (out_dir / df.name).write_bytes(df.read_bytes())

    if not draft and base_url.startswith("http"):
        clean = base_url.rstrip("/")
        today = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
        (out_dir / "feed.xml").write_text(
            build_atom_feed(clean, site_name, data_p1, data_p2, corrections), encoding="utf-8"
        )
        urls = ["/", "/phase2.html", "/checklist.html", "/opendata.html", "/data.json", "/data_phase2.json", "/schema_v1.2.json", "/feed.xml"]
        sm = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "".join(f"  <url><loc>{clean}{u}</loc><lastmod>{today}</lastmod></url>\n" for u in urls)
            + "</urlset>\n"
        )
        (out_dir / "sitemap.xml").write_text(sm, encoding="utf-8")
        (out_dir / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {clean}/sitemap.xml\n", encoding="utf-8")

    manifest = {}
    for f in sorted(out_dir.iterdir()):
        if f.is_file() and f.name != "deploy_manifest_sha256.json":
            manifest[f.name] = {"bytes": f.stat().st_size, "sha256": sha256_bytes(f.read_bytes())}
    (out_dir / "deploy_manifest_sha256.json").write_text(
        json.dumps({"mode": "draft" if draft else "production", "files": manifest}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {
        "mode": "draft" if draft else "production",
        "file_count": len(manifest),
        "p1_cases": data_p1["case_count"],
        "p2_cases": data_p2["case_count"],
        "synced_p1_changes": synced_p1_changes,
        "synced_p2_changes": synced_p2_changes,
        "out_dir": str(out_dir),
    }


def run_self_test():
    c1 = SCRIPT_DIR / "同名不同機_複核卡_階段一_20261125預填版.md"
    c2 = SCRIPT_DIR / "同名不同機_階段二3C先導複核卡_20261125.md"
    chk = ROOT_DIR / "04_買電腦前先查料號與特仕機自檢圖卡_可列印.html"
    with tempfile.TemporaryDirectory() as td:
        tp = Path(td)
        try:
            build_site(c1, c2, chk, tp / "bad", draft=False, confirm_human=False)
            raise AssertionError("Must reject unconfirmed production build!")
        except PermissionError:
            pass
        r_d = build_site(c1, c2, chk, tp / "draft_dist", draft=True)
        assert r_d["file_count"] >= 10
        assert (tp / "draft_dist/opendata.html").exists()
        assert "noindex" in (tp / "draft_dist/opendata.html").read_text(encoding="utf-8")

        d1, d2 = tp / "shots/screenshots_20261128", tp / "shots/screenshots_20261129"
        d1.mkdir(parents=True); d2.mkdir(parents=True)
        blob = b"\x89PNG\r\n\x1a\n" + b"X" * 20480
        for iid in ("1a", "1b", "P2-1a", "P2-1b"):
            (d1 / f"{iid}_Test_20261128.png").write_bytes(blob)
            (d2 / f"{iid}_Test_20261129.png").write_bytes(blob)
        r_p = build_site(
            c1, c2, chk, tp / "prod_dist", draft=False, confirm_human=True,
            base_url_override="https://matchpn.tw", scan_dir=tp / "shots",
        )
        assert r_p["p1_cases"] == 1 and r_p["p2_cases"] == 1
        od_txt = (tp / "prod_dist/opendata.html").read_text(encoding="utf-8")
        assert "<script" not in od_txt.lower() and "schema_v1.2.json" in od_txt and "feed.xml" in od_txt
        p1_txt = (tp / "prod_dist/index.html").read_text(encoding="utf-8")
        assert 'application/atom+xml' in p1_txt and 'skip-link' in p1_txt
        sm = (tp / "prod_dist/sitemap.xml").read_text(encoding="utf-8")
        assert "https://matchpn.tw/opendata.html" in sm
    print("BUILD_FULL_SITE_SELF_TEST_PASSED")


def main():
    ap = argparse.ArgumentParser(description="全站多頁靜態部署打包器（v25）")
    ap.add_argument("--card-p1", default=str(SCRIPT_DIR / "同名不同機_複核卡_階段一_20261125預填版.md"))
    ap.add_argument("--card-p2", default=str(SCRIPT_DIR / "同名不同機_階段二3C先導複核卡_20261125.md"))
    ap.add_argument("--checklist", default=str(ROOT_DIR / "04_買電腦前先查料號與特仕機自檢圖卡_可列印.html"))
    ap.add_argument("--scan-dir", default="", help="本機截圖根目錄（正式模式下自動同步 P1＋P2 跨日截圖）")
    ap.add_argument("-o", "--out-dir", default="dist_cloudflare")
    ap.add_argument("--draft", action="store_true", help="產出含 noindex 之預覽全站包")
    ap.add_argument("--confirm-human", action="store_true", help="確認已完成人工跨日截圖複核，產出正式部署包")
    ap.add_argument("--base-url", default=None, help="覆寫正式網域（例如 https://matchpn.tw）")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        run_self_test()
        return
    res = build_site(
        Path(args.card_p1), Path(args.card_p2), Path(args.checklist), Path(args.out_dir),
        draft=args.draft, confirm_human=args.confirm_human, base_url_override=args.base_url,
        scan_dir=Path(args.scan_dir) if args.scan_dir else None,
    )
    print(
        f"OK: built {res['mode']} full site ({res['file_count']} files, "
        f"P1={res['p1_cases']} cases, P2={res['p2_cases']} cases) -> {res['out_dir']}"
    )


if __name__ == "__main__":
    main()
