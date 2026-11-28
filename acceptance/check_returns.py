#!/usr/bin/env python3
"""同名不同機：Gemini 派工 9／8／10 回件驗收（v1.0，2026-11-28）

用法：
    python3 check_returns.py --input 02_派工9_輸入.csv --expected 預期值對照.csv \
        --d9 派工9回件.csv [--d8 派工8回件.csv] [--d10 派工10回件.csv] --out 輸出資料夾

做的事（對應 Claude 留存驗收清單 1、3、5、6、7）：
  - 結構檢查：表頭、欄數、25/25 編號、讀取方式五個允許值、觀察日期、禁用字、判斷字眼、網址是否與輸入表一致。
  - 產出 對照表.csv：每個編號一列，並排「預期值、11/25、11/28 Claude、Gemini 讀取方式與原文」，
    「分類」欄只預填機械可判的兩種（打不開／頁面未見此欄位），其餘留給 Claude 逐項比對，不自動判「相符」。
  - 產出 打不開清單.csv：交給使用者本機複核。
  - 派工 8：結果四個允許值；「查無」須有查詢條件（備註）。
  - 派工 10：列出含「Gen 2」「Type C」的原文列、以及備註含「頁面未標示型號對應」的列。
不修改任何輸入檔。結構有錯 → 結束碼 2。
"""
import argparse, csv, os, re, sys

READ_OK = {"整頁讀取", "部分讀取", "無法開啟", "需登入", "被擋"}
UNREAD = {"無法開啟", "需登入", "被擋"}
D8_RESULT = {"查無", "有近似", "有同名", "待確認"}
BANNED = ["誤植", "寫錯", "錯誤", "不實", "研判", "推測", "矛盾", "衝突", "駭客", "騙",
          "黑心", "推薦", "划算", "便宜", "陷阱"]
JUDGE = ["已複核", "已驗證", "不一致", "一致", "與預期"]
H9 = ["編號", "來源", "網址", "讀取方式", "觀察日期", "觀察時間", "欄位名稱",
      "頁面原文（逐字）", "原文所在位置", "備註（只寫待確認原因）"]
H8 = ["候選", "查詢項", "查詢對象", "結果", "查詢頁網址", "觀察日期", "讀取方式", "備註"]
H10 = ["項目", "查詢對象", "頁面／頁碼位置", "原文（逐字）", "網址", "觀察日期", "讀取方式", "備註"]
DATE_RE = re.compile(r"^(2026-\d{2}-\d{2}|2026/\d{1,2}/\d{1,2}|未測量)$")


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        raise SystemExit(f"錯誤：{path} 是空檔")
    return [c.strip() for c in rows[0]], rows[1:]


def norm_id(s):
    return s.strip().replace("–", "-").replace("－", "-").lower()


def check_table(name, path, header, problems, warns):
    head, body = read_csv(path)
    if head != header:
        problems.append(f"{name} 表頭不符：{head}")
    recs = []
    for n, r in enumerate(body, 2):
        if len(r) != len(header):
            problems.append(f"{name} 第 {n} 列欄數 {len(r)} ≠ {len(header)}")
            r = (r + [""] * len(header))[:len(header)]
        d = dict(zip(header, [c.strip() for c in r]))
        d["_line"] = n
        if "範例" in d[header[0]]:
            problems.append(f"{name} 第 {n} 列是範本範例列，未刪除")
            continue
        note = d[header[-1]]
        for k, v in d.items():
            if k.startswith("_") or k == header[-1]:
                continue
            hit = [w for w in BANNED if w in v]
            if hit and "此為頁面原文" not in note:
                problems.append(f"{name} 第 {n} 列「{k}」含禁用字 {hit}，備註未寫「此為頁面原文」")
        hit = [w for w in BANNED if w in note and w not in ("錯誤",)]
        if hit:
            warns.append(f"{name} 第 {n} 列備註含 {hit}（備註只能寫待確認原因）")
        for k in (header[-1], "欄位名稱", "原文所在位置", "結果"):
            v = d.get(k, "")
            jh = [w for w in JUDGE if w in v]
            if jh:
                problems.append(f"{name} 第 {n} 列「{k}」含判斷字眼 {jh}")
        rm = d.get("讀取方式", "")
        if rm not in READ_OK:
            problems.append(f"{name} 第 {n} 列讀取方式「{rm}」不在允許值")
        od = d.get("觀察日期", "")
        if not DATE_RE.match(od):
            problems.append(f"{name} 第 {n} 列觀察日期「{od}」格式不符（YYYY-MM-DD 或 未測量）")
        recs.append(d)
    return recs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--expected", required=True)
    ap.add_argument("--d9", required=True)
    ap.add_argument("--d8")
    ap.add_argument("--d10")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if os.path.exists(a.out):
        raise SystemExit(f"錯誤：輸出資料夾已存在，不覆蓋：{a.out}")

    problems, warns = [], []
    _, inp = read_csv(a.input)
    inp = [dict(zip(["編號", "來源", "網址", "擷取"], r)) for r in inp]
    ids = [norm_id(r["編號"]) for r in inp]
    url_of = {norm_id(r["編號"]): r["網址"].strip() for r in inp}
    eh, eb = read_csv(a.expected)
    exp = {norm_id(r[0]): dict(zip(eh, r)) for r in eb}

    d9 = check_table("派工9", a.d9, H9, problems, warns)
    by = {}
    for d in d9:
        k = norm_id(d["編號"])
        if k not in url_of:
            problems.append(f"派工9 第 {d['_line']} 列編號「{d['編號']}」不在輸入表")
            continue
        by.setdefault(k, []).append(d)
        if d["網址"] != url_of[k]:
            warns.append(f"派工9 {d['編號']} 第 {d['_line']} 列網址與輸入表不同（可能導向）：{d['網址']}")
        if d["讀取方式"] in UNREAD and d["欄位名稱"] != "（全部）":
            warns.append(f"派工9 {d['編號']} 讀取方式為「{d['讀取方式']}」但欄位名稱不是「（全部）」")
        if not d["頁面原文（逐字）"]:
            problems.append(f"派工9 {d['編號']} 第 {d['_line']} 列原文空白")
    missing = [i for i in ids if i not in by]
    print(f"派工9 編號覆蓋：{len(ids) - len(missing)}/{len(ids)}")
    if missing:
        problems.append("派工9 缺編號：" + "、".join(missing))

    os.makedirs(a.out)
    unread = []
    with open(os.path.join(a.out, "對照表.csv"), "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["編號", "來源", "檢查欄位", "預期值（11/25 紀錄）", "11/25 AI 預查", "11/28 Claude 預查",
                    "Gemini 讀取方式", "Gemini 觀察日期", "Gemini 原文（欄位：原文［位置］）",
                    "分類（相符／不符／頁面未見此欄位／打不開；Claude 逐項填）", "頁面已變動？"])
        for r in inp:
            k = norm_id(r["編號"])
            e = exp.get(k, {})
            rows = by.get(k, [])
            modes = sorted({x["讀取方式"] for x in rows})
            dates = sorted({x["觀察日期"] for x in rows})
            txt = "｜".join(f"{x['欄位名稱']}：{x['頁面原文（逐字）']}［{x['原文所在位置']}］" for x in rows)
            cls = ""
            if not rows or set(modes) <= UNREAD:
                cls = "打不開"
                unread.append([r["編號"], r["來源"], r["網址"], "、".join(modes) or "未回件"])
            elif all(x["頁面原文（逐字）"] == "頁面未見此欄位" for x in rows):
                cls = "頁面未見此欄位"
            w.writerow([r["編號"], r["來源"], e.get("檢查欄位", ""), e.get("預期值（11/25 紀錄）", ""),
                        e.get("11/25 AI 預查狀態", ""), e.get("11/28 Claude 預查狀態", ""),
                        "、".join(modes), "、".join(dates), txt, cls, ""])
    with open(os.path.join(a.out, "打不開清單.csv"), "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["編號", "來源", "網址", "Gemini 讀取方式"])
        w.writerows(unread)
    print(f"打不開（交使用者本機複核）：{len(unread)} 頁")

    if a.d8:
        d8 = check_table("派工8", a.d8, H8, problems, warns)
        for d in d8:
            if d["結果"] not in D8_RESULT:
                problems.append(f"派工8 第 {d['_line']} 列結果「{d['結果']}」不在允許值")
            if d["結果"] == "查無" and not d["備註"]:
                problems.append(f"派工8 第 {d['_line']} 列「查無」未寫查詢條件")
            if d["結果"] in ("有同名", "有近似") and not d["備註"]:
                problems.append(f"派工8 第 {d['_line']} 列「{d['結果']}」未逐筆列出")
        print(f"派工8：{len(d8)} 列；結果分布 " +
              "、".join(f"{v} {sum(d['結果'] == v for d in d8)}" for v in sorted(D8_RESULT)))
        if len(d8) < 5:
            problems.append(f"派工8 只有 {len(d8)} 列，派工單要 5 項")

    if a.d10:
        d10 = check_table("派工10", a.d10, H10, problems, warns)
        g2 = [d for d in d10 if re.search(r"Gen\s*2", d["原文（逐字）"], re.I)]
        tc = [d for d in d10 if re.search(r"Type[\s-]*C", d["原文（逐字）"], re.I)]
        nomap = [d for d in d10 if "頁面未標示型號對應" in d["備註"]]
        print(f"派工10：{len(d10)} 列；含 Gen 2：{len(g2)} 列；含 Type C：{len(tc)} 列；"
              f"備註「頁面未標示型號對應」：{len(nomap)} 列")
        for d in g2:
            print(f"  Gen 2 列（第 {d['_line']} 列）：{d['原文（逐字）'][:80]}")

    for x in warns:
        print("提醒：" + x)
    if problems:
        print("結構檢查未通過（寫補件單，不自行改交件）：\n- " + "\n- ".join(problems))
        sys.exit(2)
    print("結構檢查通過。對照表的「分類」欄由 Claude 逐項比對後填寫。")


if __name__ == "__main__":
    main()
