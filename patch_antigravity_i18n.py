#!/usr/bin/env python3
"""
Antigravity Desktop 官方多语言启用工具（Windows / 透明开源版）

原理透明说明：
1. 自动识别本机安装的 Antigravity 版本（直接读取 app.asar/package.json，无硬编码版本号），
   并从官方 language_server.exe 内嵌的 Web UI ZIP 资源包提取完整前端与官方语言包
   （2.42.0+ 内置 30 种语言，其中 zh-CN.json 共 7311 条官方文案）。
2. 自动适配不同版本的前端结构：
   - 2.42.0+（原生模式）：客户端已内置官方「设置 → 外观 → 语言」下拉框与免刷新热切换，
     本脚本仅采用多策略结构匹配解锁 enable-i18n 灰度开关，不注入任何自定义 UI；
   - <= 2.41.x（兼容模式）：解锁 i18n 加载器并在「设置 → 外观」中注入语言切换下拉框；
   - 若未来某版官方已移除 enable-i18n 限制并默认放开，脚本会自动提示无需再打补丁。
3. 仅修改 app.asar 中的 dist/languageServer.js（其余文件逐字节保留并重算 SHA256 integrity），
   在非 WSL 模式下且版本与前端目录一致时追加 `--web_bundle_path=<工作目录/web/<版本>>`。
4. 不修改 Antigravity.exe 和 language_server.exe，两个二进制文件的 Google 数字签名保持原样有效。
5. 原始 app.asar 自动备份到 %LOCALAPPDATA%\\antigravity-i18n\\backup\\，支持一键 SHA256 校验无痕还原。
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import locale
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple


PATCH_MARKER_LS = "AGY_I18N_PATCH_START"
PATCH_MARKER_MAIN = "__agyLanguageSettingRow"
PATCH_MARKER_NATIVE = "AGY_I18N_MAIN_PATCH"
ASAR_BLOCK_SIZE = 4 * 1024 * 1024  # 4 MiB, matching Electron asar spec
MAX_KEPT_BACKUPS = 3
UI_LANG = "en"


def _detect_default_cli_lang() -> str:
    try:
        if os.name == "nt":
            import ctypes
            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            # Primary language ID 0x04 = Chinese
            if (lang_id & 0x3FF) == 0x04:
                return "zh"
            return "en"
        loc = (locale.getlocale()[0] or "").lower()
        return "zh" if loc.startswith("zh") else "en"
    except Exception:
        return "en"


def _t(en: str, zh: str) -> str:
    return zh if UI_LANG == "zh" else en


class AlreadyOfficiallyEnabled(Exception):
    """Raised when the client no longer gates i18n behind enable-i18n."""


def _detect_install_dir_from_registry() -> Optional[Path]:
    if os.name != "nt":
        return None
    try:
        import winreg
    except ImportError:
        return None
    roots = [
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for hive, subkey in roots:
        try:
            with winreg.OpenKey(hive, subkey) as key:
                idx = 0
                while True:
                    try:
                        child_name = winreg.EnumKey(key, idx)
                        idx += 1
                    except OSError:
                        break
                    try:
                        with winreg.OpenKey(key, child_name) as item:
                            display_name = ""
                            try:
                                display_name = str(winreg.QueryValueEx(item, "DisplayName")[0])
                            except OSError:
                                continue
                            if "antigravity" not in display_name.lower() or "ide" in display_name.lower():
                                continue
                            for val_name in ("InstallLocation", "DisplayIcon"):
                                try:
                                    raw_val = str(winreg.QueryValueEx(item, val_name)[0]).strip().strip('"')
                                    if not raw_val:
                                        continue
                                    cand = Path(raw_val.split(",")[0])
                                    if cand.is_file():
                                        cand = cand.parent
                                    if (cand / "resources" / "app.asar").exists() and (
                                        cand / "resources" / "bin" / "language_server.exe"
                                    ).exists():
                                        return cand
                                except OSError:
                                    continue
                    except OSError:
                        continue
        except OSError:
            continue
    return None


def default_install_dir() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        Path(local_app_data) / "Programs" / "antigravity",
        Path(os.environ.get("PROGRAMFILES", "")) / "Antigravity",
        Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Antigravity",
    ]
    for cand in candidates:
        if (cand / "resources" / "app.asar").exists() and (
            cand / "resources" / "bin" / "language_server.exe"
        ).exists():
            return cand
    reg_dir = _detect_install_dir_from_registry()
    if reg_dir is not None:
        return reg_dir
    return candidates[0]


def default_work_dir() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA", "")
    return Path(local_app_data) / "antigravity-i18n"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def calc_asar_integrity(data: bytes) -> Dict[str, object]:
    blocks = []
    if not data:
        blocks.append(sha256_bytes(b""))
    else:
        for i in range(0, len(data), ASAR_BLOCK_SIZE):
            blocks.append(sha256_bytes(data[i : i + ASAR_BLOCK_SIZE]))
    return {
        "algorithm": "SHA256",
        "hash": sha256_bytes(data),
        "blockSize": ASAR_BLOCK_SIZE,
        "blocks": blocks,
    }


def check_antigravity_running() -> List[str]:
    """Return list of running Antigravity process names on Windows (encoding-safe CSV match)."""
    if os.name != "nt":
        return []
    running = []
    for exe in ("Antigravity.exe", "language_server.exe"):
        try:
            proc = subprocess.run(
                ["tasklist", "/FI", f"IMAGENAME eq {exe}", "/FO", "CSV", "/NH"],
                capture_output=True,
                timeout=5,
            )
            needle = f'"{exe}"'.lower().encode("ascii")
            if needle in (proc.stdout or b"").lower():
                running.append(exe)
        except Exception:
            pass
    return running


# ---------------------------------------------------------------------------
# JS scanning helpers (string-aware balanced delimiter matching)
# ---------------------------------------------------------------------------

def find_matching_delimiter(src: str, open_idx: int, open_ch: str, close_ch: str) -> int:
    """Find matching close_ch for open_ch at open_idx, skipping JS strings/templates."""
    assert src[open_idx] == open_ch, f"Expected {open_ch!r} at {open_idx}"
    depth = 0
    i = open_idx
    n = len(src)
    in_str: Optional[str] = None
    while i < n:
        ch = src[i]
        if in_str is not None:
            if ch == "\\":
                i += 2
                continue
            if ch == in_str:
                in_str = None
        else:
            if ch in ("'", '"', "`"):
                in_str = ch
            elif ch == open_ch:
                depth += 1
            elif ch == close_ch:
                depth -= 1
                if depth == 0:
                    return i
        i += 1
    raise ValueError(f"Unmatched delimiter {open_ch!r} starting at index {open_idx}")


# ---------------------------------------------------------------------------
# Embedded Web UI ZIP extraction from language_server.exe
# ---------------------------------------------------------------------------

def extract_embedded_web_zip(ls_path: Path) -> bytes:
    """
    Locate and extract the embedded Web UI ZIP payload inside language_server.exe.
    Iterates candidate marker & EOCD offsets to avoid false positives from string tables
    or random compressed bytes matching PK\\x05\\x06.
    """
    data = ls_path.read_bytes()
    data_len = len(data)
    zh_marker = b"i18n/zh-CN.json"
    max_eocd_window = 64 * 1024 * 1024  # 64 MiB upper bound for web bundle

    search_from = 0
    seen_ranges = set()
    while True:
        zh_pos = data.find(zh_marker, search_from)
        if zh_pos == -1:
            break
        search_from = zh_pos + len(zh_marker)

        eocd_search = zh_pos
        eocd_limit = min(data_len, zh_pos + max_eocd_window)
        while True:
            eocd_pos = data.find(b"PK\x05\x06", eocd_search, eocd_limit)
            if eocd_pos == -1 or eocd_pos + 22 > data_len:
                break
            eocd_search = eocd_pos + 4

            _, _, _, _, _entries, cd_size, cd_offset, comment_len = struct.unpack(
                "<IHHHHIIH", data[eocd_pos : eocd_pos + 22]
            )
            cd_start = eocd_pos - cd_size
            zip_start = cd_start - cd_offset
            zip_end = eocd_pos + 22 + comment_len
            if not (0 <= zip_start < cd_start < eocd_pos and zip_end <= data_len):
                continue
            if data[cd_start : cd_start + 4] != b"PK\x01\x02":
                continue
            if data[zip_start : zip_start + 4] != b"PK\x03\x04":
                continue
            if (zip_start, zip_end) in seen_ranges:
                continue
            seen_ranges.add((zip_start, zip_end))

            zip_bytes = data[zip_start:zip_end]
            try:
                with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
                    names = set(zf.namelist())
                    if "main.js" in names and "i18n/zh-CN.json" in names:
                        return zip_bytes
            except zipfile.BadZipFile:
                continue

    raise RuntimeError("未在 language_server.exe 中找到有效的官方内置 Web UI 资源包（含 main.js 与 i18n/zh-CN.json）。")


def safe_extract_zip(zf: zipfile.ZipFile, dest_dir: Path) -> None:
    """Safely extract all ZIP members while blocking path traversal (Zip Slip)."""
    dest_root = dest_dir.resolve()
    for member in zf.infolist():
        name = member.filename
        if name.startswith(("/", "\\")) or ".." in Path(name).parts:
            raise RuntimeError(f"检测到非法 ZIP 成员路径: {name}")
        target = (dest_root / name).resolve()
        try:
            target.relative_to(dest_root)
        except ValueError:
            raise RuntimeError(f"检测到 ZIP 路径穿越风险: {name}")
    zf.extractall(dest_dir)


# ---------------------------------------------------------------------------
# Patching frontend main.js (i18n enable + Settings -> Appearance language UI)
# ---------------------------------------------------------------------------

def _find_enclosing_i18n_gate_functions(main_js: str) -> List[Tuple[int, int, str, str, str]]:
    """
    Find functions whose balanced '{...}' body genuinely encloses '"enable-i18n"'
    (excluding customFlag:"enable-i18n" inside runtimeGating). This prevents any
    cross-function regex false matches.
    Returns deduplicated tuples: (fn_start, close_brace, kind, decl, fn_name).
    """
    header_pats = [
        ("async-fn", re.compile(r'async\s+function\s+(?P<fn>[A-Za-z0-9_$]+)\s*\([^)]*\)\s*\{')),
        ("arrow-fn", re.compile(r'(?P<decl>\b(?:var|let|const)\s+)(?P<fn>[A-Za-z0-9_$]+)\s*=\s*async\s*\([^)]*\)\s*=>\s*\{')),
    ]
    found: Dict[Tuple[int, int], Tuple[int, int, str, str, str]] = {}

    for m_flag in re.finditer(r'"enable-i18n"', main_js):
        pos = m_flag.start()
        # Skip runtimeGating customFlag:"enable-i18n"
        before_short = main_js[max(0, pos - 24) : pos]
        if re.search(r'customFlag\s*:\s*$', before_short):
            continue

        win_start = max(0, pos - 1600)
        window = main_js[win_start:pos]
        # Prefer the innermost enclosing function whose balanced brace covers `pos`
        best_for_pos: Optional[Tuple[int, int, str, str, str]] = None
        for kind, pat in header_pats:
            for hm in pat.finditer(window):
                abs_start = win_start + hm.start()
                open_brace = win_start + hm.end() - 1
                try:
                    close_brace = find_matching_delimiter(main_js, open_brace, "{", "}")
                except ValueError:
                    continue
                if open_brace < pos < close_brace:
                    decl = hm.group("decl") if kind == "arrow-fn" else ""
                    cand = (abs_start, close_brace, kind, decl, hm.group("fn"))
                    if best_for_pos is None or (close_brace - abs_start) < (best_for_pos[1] - best_for_pos[0]):
                        best_for_pos = cand
        if best_for_pos is not None:
            found[(best_for_pos[0], best_for_pos[1])] = best_for_pos

    return list(found.values())


def patch_web_main_js_native_242(main_js: str) -> Tuple[str, Dict[str, str]]:
    """
    For Antigravity 2.42.0+ (which already includes Google's official multi-language i18n
    engine + official Settings -> Appearance -> Language UI + zero-reload live switching):
    Unlock the official 'enable-i18n' feature gates with balanced-scope matching
    so future minor/major updates keep working without cross-function false matches.
    """
    gate1_desc = ""
    enclosing_fns = _find_enclosing_i18n_gate_functions(main_js)

    if len(enclosing_fns) == 1:
        fn_start, close_brace, kind, decl, fn_name = enclosing_fns[0]
        # CRITICAL: Keep returning a Promise (async / Promise.resolve(!0))!
        # Antigravity 2.43.0+ calls `.then(...)` directly on the return value of this function;
        # returning a raw boolean throws `TypeError: fa.then is not a function` and breaks app startup.
        if kind == "async-fn":
            rep = f"async function {fn_name}(){{/* {PATCH_MARKER_NATIVE} */return!0}}"
        else:
            rep = f"{decl}{fn_name}=()=>/* {PATCH_MARKER_NATIVE} */Promise.resolve(!0)"
        main_js = main_js[:fn_start] + rep + main_js[close_brace + 1 :]
        gate1_desc = f"{fn_name} ({kind})"
    else:
        # Fallback: inline enabled: fn(x, "enable-i18n")
        gate1d_pat = re.compile(r'(enabled\s*:\s*)[A-Za-z0-9_$]+\s*\([^,)]+,\s*"enable-i18n"\s*\)')
        m1d = list(gate1d_pat.finditer(main_js))
        if len(m1d) == 1:
            m = m1d[0]
            main_js = main_js[: m.start()] + f"{m.group(1)}(/* {PATCH_MARKER_NATIVE} */!0)" + main_js[m.end() :]
            gate1_desc = "inline-enabled"
        else:
            raise RuntimeError(
                f"无法唯一定位 enable-i18n 启动开关函数（函数匹配数={len(enclosing_fns)}, 内联匹配数={len(m1d)}）。"
            )

    # Gate 2: Patch reactive experiment watcher (2.43.0+ V6e) so runtime flag polling
    # does not flip i18n back to false after the initial Promise.resolve(true).
    # In 2.43.0+: function V6e(a,b,c,d,f){ var g=a.getExperimentEnabledProvider("enable-i18n") ... return ()=>{...} }
    gate2_watcher_status = "not-present"
    watcher_pat = re.compile(
        r'function\s+(?P<fn>[A-Za-z0-9_$]+)\s*\([^)]*\)\s*\{\s*'
        r'(?:var|let|const)\s+[A-Za-z0-9_$]+\s*=\s*[A-Za-z0-9_$]+\.getExperimentEnabledProvider\(\s*"enable-i18n"\s*\)'
    )
    w_matches = list(watcher_pat.finditer(main_js))
    if len(w_matches) == 1:
        wm = w_matches[0]
        w_fn = wm.group("fn")
        w_open = main_js.index("{", main_js.index(")", wm.start()))
        w_close = find_matching_delimiter(main_js, w_open, "{", "}")
        # Keep returning a no-op unsubscribe function `()=>{}` since caller invokes `oa()` on dispose.
        main_js = main_js[: wm.start()] + f"function {w_fn}(){{return()=>{{}}}}" + main_js[w_close + 1 :]
        gate2_watcher_status = f"{w_fn} (disabled)"
    elif len(w_matches) > 1:
        raise RuntimeError(f"检测到多处 enable-i18n 实验监听函数（数量: {len(w_matches)}）。")

    # Gate 3: Strip customFlag:"enable-i18n" inside i18n runtimeGating regardless of property position
    gate2_status = "not-present"
    i18n_block_pat = re.compile(r'\bi18n\s*:\s*\{[\s\S]{0,600}?customFlag\s*:\s*"enable-i18n"')
    g2_blocks = list(i18n_block_pat.finditer(main_js))
    if len(g2_blocks) == 1:
        bm = g2_blocks[0]
        flag_pos = main_js.index("customFlag", bm.start())
        rg_open = main_js.rfind("{", bm.start(), flag_pos)
        rg_close = find_matching_delimiter(main_js, rg_open, "{", "}")
        rg_inner = main_js[rg_open + 1 : rg_close]
        new_inner, n_sub = re.subn(r',\s*customFlag\s*:\s*"enable-i18n"', "", rg_inner)
        if n_sub == 0:
            new_inner, n_sub = re.subn(r'customFlag\s*:\s*"enable-i18n"\s*,?', "", rg_inner)
        if n_sub > 0:
            main_js = main_js[: rg_open + 1] + new_inner + main_js[rg_close:]
            gate2_status = "unlocked"
    elif len(g2_blocks) > 1:
        raise RuntimeError(f"检测到多处 i18n runtimeGating customFlag:'enable-i18n'（数量: {len(g2_blocks)}）。")

    return main_js, {
        "mode": "native-2.42+",
        "i18n_fn": gate1_desc,
        "watcher": gate2_watcher_status,
        "runtime_gating": gate2_status,
    }


def patch_web_main_js(main_js: str) -> Tuple[str, Dict[str, str]]:
    """
    Auto-select patching strategy dynamically based on actual frontend structure (no hardcoded versions):
      - If 'enable-i18n' no longer exists: official i18n is already open by default.
      - If official language UI ('appearance-language' or 'agy.locale') exists: unlock the official gates cleanly.
      - Otherwise (legacy <= 2.41.x): unlock i18n loader + inject Settings -> Appearance language UI.
    """
    if PATCH_MARKER_MAIN in main_js or PATCH_MARKER_NATIVE in main_js:
        raise RuntimeError("main.js 已包含补丁标记，请基于原始未修改的资源包重新打补丁。")

    if '"enable-i18n"' not in main_js:
        raise AlreadyOfficiallyEnabled("当前版本的前端代码中已无 enable-i18n 开关限制，官方可能已默认开放多语言。")

    if 'id:"appearance-language"' in main_js or '"agy.locale"' in main_js:
        return patch_web_main_js_native_242(main_js)

    # ---- Legacy (<= 2.41.x) 1. Locate & patch i18n initializer function (dRe) ----
    # Note: Closure/esbuild wraps minified lines at ~500 chars with '\n', so allow \s* around token boundaries.
    dre_pat = re.compile(
        r'function\s+(?P<fn>[A-Za-z0-9_$]+)\s*\(a=\{\}\)\s*\{'
        r'\s*var\s+b=a\.targetGlobal\?\?\s*\(typeof\s+window!=="undefined"\?window:globalThis\)\s*,'
        r'\s*c=a\.enabled\?\?!1\s*,\s*d=a\.mainScriptSrc\s*,\s*f=a\.locationHref\s*,'
        r'\s*g=(?P<resolve>[A-Za-z0-9_$]+)\(a\s*,\s*a\.supportedLocales\?\?(?P<locales>[A-Za-z0-9_$]+)\)\s*,'
        r'\s*h=c===!0\?g:"en"\s*,'
        r'\s*k=a\.documentElement!==void\s+0\?a\.documentElement:typeof\s+document!=="undefined"\?document\.documentElement:null\s*;'
        r'\s*(?P<dom>[A-Za-z0-9_$]+)\(k\s*,\s*h\)\s*;\s*var\s+l=h\s*,\s*m=\{\}\s*;'
        r'\s*b=b\.chrome\?\?\(b\.chrome=\{\}\)\s*;'
        r'\s*b\.i18n=\{\.\.\.\(b\.i18n\?\?\{\}\)\s*,\s*getUILanguage:\(\)=>l\s*,\s*getMessage:\(t\s*,\s*u\s*,\s*v\)=>(?P<fmt>[A-Za-z0-9_$]+)\(m\[t\]\s*,\s*u\s*,\s*v\)\}\s*;'
        r'\s*var\s+n=a\.fetchFn\?\?\(typeof\s+fetch==="function"\?fetch\.bind\(globalThis\):void\s+0\)\s*,'
        r'\s*p=a\.catalogFetchTimeoutMs\?\?\s*3E3\s*,'
        r'\s*q=(?P<url>[A-Za-z0-9_$]+)\("en"\s*,\s*d\s*,\s*f\)\s*,'
        r'\s*r=!n\|\|c!==!1&&g!=="en"\?void\s+0:(?P<fetch>[A-Za-z0-9_$]+)\(q\s*,\s*"en"\s*,\s*n\s*,\s*p\)\s*;'
    )
    dre_matches = list(dre_pat.finditer(main_js))
    if len(dre_matches) != 1:
        raise RuntimeError(f"无法唯一定位 i18n 初始化函数（匹配数量: {len(dre_matches)}）。")
    dm = dre_matches[0]
    fn_name = dm.group("fn")
    resolve_fn = dm.group("resolve")
    locales_var = dm.group("locales")
    dom_fn = dm.group("dom")
    fmt_fn = dm.group("fmt")
    url_fn = dm.group("url")
    fetch_fn = dm.group("fetch")

    # Jump past "(a={}){" to locate the function body's opening '{' (not the default param '{}')
    dre_param_close = main_js.index(")", dm.start())
    dre_open_brace = main_js.index("{", dre_param_close)
    dre_close_brace = find_matching_delimiter(main_js, dre_open_brace, "{", "}")

    patched_dre = (
        f'function {fn_name}(a={{}}){{'
        f'var b=a.targetGlobal??(typeof window!=="undefined"?window:globalThis),'
        f'd=a.mainScriptSrc,f=a.locationHref,'
        f'S=a.supportedLocales??{locales_var},'
        f'g={resolve_fn}(a,S),'
        f'k=a.documentElement!==void 0?a.documentElement:typeof document!=="undefined"?document.documentElement:null;'
        f'if(a.enabled&&typeof a.enabled.catch==="function")a.enabled.catch(()=>{{}});'
        f'{dom_fn}(k,g);var l=g,m={{}};'
        f'b=b.chrome??(b.chrome={{}});'
        f'b.i18n={{...(b.i18n??{{}}),getUILanguage:()=>l,getMessage:(t,u,v)=>{fmt_fn}(m[t],u,v)}};'
        f'var n=a.fetchFn??(typeof fetch==="function"?fetch.bind(globalThis):void 0),'
        f'p=a.catalogFetchTimeoutMs??3E3,'
        f'q={url_fn}("en",d,f);'
        f'return{{get locale(){{return l}},ready:(async()=>{{'
        f'try{{'
        f'var saved="auto";'
        f'try{{'
        f'var ns=globalThis.nativeStorage;'
        f'if(ns&&typeof ns.getItems==="function"){{'
        f'var items=await Promise.race([ns.getItems(),new Promise(r=>setTimeout(()=>r(null),1500))]);'
        f'if(items&&typeof items["agy.ui.locale"]==="string"&&items["agy.ui.locale"])saved=items["agy.ui.locale"];'
        f'}}'
        f'if(saved==="auto"){{'
        f'var lsVal=globalThis.localStorage?.getItem?.("agy.ui.locale");'
        f'if(typeof lsVal==="string"&&lsVal)saved=lsVal;'
        f'}}'
        f'}}catch{{}}'
        f'globalThis.__AGY_SAVED_LOCALE__=saved;'
        f'var target=saved&&saved!=="auto"&&Array.isArray(S)&&S.includes(saved)?saved:g;'
        f'l=target;{dom_fn}(k,l);'
        f'if(!n)return l;'
        f'if(l==="en"){{var r0=await {fetch_fn}(q,"en",n,p);if(r0&&r0.catalog!==null)m=r0.catalog;return l;}}'
        f'var u1={url_fn}(l,d,f),r1=await {fetch_fn}(u1,l,n,p);'
        f'if(r1&&r1.catalog!==null){{m=r1.catalog;return l;}}'
        f'var r2=await {fetch_fn}(q,"en",n,p);if(r2&&r2.catalog!==null)m=r2.catalog;'
        f'l="en";{dom_fn}(k,"en");return l;'
        f'}}catch(err){{console.warn("[agy-i18n] init fallback:",err);return l;}}'
        f'}})()}}'
        f'}}'
    )

    main_js = main_js[: dm.start()] + patched_dre + main_js[dre_close_brace + 1 :]

    # ---- 2. Dynamically locate xU (Select), cU (SettingRow), and React namespace H ----
    xu_pat = re.compile(
        r'var\s+(?P<xU>[A-Za-z0-9_$]+)=\(\{\s*value:[A-Za-z0-9_$]+\s*,\s*options:[A-Za-z0-9_$]+\s*,'
        r'\s*displayResolver:[A-Za-z0-9_$]+\s*,\s*valueResolver:'
    )
    xu_matches = list(xu_pat.finditer(main_js))
    if len(xu_matches) != 1:
        raise RuntimeError(f"无法唯一定位下拉组件 xU（匹配数量: {len(xu_matches)}）。")
    xU_name = xu_matches[0].group("xU")

    yu_pat = re.compile(
        r'var\s+(?P<yU>[A-Za-z0-9_$]+)=\(\{\s*label:[A-Za-z0-9_$]+\s*,\s*description:[A-Za-z0-9_$]+\s*,'
        r'\s*value:[A-Za-z0-9_$]+\s*,\s*options:[A-Za-z0-9_$]+\s*,\s*displayResolver:[A-Za-z0-9_$]+\s*,'
        r'\s*onSelect:[A-Za-z0-9_$]+[\s\S]{0,700}?return\s+(?P<H>[A-Za-z0-9_$]+)\.createElement\(\s*(?P<cU>[A-Za-z0-9_$]+)\s*,\s*\{\s*label:'
    )
    yu_matches = list(yu_pat.finditer(main_js))
    if len(yu_matches) != 1:
        raise RuntimeError(f"无法唯一定位设置行组件 cU/yU（匹配数量: {len(yu_matches)}）。")
    ym = yu_matches[0]
    cU_name = ym.group("cU")
    H_name = ym.group("H")

    # Find the exact end of yU's arrow function so we can define __agyLanguageSettingRow right after it
    yu_arrow_brace = main_js.index("{", ym.start() + main_js[ym.start() : ym.end()].index("=>{"))
    yu_close_brace = find_matching_delimiter(main_js, yu_arrow_brace, "{", "}")
    # Include trailing semicolon if present
    yu_insert_pos = yu_close_brace + 1
    if yu_insert_pos < len(main_js) and main_js[yu_insert_pos] == ";":
        yu_insert_pos += 1

    lang_component_js = (
        f'var __AGY_I18N_TEXT__={{'
        f'"zh-CN":{{label:"界面语言",desc:"选择界面显示语言（切换后将自动刷新界面）",auto:"跟随系统"}},'
        f'"zh-TW":{{label:"介面語言",desc:"選擇介面顯示語言（切換後將自動重新整理介面）",auto:"跟隨系統"}},'
        f'"ja":{{label:"表示言語",desc:"インターフェースの表示言語を選択します（変更後に自動再読み込み）",auto:"システムに合わせる"}},'
        f'"ko":{{label:"표시 언어",desc:"인터페이스 표시 언어를 선택합니다 (변경 시 자동 새로고침)",auto:"시스템 설정 따름"}},'
        f'"fr":{{label:"Langue d\'affichage",desc:"Choisir la langue de l\'interface (rechargement automatique)",auto:"Par défaut du système"}},'
        f'"de":{{label:"Anzeigesprache",desc:"Sprache der Benutzeroberfläche wählen (lädt automatisch neu)",auto:"Systemstandard"}},'
        f'"es":{{label:"Idioma de visualización",desc:"Elige el idioma de la interfaz (se recarga automáticamente)",auto:"Predeterminado del sistema"}},'
        f'"it":{{label:"Lingua di visualizzazione",desc:"Scegli la lingua dell\'interfaccia (ricarica automaticamente)",auto:"Predefinita di sistema"}},'
        f'"pt-BR":{{label:"Idioma de exibição",desc:"Escolha o idioma da interface (recarrega automaticamente)",auto:"Padrão do sistema"}},'
        f'"ru":{{label:"Язык интерфейса",desc:"Выберите язык интерфейса (автоматическая перезагрузка)",auto:"Как в системе"}},'
        f'"vi":{{label:"Ngôn ngữ hiển thị",desc:"Chọn ngôn ngữ giao diện (tự động tải lại)",auto:"Mặc định hệ thống"}},'
        f'"th":{{label:"ภาษาที่แสดง",desc:"เลือกภาษาของอินเทอร์เฟซ (โหลดหน้าใหม่อัตโนมัติ)",auto:"ค่าเริ่มต้นของระบบ"}},'
        f'"id":{{label:"Bahasa tampilan",desc:"Pilih bahasa antarmuka (muat ulang otomatis)",auto:"Default sistem"}},'
        f'"tr":{{label:"Görüntüleme dili",desc:"Arayüz dilini seçin (otomatik yeniden yüklenir)",auto:"Sistem varsayılanı"}},'
        f'"en":{{label:"Display language",desc:"Choose the interface display language (reloads the UI)",auto:"System default"}}'
        f'}};'
        f'globalThis.__AGY_I18N_LABEL__=function(){{'
        f'var c=(typeof chrome!=="undefined"&&chrome.i18n?.getUILanguage?.())||"en";'
        f'return(__AGY_I18N_TEXT__[c]||__AGY_I18N_TEXT__.en).label;'
        f'}};'
        f'function {PATCH_MARKER_MAIN}(){{'
        f'var LOCALE_KEY="agy.ui.locale";'
        f'var curUi=(typeof chrome!=="undefined"&&chrome.i18n?.getUILanguage?.())||"en";'
        f'var t=__AGY_I18N_TEXT__[curUi]||__AGY_I18N_TEXT__.en;'
        f'var NAMES={{'
        f'"auto":t.auto,"zh-CN":"简体中文","zh-TW":"繁體中文","en":"English",'
        f'"ja":"日本語","ko":"한국어","fr":"Français","de":"Deutsch",'
        f'"es":"Español","it":"Italiano","pt-BR":"Português (Brasil)",'
        f'"ru":"Русский","vi":"Tiếng Việt","th":"ไทย","id":"Bahasa Indonesia","tr":"Türkçe"'
        f'}};'
        f'var OPTIONS=Object.keys(NAMES);'
        f'var initVal=OPTIONS.includes(globalThis.__AGY_SAVED_LOCALE__)?globalThis.__AGY_SAVED_LOCALE__:"auto";'
        f'var [val,setVal]=(0,{H_name}.useState)(initVal);'
        f'var resolveLabel=(0,{H_name}.useCallback)(function(code){{return NAMES[code]||code;}},[curUi]);'
        f'var onSelect=(0,{H_name}.useCallback)(async function(next){{'
        f'if(!next||next===val)return;'
        f'setVal(next);globalThis.__AGY_SAVED_LOCALE__=next;'
        f'try{{if(globalThis.nativeStorage?.updateItems)await globalThis.nativeStorage.updateItems({{[LOCALE_KEY]:next}});}}catch{{}}'
        f'try{{globalThis.localStorage?.setItem?.(LOCALE_KEY,next);}}catch{{}}'
        f'try{{window.location.reload();}}catch{{}}'
        f'}},[val]);'
        f'var lid="agy-appearance-language-label",did="agy-appearance-language-desc";'
        f'return {H_name}.createElement("div",{{id:"appearance-language"}},'
        f'{H_name}.createElement({cU_name},{{'
        f'label:t.label,description:t.desc,labelId:lid,descriptionId:did,alignItems:"center",'
        f'rightElement:{H_name}.createElement({xU_name},{{'
        f'value:resolveLabel(val),options:OPTIONS,displayResolver:resolveLabel,onSelect:onSelect,'
        f'wide:!0,scrollable:!0,nativeOnMobile:!0,ariaLabelledBy:lid,ariaDescribedBy:did'
        f'}})'
        f'}}));'
        f'}};'
        f'class __agyLangBoundary extends {H_name}.Component{{'
        f'constructor(p){{super(p);this.state={{err:!1}};}}'
        f'static getDerivedStateFromError(){{return{{err:!0}};}}'
        f'componentDidCatch(){{}}'
        f'render(){{return this.state.err?null:this.props.children;}}'
        f'}}'
        f'function __agyLangSafeRow(){{'
        f'return {H_name}.createElement(__agyLangBoundary,null,{H_name}.createElement({PATCH_MARKER_MAIN},null));'
        f'}};'
    )

    main_js = main_js[:yu_insert_pos] + lang_component_js + main_js[yu_insert_pos:]

    # ---- 3. Insert <__agyLanguageSettingRow /> inside Settings -> Appearance ----
    font_size_el_pat = re.compile(
        rf'{re.escape(H_name)}\.createElement\(\s*"div"\s*,\s*\{{\s*ref:[A-Za-z0-9_$]+\s*,\s*id:"appearance-font-size"\s*\}}\s*,'
    )
    fs_matches = list(font_size_el_pat.finditer(main_js))
    if len(fs_matches) != 1:
        raise RuntimeError(f"无法唯一定位外观设置中的 appearance-font-size 节点（匹配数量: {len(fs_matches)}）。")
    fs_start = fs_matches[0].start()
    fs_open_paren = main_js.index("(", fs_start)
    fs_close_paren = find_matching_delimiter(main_js, fs_open_paren, "(", ")")

    # Insert ErrorBoundary-wrapped row right after appearance-font-size (at top level of bU children)
    insert_row = f',{H_name}.createElement(__agyLangSafeRow,null)'
    main_js = main_js[: fs_close_paren + 1] + insert_row + main_js[fs_close_paren + 1 :]

    # ---- 4. Register in Settings Search Index (Wyc) ----
    idx_pat = re.compile(
        r'(\{\s*id:"appearance-font-size"\s*,\s*screen:"Appearance"\s*,\s*section:(?P<sec>[A-Za-z0-9_$]+)\s*,)'
    )
    idx_matches = list(idx_pat.finditer(main_js))
    if len(idx_matches) != 1:
        raise RuntimeError(f"无法唯一定位设置搜索索引项 appearance-font-size（匹配数量: {len(idx_matches)}）。")
    sec_name = idx_matches[0].group("sec")
    search_entry = (
        f'{{id:"appearance-language",screen:"Appearance",section:{sec_name},'
        f'label:()=>globalThis.__AGY_I18N_LABEL__?.()||"Display language",'
        f'keywords:["language","locale","i18n","chinese","english","语言","中文","简体中文","繁体中文","英文","日语","韩语","多语言"],'
        f'isVisible:a=>a.hasThemeCustomizer}},'
    )
    main_js = (
        main_js[: idx_matches[0].start()]
        + search_entry
        + main_js[idx_matches[0].start() :]
    )

    info = {
        "mode": "legacy-2.41",
        "i18n_fn": fn_name,
        "select_component": xU_name,
        "row_component": cU_name,
        "react_ns": H_name,
        "section_fn": sec_name,
    }
    return main_js, info


# ---------------------------------------------------------------------------
# Pure-Python ASAR reader & surgical repacker (zero external dependencies)
# ---------------------------------------------------------------------------

def read_asar(asar_path: Path) -> Tuple[dict, bytes, int]:
    """Read ASAR JSON header, raw file data buffer, and data base offset."""
    raw = asar_path.read_bytes()
    if len(raw) < 16:
        raise RuntimeError("app.asar 文件损坏或过小。")
    p1, h_size, p2, str_size = struct.unpack("<IIII", raw[:16])
    if p1 != 4 or h_size < str_size + 8:
        raise RuntimeError(f"无效的 app.asar 头部结构: p1={p1}, h_size={h_size}, str_size={str_size}")
    header_json = raw[16 : 16 + str_size].decode("utf-8")
    header = json.loads(header_json)
    base_offset = 8 + h_size
    return header, raw[base_offset:], base_offset


def get_asar_file_bytes(header: dict, data_blob: bytes, rel_parts: List[str]) -> bytes:
    node = header
    for p in rel_parts:
        node = node["files"][p]
    off = int(node["offset"])
    size = int(node["size"])
    return data_blob[off : off + size]


def repack_asar_with_replacements(
    header: dict,
    data_blob: bytes,
    replacements: Dict[Tuple[str, ...], bytes],
) -> Tuple[bytes, int]:
    """
    Rebuild app.asar bytes, replacing only specified packed files while keeping all
    other packed files byte-for-byte identical and updating offsets & SHA256 integrity.
    """
    new_chunks: List[bytes] = []
    cur_offset = 0
    packed_count = 0

    def clone_and_rebuild(node: dict, path_parts: Tuple[str, ...]) -> dict:
        nonlocal cur_offset, packed_count
        if "files" in node:
            new_files = {}
            for name, child in node["files"].items():
                new_files[name] = clone_and_rebuild(child, path_parts + (name,))
            out = dict(node)
            out["files"] = new_files
            return out
        # File leaf node
        if node.get("unpacked"):
            return dict(node)
        if "offset" not in node:
            return dict(node)

        packed_count += 1
        if path_parts in replacements:
            content = replacements[path_parts]
            out = dict(node)
            out["size"] = len(content)
            out["offset"] = str(cur_offset)
            if "integrity" in node:
                out["integrity"] = calc_asar_integrity(content)
        else:
            old_off = int(node["offset"])
            old_size = int(node["size"])
            content = data_blob[old_off : old_off + old_size]
            out = dict(node)
            out["offset"] = str(cur_offset)

        new_chunks.append(content)
        cur_offset += len(content)
        return out

    new_header = clone_and_rebuild(header, ())
    header_bytes = json.dumps(new_header, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    str_size = len(header_bytes)
    pad = (4 - (str_size % 4)) % 4
    p2 = 4 + str_size + pad
    h_size = 4 + p2

    prefix = struct.pack("<IIII", 4, h_size, p2, str_size)
    result = b"".join([prefix, header_bytes, b"\x00" * pad] + new_chunks)
    return result, packed_count


def patch_language_server_js(ls_js: str, web_dir: Path, app_version: str) -> str:
    """
    Append --web_bundle_path=<web_dir> to language_server args with three safety guards
    and multi-anchor fallback so future Electron shell updates keep working:
      1. Skip in WSL mode (!wsl), since WSL spawns a Linux binary that cannot read Windows paths.
      2. Require app version match (electron_1.app.getVersion() === app_version) to prevent stale UI mismatch.
      3. Require main.js inside web_dir to exist, otherwise fall back silently to built-in official UI.
    """
    if PATCH_MARKER_LS in ls_js:
        raise RuntimeError("dist/languageServer.js 已包含补丁标记。")

    escaped_dir = json.dumps(str(web_dir))
    escaped_ver = json.dumps(app_version)

    # Anchor 1 (primary): inside const args = [ ..., '--enable_sidecars', ];
    anchor1 = "'--enable_sidecars',"
    if ls_js.count(anchor1) == 1:
        injection = (
            f"{anchor1}\n"
            f"            /* {PATCH_MARKER_LS} */\n"
            f"            ...((() => {{ try {{ if (typeof wsl !== 'undefined' && wsl) return []; "
            f"if (typeof electron_1 !== 'undefined' && electron_1.app && electron_1.app.getVersion() !== {escaped_ver}) return []; "
            f"const p = {escaped_dir}; "
            f"return require('fs').existsSync(require('path').join(p, 'main.js')) ? [`--web_bundle_path=${{p}}`] : []; "
            f"}} catch {{ return []; }} }})()),\n"
            f"            /* AGY_I18N_PATCH_END */"
        )
        return ls_js.replace(anchor1, injection, 1)

    # Anchor 2 / 3 (fallback): statement-level injection right before headless / spawnCmd
    stmt_injection = (
        f"        /* {PATCH_MARKER_LS} */\n"
        f"        try {{ if (!(typeof wsl !== 'undefined' && wsl) && "
        f"!(typeof electron_1 !== 'undefined' && electron_1.app && electron_1.app.getVersion() !== {escaped_ver})) {{ "
        f"const _agyWeb = {escaped_dir}; "
        f"if (require('fs').existsSync(require('path').join(_agyWeb, 'main.js'))) args.push(`--web_bundle_path=${{_agyWeb}}`); "
        f"}} }} catch {{}}\n"
        f"        /* AGY_I18N_PATCH_END */\n"
    )
    for fallback_anchor in ("        if (headless) {", "        let spawnCmd = exports.LS_BINARY;"):
        if ls_js.count(fallback_anchor) == 1:
            return ls_js.replace(fallback_anchor, stmt_injection + fallback_anchor, 1)

    raise RuntimeError("无法在 dist/languageServer.js 中定位 language_server 启动参数注入锚点。")


# ---------------------------------------------------------------------------
# Subcommands: install / uninstall / status
# ---------------------------------------------------------------------------

def read_app_version_from_asar(header: dict, data_blob: bytes, install_dir: Path) -> str:
    """Read the real Electron app.getVersion() from package.json inside app.asar."""
    try:
        pkg = json.loads(get_asar_file_bytes(header, data_blob, ["package.json"]).decode("utf-8"))
        ver = pkg.get("version")
        if isinstance(ver, str) and ver.strip():
            return ver.strip()
    except Exception:
        pass
    version_file = install_dir / "version"
    return version_file.read_text(encoding="utf-8").strip() if version_file.exists() else "unknown"


def find_clean_backup(backup_dir: Path, app_version: str) -> Optional[Path]:
    """
    Locate a clean (unpatched) original app.asar backup matching app_version.
    Also migrates legacy backups named with Electron runtime version (e.g. app.asar.44.9.1.orig).
    """
    exact = backup_dir / f"app.asar.{app_version}.orig"
    if exact.exists():
        return exact
    if not backup_dir.exists():
        return None
    for cand in sorted(backup_dir.glob("app.asar.*.orig")):
        try:
            h, b, _ = read_asar(cand)
            ls_js = get_asar_file_bytes(h, b, ["dist", "languageServer.js"]).decode("utf-8")
            if PATCH_MARKER_LS in ls_js:
                continue
            pkg = json.loads(get_asar_file_bytes(h, b, ["package.json"]).decode("utf-8"))
            if str(pkg.get("version", "")).strip() == app_version:
                return cand
        except Exception:
            continue
    return None


def load_backup_meta(meta_path: Path) -> Dict[str, object]:
    if not meta_path.exists():
        return {"backups": {}}
    try:
        raw = json.loads(meta_path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            if isinstance(raw.get("backups"), dict):
                return raw
            # Migrate legacy single-version meta.json
            backups = {}
            ver = raw.get("version")
            sha = raw.get("orig_asar_sha256")
            bfile = raw.get("backup_file")
            if ver and sha and bfile:
                backups[str(ver)] = {
                    "sha256": str(sha),
                    "backup_file": str(bfile),
                    "updated_at": int(time.time()),
                }
            return {"backups": backups}
    except Exception:
        pass
    return {"backups": {}}


def record_backup_meta(
    meta_path: Path, app_version: str, install_dir: Path, backup_asar: Path, sha256_hex: str
) -> None:
    meta = load_backup_meta(meta_path)
    backups = meta.setdefault("backups", {})
    assert isinstance(backups, dict)
    backups[app_version] = {
        "sha256": sha256_hex,
        "backup_file": str(backup_asar),
        "install_dir": str(install_dir),
        "updated_at": int(time.time()),
    }
    meta["latest_version"] = app_version
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")


def prune_old_backups(backup_dir: Path, keep_file: Path, meta_path: Path, max_keep: int = MAX_KEPT_BACKUPS) -> None:
    """Keep at most `max_keep` original app.asar backups, always retaining `keep_file`."""
    all_baks = sorted(
        backup_dir.glob("app.asar.*.orig"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    kept = []
    removed_names = set()
    for p in all_baks:
        if p.resolve() == keep_file.resolve() or len(kept) < max_keep:
            kept.append(p)
        else:
            try:
                p.unlink()
                removed_names.add(str(p))
            except OSError:
                pass
    if removed_names and meta_path.exists():
        meta = load_backup_meta(meta_path)
        backups = meta.get("backups")
        if isinstance(backups, dict):
            stale_keys = [k for k, v in backups.items() if isinstance(v, dict) and v.get("backup_file") in removed_names]
            for k in stale_keys:
                backups.pop(k, None)
            meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")


def atomic_replace_asar(asar_path: Path, content_bytes: Optional[bytes] = None, src_file: Optional[Path] = None) -> None:
    """Write/restore app.asar atomically with clear permission/lock diagnostics."""
    tmp_asar = asar_path.with_suffix(".asar.tmp")
    try:
        if content_bytes is not None:
            tmp_asar.write_bytes(content_bytes)
        elif src_file is not None:
            shutil.copy2(src_file, tmp_asar)
        else:
            raise ValueError("Either content_bytes or src_file must be provided")
        os.replace(tmp_asar, asar_path)
    except PermissionError as exc:
        try:
            if tmp_asar.exists():
                tmp_asar.unlink()
        except OSError:
            pass
        raise RuntimeError(
            _t(
                f"Permission denied writing to {asar_path}.\n"
                f"Possible causes:\n"
                f"  1. Antigravity is still running in the background (check the system tray and quit completely);\n"
                f"  2. Antigravity is installed in a protected folder like Program Files — right-click the .cmd script and select 'Run as administrator'.",
                f"无权写入 {asar_path}。\n"
                f"可能原因：\n"
                f"  1. Antigravity 仍在后台运行并占用文件（请检查右下角系统托盘并彻底退出）；\n"
                f"  2. 客户端安装在 Program Files 等受保护目录，需要右键点击 .cmd 脚本选择「以管理员身份运行」。",
            )
        ) from exc


def cmd_install(args: argparse.Namespace) -> int:
    install_dir = Path(args.install_dir) if args.install_dir else default_install_dir()
    work_dir = Path(args.work_dir)
    dry_run = bool(args.dry_run)

    asar_path = install_dir / "resources" / "app.asar"
    ls_path = install_dir / "resources" / "bin" / "language_server.exe"

    print("============================================================")
    print(_t("  Antigravity Desktop Official i18n Enabler (Windows)", "  Antigravity 官方多语言启用工具（透明开源版）"))
    print("============================================================")
    print(f"{_t('Install dir', '安装目录')}: {install_dir}")
    print(f"{_t('Work dir   ', '工作目录')}: {work_dir}")
    if dry_run:
        print(_t("Mode       : DRY-RUN (writes test artifacts only; installation untouched)", "运行模式: DRY-RUN（仅生成到测试目录，不修改官方安装目录）"))

    for req in (asar_path, ls_path):
        if not req.exists():
            print(_t(f"[ERROR] File not found: {req}", f"[错误] 找不到文件: {req}"))
            print(_t("        Use --install-dir <path> if Antigravity is installed in a custom directory.", "       如果安装在自定义路径，可通过 --install-dir <路径> 手动指定。"))
            return 1

    cur_header, cur_blob, _ = read_asar(asar_path)
    app_version = read_app_version_from_asar(cur_header, cur_blob, install_dir)
    print(_t(f"App version: {app_version} (from app.asar/package.json)", f"客户端版本: {app_version}（来自 app.asar/package.json）"))

    if not dry_run and not args.force:
        running = check_antigravity_running()
        if running:
            print(_t(f"\n[NOTICE] Running Antigravity process(es) detected: {', '.join(running)}", f"\n[提示] 检测到以下进程正在运行: {', '.join(running)}"))
            print(_t("Please completely quit Antigravity (including the system tray icon) and run this script again.", "请先完全退出 Antigravity（包括右下角系统托盘图标），然后再运行本脚本。"))
            return 2

    # Step 1: Extract official embedded web UI ZIP into an isolated staging directory first
    print(_t("\n[1/4] Extracting built-in Web UI bundle from language_server.exe...", "\n[1/4] 从官方 language_server.exe 提取内置 Web UI 资源包..."))
    zip_bytes = extract_embedded_web_zip(ls_path)
    web_root = work_dir / "web"
    web_dir = web_root / app_version
    staging_dir = work_dir / "web.staging"
    if staging_dir.exists():
        shutil.rmtree(staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)

    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            safe_extract_zip(zf, staging_dir)
            zh_entries = len(json.loads(zf.read("i18n/zh-CN.json").decode("utf-8")))
            i18n_count = sum(1 for n in zf.namelist() if n.startswith("i18n/") and n.endswith(".json"))
            print(
                _t(
                    f"      Extracted {len(zf.namelist())} files ({i18n_count} built-in language packs, {zh_entries} strings in zh-CN)",
                    f"      已提取 {len(zf.namelist())} 个文件（内置 {i18n_count} 个语言包，zh-CN 共 {zh_entries} 条文案）",
                )
            )

        # Step 2: Patch extracted web main.js inside staging directory (does not touch live web/ yet)
        print(_t("[2/4] Patching extracted main.js (unlocking official i18n flag)...", "[2/4] 修改提取出的前端 main.js（解锁官方多语言开关）..."))
        staging_main_js = staging_dir / "main.js"
        orig_main_js = staging_main_js.read_text(encoding="utf-8")
        try:
            patched_main_js, info = patch_web_main_js(orig_main_js)
        except AlreadyOfficiallyEnabled:
            print(
                _t(
                    "\n[GOOD NEWS] This version no longer restricts i18n behind enable-i18n.",
                    "\n[好消息] 当前版本的前端代码中已无 enable-i18n 开关限制，官方可能已默认开放多语言。",
                )
            )
            print(_t("No patch needed — launch the stock official Antigravity client directly!", "无需修改客户端文件，直接打开官方原版 Antigravity 即可使用！"))
            return 0
        staging_main_js.write_text(patched_main_js, encoding="utf-8")
        if info.get("mode") == "native-2.42+":
            print(
                _t(
                    f"      Detected native built-in Language Settings UI (2.42+ mode). Unlocked: gate={info['i18n_fn']}, watcher={info.get('watcher', 'not-present')}, runtimeGating={info['runtime_gating']}",
                    f"      检测到官方内置语言设置界面（2.42+ 原生模式）！仅解锁开关: gate={info['i18n_fn']}, watcher={info.get('watcher', 'not-present')}, runtimeGating={info['runtime_gating']}",
                )
            )
        else:
            print(
                _t(
                    f"      Legacy mode (<=2.41.x UI injection): i18n={info['i18n_fn']}, row={info['row_component']}, select={info['select_component']}, react={info['react_ns']}",
                    f"      兼容模式（2.41.x 注入设置项）: i18n={info['i18n_fn']}, row={info['row_component']}, select={info['select_component']}, react={info['react_ns']}",
                )
            )
        node_bin = shutil.which("node")
        if node_bin:
            chk = subprocess.run([node_bin, "--check", str(staging_main_js)], capture_output=True, text=True)
            if chk.returncode != 0:
                raise RuntimeError(_t(f"Syntax check failed for patched main.js; aborted:\n{chk.stderr}", f"修改后的 main.js 语法校验失败，已中止安装:\n{chk.stderr}"))
            print(_t("      Syntax check: main.js passed node --check", "      语法校验: main.js 通过 node --check"))
        else:
            print(_t("      Syntax check: Node.js not found, skipping extra check (safe to continue)", "      语法校验: 未检测到 Node.js，跳过额外语法检查（不影响安装）"))

        # Step 3: Resolve clean original app.asar (backup or current)
        print(_t("[3/4] Preparing clean app.asar backup and patching dist/languageServer.js...", "[3/4] 准备干净的 app.asar 备份并修改 dist/languageServer.js..."))
        backup_dir = work_dir / "backup"
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup_asar = backup_dir / f"app.asar.{app_version}.orig"
        meta_path = backup_dir / "meta.json"

        cur_ls_js = get_asar_file_bytes(cur_header, cur_blob, ["dist", "languageServer.js"]).decode("utf-8")
        need_save_new_backup = False

        if PATCH_MARKER_LS in cur_ls_js:
            found_backup = find_clean_backup(backup_dir, app_version)
            if not found_backup:
                print(_t(f"[ERROR] app.asar is already patched, but original backup not found: {backup_asar}", f"[错误] 当前 app.asar 已被打过补丁，但找不到原版备份: {backup_asar}"))
                return 1
            if found_backup != backup_asar and not dry_run:
                shutil.copy2(found_backup, backup_asar)
                record_backup_meta(meta_path, app_version, install_dir, backup_asar, sha256_file(backup_asar))
                prune_old_backups(backup_dir, backup_asar, meta_path)
                print(_t(f"      Migrated original backup: {found_backup.name} -> {backup_asar.name}", f"      已自动迁移原版备份: {found_backup.name} -> {backup_asar.name}"))
                base_asar_path = backup_asar
            else:
                print(_t(f"      Already patched; rebuilding cleanly from original backup: {found_backup.name}", f"      检测到当前版本已打过补丁，将基于原版备份重新生成: {found_backup.name}"))
                base_asar_path = found_backup
        else:
            need_save_new_backup = not dry_run
            base_asar_path = asar_path

        base_header, base_blob, _ = read_asar(base_asar_path)
        base_ls_js = get_asar_file_bytes(base_header, base_blob, ["dist", "languageServer.js"]).decode("utf-8")
        patched_ls_js = patch_language_server_js(base_ls_js, web_dir, app_version)
        if node_bin:
            tmp_ls = work_dir / ".languageServer.check.js"
            try:
                tmp_ls.write_text(patched_ls_js, encoding="utf-8")
                chk2 = subprocess.run([node_bin, "--check", str(tmp_ls)], capture_output=True, text=True)
                if chk2.returncode != 0:
                    raise RuntimeError(_t(f"Syntax check failed for languageServer.js; aborted:\n{chk2.stderr}", f"修改后的 languageServer.js 语法校验失败，已中止安装:\n{chk2.stderr}"))
                print(_t("      Syntax check: languageServer.js passed node --check", "      语法校验: languageServer.js 通过 node --check"))
            finally:
                if tmp_ls.exists():
                    tmp_ls.unlink()

        # Step 4: Repack app.asar cleanly, then promote staging -> web/<version>
        print(_t("[4/4] Repacking app.asar (keeping all other files bit-identical, updating SHA256)...", "[4/4] 重新打包 app.asar（其余文件逐字节保留，自动重算 SHA256 integrity）..."))
        new_asar_bytes, packed_count = repack_asar_with_replacements(
            base_header,
            base_blob,
            {("dist", "languageServer.js"): patched_ls_js.encode("utf-8")},
        )

        # All validations passed — promote staging directory into final versioned web_dir
        if web_root.exists():
            shutil.rmtree(web_root)
        web_root.mkdir(parents=True, exist_ok=True)
        shutil.move(str(staging_dir), str(web_dir))

        if dry_run:
            test_asar_out = work_dir / "app.asar.patched.test"
            test_ls_out = work_dir / "languageServer.patched.test.js"
            test_asar_out.write_bytes(new_asar_bytes)
            test_ls_out.write_text(patched_ls_js, encoding="utf-8")
            print(_t(f"      DRY-RUN complete! Packed files: {packed_count}", f"      DRY-RUN 完成！打包文件数: {packed_count}"))
            print(f"      ASAR   : {test_asar_out}")
            print(f"      Web UI : {web_dir / 'main.js'}")
            print(f"      LS JS  : {test_ls_out}")
            return 0

        if need_save_new_backup:
            shutil.copy2(asar_path, backup_asar)
            record_backup_meta(meta_path, app_version, install_dir, backup_asar, sha256_file(asar_path))
            prune_old_backups(backup_dir, backup_asar, meta_path)
            print(_t(f"      Saved original backup: {backup_asar}", f"      已保存官方原版备份: {backup_asar}"))

        atomic_replace_asar(asar_path, content_bytes=new_asar_bytes)
        print(_t(f"      Updated app.asar ({packed_count} packed files; no .exe files or signatures modified)", f"      已写入新的 app.asar（打包文件数: {packed_count}，未修改任何 .exe 及其签名）"))
    finally:
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)

    print("\n============================================================")
    if UI_LANG == "zh":
        print("  安装完成！现在打开 Antigravity 即可生效：")
        print("  1. 中文系统会自动显示官方简体中文界面；")
        if info.get("mode") == "native-2.42+":
            print("  2. 进入「设置 (Settings) → 外观 (Appearance)」即可看到官方原生")
            print("     「语言 (Language)」下拉框，支持全部 30 种语言且免刷新实时切换；")
        else:
            print("  2. 进入「设置 (Settings) → 外观 (Appearance)」可随时切换")
            print("     「界面语言」（跟随系统 / 简体中文 / 繁體中文 / English 等 15 种语言）；")
        print("  3. 若客户端自动更新后恢复英文，重新运行本脚本即可。")
    else:
        print("  Done! Launch Antigravity to use the official multi-language UI:")
        print("  1. The interface automatically follows your Windows display language;")
        if info.get("mode") == "native-2.42+":
            print("  2. Open Settings -> Appearance to use the native Language dropdown")
            print("     (30 official languages with instant live switching);")
        else:
            print("  2. Open Settings -> Appearance to switch between 15 official languages;")
        print("  3. After an Antigravity auto-update, simply re-run this script.")
    print("============================================================")
    return 0


def cmd_uninstall(args: argparse.Namespace) -> int:
    install_dir = Path(args.install_dir) if args.install_dir else default_install_dir()
    work_dir = Path(args.work_dir)
    asar_path = install_dir / "resources" / "app.asar"

    print("============================================================")
    print(_t("  Antigravity Desktop Restore Original Stock Client", "  Antigravity 一键还原官方原版"))
    print("============================================================")

    if not args.force:
        running = check_antigravity_running()
        if running:
            print(_t(f"\n[NOTICE] Running Antigravity process(es) detected: {', '.join(running)}", f"\n[提示] 检测到以下进程正在运行: {', '.join(running)}"))
            print(_t("Please completely quit Antigravity (including the system tray icon) before restoring.", "请先完全退出 Antigravity（包括右下角系统托盘图标），然后再运行还原脚本。"))
            return 2

    backup_dir = work_dir / "backup"

    if asar_path.exists():
        cur_header, cur_blob, _ = read_asar(asar_path)
        app_version = read_app_version_from_asar(cur_header, cur_blob, install_dir)
        backup_asar = find_clean_backup(backup_dir, app_version)
        cur_ls_js = get_asar_file_bytes(cur_header, cur_blob, ["dist", "languageServer.js"]).decode("utf-8")
        if PATCH_MARKER_LS not in cur_ls_js:
            print(_t("[1/2] app.asar is already the unmodified stock version.", "[1/2] 当前 app.asar 已经是官方原版（无需覆盖）。"))
        elif backup_asar and backup_asar.exists():
            meta_path = backup_dir / "meta.json"
            expected_sha = None
            if meta_path.exists():
                meta = load_backup_meta(meta_path)
                backups = meta.get("backups")
                if isinstance(backups, dict):
                    entry = backups.get(app_version)
                    if isinstance(entry, dict) and entry.get("backup_file") == str(backup_asar):
                        expected_sha = entry.get("sha256")
            if expected_sha:
                actual_sha = sha256_file(backup_asar)
                if actual_sha != expected_sha:
                    print(_t(f"[ERROR] Backup SHA256 mismatch! Refusing to overwrite (expected {expected_sha}, got {actual_sha}).", f"[错误] 备份文件 SHA256 校验失败，已拒绝覆盖！（期望 {expected_sha}，实际 {actual_sha}）"))
                    return 1
            atomic_replace_asar(asar_path, src_file=backup_asar)
            if UI_LANG == "zh":
                sha_note = "已通过 SHA256 校验并" if expected_sha else ""
                print(f"[1/2] {sha_note}逐字节还原官方原版 app.asar（来源: {backup_asar.name}）。")
            else:
                sha_note = "Verified SHA256 and restored" if expected_sha else "Restored"
                print(f"[1/2] {sha_note} original stock app.asar from {backup_asar.name}.")
        else:
            print(_t(f"[WARNING] app.asar is patched, but no backup found for version {app_version}.", f"[警告] 当前 app.asar 带有补丁，但未找到对应版本 {app_version} 的备份文件。"))
            print(_t("          Re-run the official Antigravity installer to restore stock files.", "       你可以通过重新运行官方 Antigravity 安装包覆盖安装来恢复。"))
            return 1
    else:
        print(_t(f"[WARNING] {asar_path} not found; skipping app.asar restore.", f"[警告] 未找到 {asar_path}，跳过 app.asar 还原。"))

    web_dir = work_dir / "web"
    if web_dir.exists():
        shutil.rmtree(web_dir)
        print(_t(f"[2/2] Cleaned extracted web directory: {web_dir}", f"[2/2] 已清理提取的前端目录: {web_dir}"))
    else:
        print(_t("[2/2] No extracted web directory to clean.", "[2/2] 无需清理前端目录。"))

    print(_t("\nRestore complete! Antigravity is back to 100% stock state.", "\n还原完成！现在打开 Antigravity 即恢复 100% 官方原版状态。"))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    install_dir = Path(args.install_dir) if args.install_dir else default_install_dir()
    work_dir = Path(args.work_dir)
    asar_path = install_dir / "resources" / "app.asar"

    print(f"{_t('Install dir', '安装目录  ')}: {install_dir}")
    if asar_path.exists():
        h, b, _ = read_asar(asar_path)
        app_version = read_app_version_from_asar(h, b, install_dir)
        print(f"{_t('App version', '客户端版本')}: {app_version}")
        ls_js = get_asar_file_bytes(h, b, ["dist", "languageServer.js"]).decode("utf-8")
        patched = PATCH_MARKER_LS in ls_js
        print(f"{_t('Patch state', '补丁状态  ')}: {_t('Patched (i18n enabled)', '已启用多语言补丁') if patched else _t('Stock (unpatched)', '官方原版（未打补丁）')}")
        found_backup = find_clean_backup(work_dir / "backup", app_version)
        print(f"{_t('Backup     ', '原版备份  ')}: {found_backup if found_backup else _t('None', '无')}")
    else:
        print(f"{_t('Patch state', '补丁状态  ')}: {_t('app.asar not found', '未找到 app.asar')}")
    print(f"{_t('Web bundle ', '前端目录  ')}: {(work_dir / 'web') if (work_dir / 'web').exists() else _t('None', '无')}")
    return 0


def main() -> int:
    global UI_LANG
    parser = argparse.ArgumentParser(description="Antigravity Desktop Official i18n Enabler (Windows)")
    parser.add_argument(
        "action",
        choices=["install", "uninstall", "status"],
        help="Action: install (enable i18n), uninstall (restore stock), status (inspect state)",
    )
    parser.add_argument("--install-dir", default=None, help="Antigravity installation directory (auto-detected if omitted)")
    parser.add_argument("--work-dir", default=str(default_work_dir()), help="Working directory for web bundle & backups")
    parser.add_argument("--lang", choices=["auto", "en", "zh"], default="auto", help="CLI output language (auto/en/zh)")
    parser.add_argument("--dry-run", action="store_true", help="Generate test artifacts without modifying installation")
    parser.add_argument("--force", action="store_true", help="Skip running-process check")
    args = parser.parse_args()

    UI_LANG = _detect_default_cli_lang() if args.lang == "auto" else args.lang

    if args.action == "install":
        return cmd_install(args)
    if args.action == "uninstall":
        return cmd_uninstall(args)
    return cmd_status(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"\n{_t('[FAILED]', '[执行失败]')} {exc}")
        sys.exit(1)
