import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

import alert_dispatcher as ad  # noqa: E402
import channel_csv_importer as cci  # noqa: E402
import history_tracker as ht  # noqa: E402
import laptop_normalizer as ln  # noqa: E402
import local_price_fetcher as lpf  # noqa: E402
import pilot_card_compiler as pcc  # noqa: E402
import pipeline_orchestrator as po  # noqa: E402
import run_daily_local as rdl  # noqa: E402


class TestLaptopNormalizerAndGate(unittest.TestCase):
    def test_whitelist_models_exact(self):
        expected = {"16IMH10", "16AKP10", "ThinkBook16G8", "OmniBook3_16"}
        self.assertEqual(ln.VALID_MODELS, expected)

    def test_sanitize_preserves_underscore_for_omnibook(self):
        self.assertEqual(ln.sanitize_token("OmniBook3_16"), "OmniBook3_16")
        rec = ln.normalize_laptop_record({
            "model_code": "OmniBook3_16",
            "mpn": "B73Z6PA",
            "cpu": "R5-AI340",
            "ram_gb": 16,
            "ssd_tb": "1",
            "panel_gamut": "100sRGB",
            "channel": "PChome",
            "net_price": 25900,
            "is_custom_upgrade": False,
            "warranty_months": 24,
            "tax_included": True,
            "status": "ACTIVE",
            "can_compile_card": True,
            "url": "https://24h.pchome.com.tw/prod/EXAMPLE-OMNIBOOK",
        })
        self.assertEqual(rec["model_code"], "OmniBook3_16")
        self.assertEqual(rec["validation_errors"], [])
        self.assertTrue(rec["is_comparable"])
        self.assertTrue(rec["fingerprint"].startswith("OmniBook3_16_"))

    def test_unknown_model_and_invalid_gamut_warranty_tax(self):
        rec = ln.normalize_laptop_record({
            "model_code": "UnknownLaptop99",
            "mpn": "XX01",
            "cpu": "i5",
            "ram_gb": 16,
            "ssd_tb": "1",
            "panel_gamut": "72NTSC",
            "channel": "Shopee",
            "net_price": 21000,
            "is_custom_upgrade": False,
            "warranty_months": 18,
            "tax_included": False,
            "status": "ACTIVE",
            "url": "https://shopee.tw/test",
        })
        self.assertFalse(rec["is_comparable"])
        self.assertTrue(any("未知機型代碼" in e for e in rec["validation_errors"]))
        self.assertTrue(any("色域不合法" in e for e in rec["validation_errors"]))
        self.assertTrue(any("異常保固月數" in e for e in rec["validation_errors"]))

    def test_custom_upgrade_is_blocked_from_pilot_cards(self):
        rec = ln.normalize_laptop_record({
            "model_code": "ThinkBook16G8",
            "mpn": "21SH0012TW",
            "cpu": "U5-225H",
            "ram_gb": 32,
            "ssd_tb": "1",
            "panel_gamut": "100sRGB",
            "channel": "Shopee",
            "net_price": 28500,
            "is_custom_upgrade": True,
            "warranty_months": 24,
            "tax_included": True,
            "status": "ACTIVE",
            "can_compile_card": True,
            "url": "https://shopee.tw/example-thinkbook16g8-custom",
        })
        self.assertTrue(rec["fingerprint"].endswith("_CUSTOM"))
        self.assertFalse(rec["is_comparable"])
        ok, reasons = pcc.evaluate_gate(rec)
        self.assertFalse(ok)
        self.assertIn("CUSTOM_UPGRADE_EXCLUDED", reasons)
        self.assertIn("NOT_COMPARABLE", reasons)

    def test_stale_link_and_oos_are_blocked(self):
        for status in ("STALE_LINK", "OUT_OF_STOCK"):
            rec = ln.normalize_laptop_record({
                "model_code": "16IMH10",
                "mpn": "83JM001KTW",
                "cpu": "U5-225H",
                "ram_gb": 16,
                "ssd_tb": "1",
                "panel_gamut": "100sRGB",
                "channel": "momo",
                "net_price": 29900,
                "is_custom_upgrade": False,
                "warranty_months": 24,
                "tax_included": True,
                "status": status,
                "can_compile_card": False,
                "url": "https://www.momoshop.com.tw/goods/GoodsDetail.jsp?i_code=123",
            })
            ok, reasons = pcc.evaluate_gate(rec)
            self.assertFalse(ok)
            self.assertIn(f"STATUS_{status}", reasons)
            self.assertIn("CAN_COMPILE_FALSE", reasons)

    def test_sample_laptops_end_to_end_pipeline(self):
        sample_path = BASE_DIR / "sample_laptops.json"
        self.assertTrue(sample_path.exists())

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            norm_json = tmp_dir / "normalized.json"
            norm_csv = tmp_dir / "normalized.csv"
            dist_dir = tmp_dir / "dist_cards"

            ln.cmd_normalize(sample_path, norm_json)
            ln.cmd_normalize(sample_path, norm_csv)

            rows_json = ln.load_records(norm_json)
            rows_csv = ln.load_records(norm_csv)
            self.assertEqual(len(rows_json), 4)
            self.assertEqual(len(rows_csv), 4)

            cards, blocked = pcc.compile_cards(rows_json)
            self.assertEqual(len(cards), 2)
            self.assertEqual({c["model_code"] for c in cards}, {"16IMH10", "16AKP10"})
            self.assertEqual(len(blocked), 2)

            blocked_by_model = {b["model_code"]: b["block_reasons"] for b in blocked}
            self.assertIn("CUSTOM_UPGRADE_EXCLUDED", blocked_by_model["ThinkBook16G8"])
            self.assertIn("STATUS_STALE_LINK", blocked_by_model["OmniBook3_16"])

            proc = subprocess.run(
                [sys.executable, str(BASE_DIR / "pilot_card_compiler.py"), "-i", str(norm_json), "-o", str(dist_dir)],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("放行 2 張、阻擋 2 筆", proc.stdout)
            self.assertTrue((dist_dir / "pilot_cards.json").exists())
            self.assertTrue((dist_dir / "blocked_listings.json").exists())
            self.assertTrue((dist_dir / "pilot_cards.html").exists())

    def test_diff_detects_price_drop_and_spec_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            prev_path = tmp_dir / "prev.json"
            curr_path = tmp_dir / "curr.json"
            diff_path = tmp_dir / "diff.json"

            base = ln.normalize_laptop_record({
                "model_code": "16IMH10",
                "mpn": "83JM001KTW",
                "cpu": "U5-225H",
                "ram_gb": 16,
                "ssd_tb": "1",
                "panel_gamut": "100sRGB",
                "channel": "PChome",
                "net_price": 29900,
                "is_custom_upgrade": False,
                "warranty_months": 24,
                "tax_included": True,
                "status": "ACTIVE",
                "can_compile_card": True,
                "url": "https://24h.pchome.com.tw/prod/EXAMPLE-16IMH10",
            })
            updated = dict(base)
            updated["net_price"] = 27900
            updated["status"] = "OUT_OF_STOCK"

            prev_path.write_text(json.dumps([base], ensure_ascii=False), encoding="utf-8")
            curr_path.write_text(json.dumps([updated], ensure_ascii=False), encoding="utf-8")

            ln.cmd_diff(prev_path, curr_path, diff_path)
            diff_rows = json.loads(diff_path.read_text(encoding="utf-8"))
            types = {d["change_type"] for d in diff_rows}
            self.assertIn("PRICE_DROP", types)
            self.assertIn("SPEC_CHANGED", types)

    def test_pipeline_orchestrator_end_to_end_with_diff(self):
        sample_path = BASE_DIR / "sample_laptops.json"
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            run1_dir = tmp_dir / "run1"
            run2_dir = tmp_dir / "run2"

            b1 = po.run_orchestrator(sample_path, run1_dir)
            self.assertEqual(b1["summary"]["compiled_count"], 2)
            self.assertEqual(b1["summary"]["blocked_count"], 2)

            modified = json.loads(sample_path.read_text(encoding="utf-8"))
            modified[0]["net_price"] = 28900
            mod_input = tmp_dir / "sample_mod.json"
            mod_input.write_text(json.dumps(modified, ensure_ascii=False), encoding="utf-8")

            b2 = po.run_orchestrator(mod_input, run2_dir, prev_normalized_path=run1_dir / "normalized.json")
            self.assertEqual(b2["summary"]["diff_count"], 1)
            self.assertEqual(b2["diff"][0]["change_type"], "PRICE_DROP")

    def test_history_tracker_atl_excludes_blocked_and_detects_new_atl(self):
        sample = json.loads((BASE_DIR / "sample_laptops.json").read_text(encoding="utf-8"))
        day1 = [ln.normalize_laptop_record(x) for x in sample]
        day2_raw = json.loads(json.dumps(sample))
        day2_raw[0]["net_price"] = 28900
        day2 = [ln.normalize_laptop_record(x) for x in day2_raw]

        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "history.jsonl"
            ht.append_snapshot(ledger, day1, run_date="2026-11-26")
            ht.append_snapshot(ledger, day2, run_date="2026-11-28")
            trends = ht.compute_trends(ht.load_history(ledger))

            self.assertEqual(trends["eligible_series_count"], 2)
            by_model = {s["model_code"]: s for s in trends["series"]}
            self.assertTrue(by_model["16IMH10"]["is_new_atl"])
            self.assertEqual(by_model["16IMH10"]["atl_net_price"], 28900)
            self.assertIsNone(by_model["ThinkBook16G8"]["atl_net_price"])
            self.assertIsNone(by_model["OmniBook3_16"]["atl_net_price"])

    def test_local_price_fetcher_state_machine_and_net_price(self):
        self.assertEqual(lpf.compute_net_price(31900, 1000, 500), 30400)
        res_stale = lpf.evaluate_html_status(200, "<html><body>售完補貨中</body></html>", 2, 29900)
        self.assertEqual(res_stale["status"], "STALE_LINK")
        self.assertFalse(res_stale["can_compile_card"])
        res_ok = lpf.evaluate_html_status(200, "<html><body><button>加入購物車</button></body></html>", 1, 29900, 500, 400)
        self.assertEqual(res_ok["status"], "ACTIVE")
        self.assertEqual(res_ok["oos_streak"], 0)
        self.assertEqual(res_ok["net_price"], 29000)

    def test_pchome_api_v2_parser_and_live_fetcher(self):
        self.assertEqual(
            lpf.extract_pchome_prod_id("https://24h.pchome.com.tw/prod/DYAD5G-A900H1234"),
            "DYAD5G-A900H1234",
        )
        self.assertIsNone(lpf.extract_pchome_prod_id("https://www.momoshop.com.tw/goods/GoodsDetail.jsp?i_code=123"))

        def fake_fetcher(url: str) -> tuple[int, str, int]:
            if "ecapi.pchome.com.tw" in url and "DELISTED" in url:
                return 200, "{}", 0
            if "ecapi.pchome.com.tw" in url:
                return 200, json.dumps({"DYAD5G-A900H1234": {"Name": "Lenovo 16IMH10", "Price": {"P": 30900}}}), 1
            return 200, '<html><script type="application/ld+json">{"@type":"Product","offers":{"price":"32900"}}</script><button>加入購物車</button></html>', 0

        pc_active = lpf.fetch_listing_price_live({
            "model_code": "16IMH10",
            "url": "https://24h.pchome.com.tw/prod/DYAD5G-A900H1234",
            "instant_discount": 500,
            "verified_coupon": 500,
            "is_custom_upgrade": False,
        }, fetcher=fake_fetcher)
        self.assertEqual(pc_active["status"], "ACTIVE")
        self.assertEqual(pc_active["list_price"], 30900)
        self.assertEqual(pc_active["net_price"], 29900)
        self.assertEqual(pc_active["fetch_source"], "PCHOME_API_V2")
        self.assertTrue(pc_active["can_compile_card"])

        pc_delisted = lpf.fetch_listing_price_live({
            "model_code": "16IMH10",
            "url": "https://24h.pchome.com.tw/prod/DELISTED-01",
        }, fetcher=fake_fetcher)
        self.assertEqual(pc_delisted["status"], "STALE_LINK")
        self.assertFalse(pc_delisted["can_compile_card"])

        momo_active = lpf.fetch_listing_price_live({
            "model_code": "16AKP10",
            "url": "https://www.momoshop.com.tw/goods/GoodsDetail.jsp?i_code=13456789",
            "instant_discount": 1000,
            "verified_coupon": 0,
        }, fetcher=fake_fetcher)
        self.assertEqual(momo_active["status"], "ACTIVE")
        self.assertEqual(momo_active["net_price"], 31900)
        self.assertEqual(momo_active["fetch_source"], "MOMO_JSON_LD")

    def test_alert_dispatcher_blocks_false_positives_on_custom_and_stale(self):
        rules = {
            "target_net_prices": {
                "16IMH10": 29500,
                "ThinkBook16G8": 35000,
                "OmniBook3_16": 30000,
            },
            "notify_on_target_hit": True,
            "notify_on_new_atl": True,
            "notify_on_stale_link": True,
        }
        with tempfile.TemporaryDirectory() as tmp:
            bundle = po.run_orchestrator(BASE_DIR / "sample_laptops.json", Path(tmp))
            res = ad.evaluate_alerts(bundle, None, rules)
            types = [a["type"] for a in res["alerts"]]
            self.assertNotIn("TARGET_PRICE_HIT", types)
            self.assertIn("STALE_LINK_BLOCKED", types)

    def test_run_daily_local_two_day_autopilot_loop(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "daily_run"
            s1 = rdl.run_daily_pipeline(BASE_DIR / "sample_laptops.json", work, BASE_DIR / "alert_rules.json", run_date="2026-11-26", mock_fetch=True)
            self.assertEqual(s1["compiled_count"], 2)
            self.assertEqual(s1["blocked_count"], 2)
            self.assertTrue(s1["live_dashboard_ready"])

            day2_data = json.loads((BASE_DIR / "sample_laptops.json").read_text(encoding="utf-8"))
            day2_data[0]["net_price"] = 28900
            day2_path = Path(tmp) / "day2.json"
            day2_path.write_text(json.dumps(day2_data, ensure_ascii=False), encoding="utf-8")

            s2 = rdl.run_daily_pipeline(day2_path, work, BASE_DIR / "alert_rules.json", run_date="2026-11-28", mock_fetch=True)
            self.assertEqual(s2["diff_count"], 1)
            # Day 1 already sent STALE_LINK_BLOCKED, so within 3-day cooldown it is suppressed (1 suppressed, 2 new: TARGET_PRICE_HIT + NEW_ATL)
            self.assertEqual(s2["alert_count"], 2)
            self.assertEqual(s2["suppressed_alert_count"], 1)
            self.assertTrue((work / "latest" / "execution_summary.json").exists())

            live_dash = work / "latest" / "pilot_dashboard_live.html"
            self.assertTrue(live_dash.exists())
            live_html = live_dash.read_text(encoding="utf-8")
            m = re.search(r"window\.__INITIAL_DASHBOARD_DATA__ = (\{.*?\});</script>", live_html)
            self.assertIsNotNone(m)
            injected = json.loads(m.group(1))
            self.assertEqual(injected["bundle"]["summary"]["compiled_count"], 2)
            self.assertEqual(injected["alerts"]["alert_count"], 2)
            self.assertEqual(injected["alerts"]["suppressed_count"], 1)
            self.assertEqual(len(injected["trends"]["series"]), 4)

    def test_run_daily_local_direct_csv_input_strips_pcoin(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "daily_csv_run"
            summary = rdl.run_daily_pipeline(
                BASE_DIR / "laptops_template.csv",
                work,
                BASE_DIR / "alert_rules.json",
                run_date="2026-11-28",
                mock_fetch=True,
            )
            self.assertEqual(summary["compiled_count"], 2)
            self.assertEqual(summary["blocked_count"], 2)
            self.assertEqual(summary["csv_import"]["ignored_pcoin_total"], 4000)
            cards = json.loads((work / "latest" / "pilot_cards.json").read_text(encoding="utf-8"))["cards"]
            by_model = {c["model_code"]: c["net_price"] for c in cards}
            self.assertEqual(by_model["16IMH10"], 29900)
            self.assertEqual(by_model["16AKP10"], 31900)

    def test_channel_csv_importer_strips_pcoin_and_preserves_omnibook(self):
        records, stats = cci.convert_csv_to_laptop_records(BASE_DIR / "laptops_template.csv")
        self.assertEqual(stats["converted_count"], 4)
        self.assertEqual(stats["ignored_pcoin_rows"], 3)
        self.assertEqual(stats["ignored_pcoin_total"], 4000)
        by_model = {r["model_code"]: r for r in records}
        # 30900 - 500 - 500 = 29900 (1500 P-coins ignored!)
        self.assertEqual(by_model["16IMH10"]["net_price"], 29900)
        # 32900 - 1000 - 0 = 31900 (2000 mo-coins ignored!)
        self.assertEqual(by_model["16AKP10"]["net_price"], 31900)
        self.assertIn("OmniBook3_16", by_model)
        self.assertTrue(by_model["ThinkBook16G8"]["is_custom_upgrade"])

    def test_windows_ops_scripts_present(self):
        ps1 = (BASE_DIR / "setup_windows_scheduler.ps1").read_text(encoding="utf-8")
        bat = (BASE_DIR / "run_daily.bat").read_text(encoding="utf-8")
        self.assertIn("run_daily_local.py", ps1)
        self.assertIn("laptops_template.csv", ps1)
        self.assertIn("channel_csv_importer.py", bat)
        self.assertIn("index_live.html", bat)


    def test_price_anomaly_guard_blocks_typo_and_accessory_prices(self):
        for bad_price in (999, 199000):
            rec = ln.normalize_laptop_record({
                "model_code": "16IMH10",
                "mpn": "83JM001KTW",
                "cpu": "U5-225H",
                "ram_gb": 16,
                "ssd_tb": "1",
                "panel_gamut": "100sRGB",
                "channel": "PChome",
                "net_price": bad_price,
                "is_custom_upgrade": False,
                "warranty_months": 24,
                "tax_included": True,
                "status": "ACTIVE",
                "can_compile_card": True,
                "url": "https://24h.pchome.com.tw/prod/EXAMPLE-16IMH10",
            })
            ok, reasons = pcc.evaluate_gate(rec)
            self.assertFalse(ok)
            self.assertIn("PRICE_OUT_OF_SANE_RANGE", reasons)

    def test_alert_cooldown_suppresses_duplicates_and_unlocks_on_price_drop(self):
        payload_day1 = {
            "evaluated_at": "2026-11-28 09:00:00 +0800",
            "alert_count": 1,
            "alerts": [{
                "severity": "HIGH",
                "type": "TARGET_PRICE_HIT",
                "model_code": "16IMH10",
                "fingerprint": "FP_16IMH10",
                "net_price": 28900,
                "message": "hit 28900",
            }],
        }
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "alert_state.json"
            r1 = ad.apply_cooldown(payload_day1, state_path, cooldown_days=3, run_date="2026-11-28")
            self.assertEqual(r1["alert_count"], 1)
            self.assertEqual(r1["suppressed_count"], 0)

            # Next day same price -> suppressed
            r2 = ad.apply_cooldown(payload_day1, state_path, cooldown_days=3, run_date="2026-11-29")
            self.assertEqual(r2["alert_count"], 0)
            self.assertEqual(r2["suppressed_count"], 1)

            # Next day lower price -> immediately unlocked
            payload_drop = json.loads(json.dumps(payload_day1))
            payload_drop["alerts"][0]["net_price"] = 27900
            r3 = ad.apply_cooldown(payload_drop, state_path, cooldown_days=3, run_date="2026-11-29")
            self.assertEqual(r3["alert_count"], 1)
            self.assertEqual(r3["suppressed_count"], 0)

            # After cooldown expires (3 days later) -> unlocked again
            r4 = ad.apply_cooldown(payload_day1, state_path, cooldown_days=3, run_date="2026-12-01")
            self.assertEqual(r4["alert_count"], 1)

    def test_history_tracker_rolling_windows_and_gap_from_atl(self):
        base = json.loads((BASE_DIR / "sample_laptops.json").read_text(encoding="utf-8"))[0]
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "hist.jsonl"
            for d, price in [("2026-11-01", 28000), ("2026-11-25", 29000), ("2026-11-28", 29400)]:
                row = dict(base)
                row["net_price"] = price
                ht.append_snapshot(ledger, [ln.normalize_laptop_record(row)], run_date=d)
            trends = ht.compute_trends(ht.load_history(ledger))
            s = trends["series"][0]
            self.assertEqual(s["atl_net_price"], 28000)
            self.assertEqual(s["min_7d"], 29000)
            self.assertEqual(s["min_30d"], 28000)
            self.assertEqual(s["gap_from_atl"], 1400)
            self.assertEqual(s["gap_from_atl_pct"], 5.0)

    def test_run_daily_local_renders_zero_click_scorer_live_html(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "daily_scorer"
            summary = rdl.run_daily_pipeline(
                BASE_DIR / "laptops_template.csv",
                work,
                BASE_DIR / "alert_rules.json",
                run_date="2026-11-28",
                mock_fetch=True,
            )
            self.assertTrue(summary["live_scorer_ready"])
            scorer_live = work / "latest" / "scorer_live.html"
            self.assertTrue(scorer_live.exists())
            html_text = scorer_live.read_text(encoding="utf-8")
            m = re.search(r"window\.__INITIAL_SCORER_BUNDLE__ = (\{.*?\});</script>", html_text)
            self.assertIsNotNone(m)
            injected = json.loads(m.group(1))
            self.assertEqual(injected["summary"]["compiled_count"], 2)
            self.assertEqual(injected["summary"]["blocked_count"], 2)

    def test_run_daily_local_renders_zero_click_index_live_html(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "daily_idx"
            summary = rdl.run_daily_pipeline(
                BASE_DIR / "laptops_template.csv",
                work,
                BASE_DIR / "alert_rules.json",
                run_date="2026-11-28",
                mock_fetch=True,
            )
            self.assertTrue(summary["live_index_ready"])
            idx_live = work / "latest" / "index_live.html"
            self.assertTrue(idx_live.exists())
            html_text = idx_live.read_text(encoding="utf-8")
            m = re.search(r"window\.__INITIAL_INDEX_DATA__ = (\{.*?\});</script>", html_text)
            self.assertIsNotNone(m)
            injected = json.loads(m.group(1))
            self.assertTrue(injected["is_live"])
            self.assertEqual(injected["links"]["dashboard"], "pilot_dashboard_live.html")
            self.assertEqual(injected["links"]["scorer"], "scorer_live.html")

    def test_alert_dispatcher_webhook_formats_discord_and_telegram(self):
        payload = {"alert_count": 1, "alerts": [{"message": "[達標] 16IMH10"}]}
        digest = "筆電 #2 每日警示摘要\n- [達標] 16IMH10\n"
        gen = ad.build_webhook_body(payload, digest, "generic")
        self.assertIn("payload", gen)
        dc = ad.build_webhook_body(payload, digest, "discord")
        self.assertEqual(dc["content"], digest)
        tg = ad.build_webhook_body(payload, digest, "telegram", telegram_chat_id="-100123456")
        self.assertEqual(tg["chat_id"], "-100123456")
        self.assertEqual(tg["text"], digest)

    def test_shopee_and_coolpc_parsers_and_placeholder_guard(self):
        self.assertTrue(lpf.is_placeholder_url("https://24h.pchome.com.tw/prod/EXAMPLE-16IMH10"))
        self.assertFalse(lpf.is_placeholder_url("https://24h.pchome.com.tw/prod/DYAD5G-A900H1234"))

        sp_p, sp_src = lpf.parse_shopee_price_from_html('{"price": 2850000000}')
        self.assertEqual(sp_p, 28500)
        self.assertEqual(sp_src, "SHOPEE_EMBED_JSON")

        cp_p, cp_src = lpf.parse_coolpc_price_from_html("<div>HP OmniBook 3 16 含稅 $23,900</div>")
        self.assertEqual(cp_p, 23900)
        self.assertEqual(cp_src, "COOLPC_CURRENCY_REGEX")

        called = []
        def should_not_call(url: str):
            called.append(url)
            return 404, "", 0

        skipped = lpf.fetch_listing_price_live({
            "model_code": "16IMH10",
            "url": "https://24h.pchome.com.tw/prod/EXAMPLE-16IMH10",
            "net_price": 29900,
            "status": "ACTIVE",
        }, fetcher=should_not_call)
        self.assertEqual(called, [])
        self.assertEqual(skipped["fetch_reason"], "PLACEHOLDER_URL_SKIPPED")

    def test_run_daily_local_doctor_reports_readiness(self):
        rep_tpl = rdl.run_doctor(BASE_DIR / "laptops_template.csv", BASE_DIR / "alert_rules.json")
        self.assertEqual(rep_tpl["placeholder_url_count"], 4)
        self.assertFalse(rep_tpl["ready_for_live"])
        self.assertTrue(rep_tpl["rules_valid"])

        with tempfile.TemporaryDirectory() as tmp:
            real_json = Path(tmp) / "real.json"
            real_json.write_text(json.dumps([{
                "model_code": "16IMH10",
                "url": "https://24h.pchome.com.tw/prod/DYAD5G-A900H1234",
                "net_price": 29900,
            }], ensure_ascii=False), encoding="utf-8")
            rep_real = rdl.run_doctor(real_json, BASE_DIR / "alert_rules.json")
            self.assertEqual(rep_real["placeholder_url_count"], 0)
            self.assertTrue(rep_real["ready_for_live"])

    def test_scheduler_ps1_supports_webhook_format(self):
        ps1 = (BASE_DIR / "setup_windows_scheduler.ps1").read_text(encoding="utf-8")
        self.assertIn("WebhookFormat", ps1)
        self.assertIn("TelegramChatId", ps1)

if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TestLaptopNormalizerAndGate)
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
