#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
generate_handoff_manifest.py — 零脈絡交接包全庫完整性與 SHA-256 校驗清單產生器（v25）
- 零外部套件（Python 3 標準庫）
- 掃描整個專案目錄，排除暫存檔與自身輸出，逐檔計算位元組數與 SHA-256 雜湊
- 同時驗算全庫衛生：0 空白檔、所有 .py 語法編譯、所有 .json 解析、.ps1(BOM+CRLF)、.bat(無BOM+CRLF)
- 產出 UTF-8 JSON 與 Markdown 校驗表，並支援 --verify 與 --self-test。
"""
import argparse
import hashlib
import json
import py_compile
import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
EXCLUDE_PARTS = {"__pycache__", ".git", "dist_cloudflare", "dist_cloudflare_draft", "build_out", "health_out", "evidence_out"}
EXCLUDE_NAMES = {"00_全庫檔案清單與SHA256校驗表_v25.json", "00_全庫檔案清單與SHA256校驗表_v25.md"}


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def scan_repo(root: Path) -> dict:
    files = []
    hygiene_errors = []
    counts = {"py": 0, "json": 0, "ps1": 0, "bat": 0, "html": 0, "md": 0}

    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root)
        if any(part in EXCLUDE_PARTS for part in rel.parts) or p.name in EXCLUDE_NAMES or p.suffix == ".pyc":
            continue
        size = p.stat().st_size
        if size == 0:
            hygiene_errors.append(f"0-byte file: {rel.as_posix()}")

        ext = p.suffix.lower().lstrip(".")
        if ext in counts:
            counts[ext] += 1

        if ext == "py":
            try:
                py_compile.compile(str(p), doraise=True)
            except Exception as e:
                hygiene_errors.append(f"py_compile failed ({rel.as_posix()}): {e}")
        elif ext == "json":
            try:
                json.loads(p.read_text(encoding="utf-8"))
            except Exception as e:
                hygiene_errors.append(f"json parse failed ({rel.as_posix()}): {e}")
        elif ext == "ps1":
            b = p.read_bytes()
            if not b.startswith(b"\xef\xbb\xbf") or b"\r\n" not in b:
                hygiene_errors.append(f"ps1 encoding/CRLF violation: {rel.as_posix()}")
        elif ext == "bat":
            b = p.read_bytes()
            if b.startswith(b"\xef\xbb\xbf") or b"\r\n" not in b:
                hygiene_errors.append(f"bat encoding/CRLF violation: {rel.as_posix()}")

        files.append({
            "path": rel.as_posix(),
            "bytes": size,
            "sha256": sha256_file(p),
        })

    ts = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S %z")
    return {
        "schema_version": "1.0",
        "generated_at": ts,
        "root_name": root.name,
        "file_count": len(files),
        "total_bytes": sum(f["bytes"] for f in files),
        "type_counts": counts,
        "hygiene_ok": len(hygiene_errors) == 0,
        "hygiene_errors": hygiene_errors,
        "files": files,
    }


def verify_manifest(root: Path, manifest_path: Path) -> list:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    errors = []
    for entry in data.get("files", []):
        fp = root / entry["path"]
        if not fp.exists():
            errors.append(f"Missing file: {entry['path']}")
        elif sha256_file(fp) != entry["sha256"]:
            errors.append(f"SHA-256 mismatch: {entry['path']}")
    return errors


def write_manifest(root: Path, out_json: Path, out_md: Path) -> dict:
    rep = scan_repo(root)
    if not rep["hygiene_ok"]:
        raise RuntimeError(f"全庫衛生檢核未通過：{rep['hygiene_errors']}")
    out_json.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = [
        "# 00_全庫檔案清單與 SHA-256 校驗表（v25 零脈絡交接標準）",
        "",
        f"- 產出時間：`{rep['generated_at']}`",
        f"- 清點檔案總數：**{rep['file_count']} 檔**（合計 `{rep['total_bytes']:,}` bytes，0 個空白檔）",
        f"- 關鍵類型統計：`py={rep['type_counts']['py']}`｜`json={rep['type_counts']['json']}`｜`ps1={rep['type_counts']['ps1']}`｜`bat={rep['type_counts']['bat']}`｜`html={rep['type_counts']['html']}`｜`md={rep['type_counts']['md']}`",
        "- 衛生驗證：**PASS**（全數 `.py` 編譯通過、`.json` 解析通過、`.ps1` UTF-8 BOM+CRLF、`.bat` 無 BOM+CRLF）",
        "",
        "| 檔案路徑 | Bytes | SHA-256（前 16 碼） |",
        "|---|---:|---|",
    ]
    for f in rep["files"]:
        lines.append(f"| `{f['path']}` | {f['bytes']} | `{f['sha256'][:16]}` |")
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return rep


def run_self_test():
    with tempfile.TemporaryDirectory() as td:
        tp = Path(td)
        (tp / "a.py").write_text("x = 1\n", encoding="utf-8")
        (tp / "b.json").write_text('{"ok": true}\n', encoding="utf-8")
        (tp / "c.ps1").write_bytes(b"\xef\xbb\xbfWrite-Host 'ok'\r\n")
        (tp / "d.bat").write_bytes(b"@echo off\r\necho ok\r\n")
        oj, om = tp / "00_全庫檔案清單與SHA256校驗表_v25.json", tp / "00_全庫檔案清單與SHA256校驗表_v25.md"
        rep = write_manifest(tp, oj, om)
        assert rep["file_count"] == 4 and rep["hygiene_ok"]
        assert verify_manifest(tp, oj) == []
        (tp / "a.py").write_text("x = 2\n", encoding="utf-8")
        assert len(verify_manifest(tp, oj)) == 1
    print("GENERATE_HANDOFF_MANIFEST_SELF_TEST_PASSED")


def main():
    ap = argparse.ArgumentParser(description="全庫 SHA-256 交接校驗表產生與驗證工具（v25）")
    ap.add_argument("--root", default=str(ROOT_DIR), help="專案根目錄")
    ap.add_argument("--out-json", default=str(ROOT_DIR / "00_全庫檔案清單與SHA256校驗表_v25.json"))
    ap.add_argument("--out-md", default=str(ROOT_DIR / "00_全庫檔案清單與SHA256校驗表_v25.md"))
    ap.add_argument("--verify", action="store_true", help="驗證既有 JSON 清冊是否與現況檔案 100% 吻合")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        run_self_test()
        return
    if args.verify:
        errs = verify_manifest(Path(args.root), Path(args.out_json))
        if errs:
            for e in errs:
                print(f"FAIL: {e}")
            raise SystemExit(2)
        print("MANIFEST_VERIFY_OK")
        return
    rep = write_manifest(Path(args.root), Path(args.out_json), Path(args.out_md))
    print(f"MANIFEST_GENERATED: files={rep['file_count']} bytes={rep['total_bytes']} hygiene=OK")


if __name__ == "__main__":
    main()
