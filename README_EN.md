# Antigravity Desktop Official i18n Enabler (Windows)

**English** | [简体中文](./README.md)

A transparent, zero-dependency, pure Python standard-library tool to unlock the **built-in official multi-language UI** in **Google Antigravity Desktop** on Windows.

Antigravity Desktop already ships with official localization packs inside `language_server.exe` (`2.42.0+` bundles **30 official languages** — including Simplified Chinese, Traditional Chinese, Japanese, Korean, French, German, Spanish, etc. — along with the native **Settings → Appearance → Language** selector), gated behind the `enable-i18n` feature flag. This tool unlocks that official flag locally with zero third-party translations and zero network requests.

---

## Features

- **100% Official Translations**: Extracts the official Web UI and localization packs directly from your locally installed `language_server.exe` (no external downloads, no third-party translation files).
- **Version-Agnostic & Future-Proof**:
  - Reads the real app version directly from `app.asar/package.json` and auto-discovers Antigravity across standard paths and the Windows Uninstall registry (no hardcoded version numbers);
  - **`2.42.0+` Native Mode**: Detects the built-in official **Settings → Appearance → Language** UI and uses multi-strategy structural matching to unlock `enable-i18n` only — **zero custom UI injection**, supporting all 30 official languages with instant zero-reload live switching;
  - **`<= 2.41.x` Legacy Mode**: Unlocks the i18n loader and injects a native-styled Language selector into **Settings → Appearance** wrapped in an isolated React `ErrorBoundary`;
  - **Auto-detects Official Rollout**: If a future release removes the `enable-i18n` gate completely, the script automatically notifies you that no patch is needed.
- **Preserves Official Digital Signatures**: Never modifies `Antigravity.exe` or `language_server.exe`; both binaries keep their valid `Google LLC` Authenticode signatures intact.
- **Built-in Safety Guards**:
  - Skips `--web_bundle_path` in WSL mode so Linux `language_server` instances are unaffected;
  - Locks the extracted web bundle to the matching app version and file existence check — automatically falls back to the built-in official UI on any mismatch (never white-screens);
  - Checks if Antigravity processes are running before modifying files, and validates patched JS with `node --check` when Node.js is available;
  - Backs up the unmodified `app.asar` to `%LOCALAPPDATA%\antigravity-i18n\backup\` with SHA256 verification for one-click bit-identical restoration.

---

## Quick Start (Windows)

### Prerequisites
- Windows 10 / 11
- [Python 3.8+](https://www.python.org/downloads/) (with `Add Python to PATH` enabled)
- Google Antigravity Desktop installed

### Enable Official Multi-Language UI
1. **Completely quit Antigravity** (make sure the system tray icon is exited too).
2. Double-click **`一键开启中文与语言设置.cmd`** (or run `python patch_antigravity_i18n.py install`).
3. Reopen Antigravity:
   - The UI automatically follows your Windows OS display language;
   - Go to **Settings → Appearance** to find the **Language** dropdown at the top and switch between all 30 official languages anytime.

### Restore Original Stock Client
1. **Completely quit Antigravity**.
2. Double-click **`一键还原官方原版.cmd`** (or run `python patch_antigravity_i18n.py uninstall`). The script verifies the backup SHA256, restores `app.asar` bit-for-bit, and cleans up the extracted web directory.

### CLI Usage
```powershell
# Check detected install directory, app version, and patch status
python patch_antigravity_i18n.py status

# Install or update patch (optional custom install directory)
python patch_antigravity_i18n.py install --install-dir "D:\Apps\antigravity"

# Dry-run test (does not modify the installation directory)
python patch_antigravity_i18n.py install --dry-run

# Restore original unmodified app.asar
python patch_antigravity_i18n.py uninstall
```

---

## How It Works

1. **Extract Built-in Web Bundle**: Locates the embedded Web UI ZIP inside `resources\bin\language_server.exe` and extracts it to `%LOCALAPPDATA%\antigravity-i18n\web\<version>\`.
2. **Unlock `enable-i18n`**: Patches only the extracted `main.js` to unlock the official `enable-i18n` switch.
3. **Pass `--web_bundle_path`**: Uses pure Python to surgically update `dist/languageServer.js` inside `resources\app.asar` (keeping all other files bit-identical and recalculating SHA256 integrity metadata) to pass the native `--web_bundle_path=<dir>` flag when launching `language_server.exe`.

---

## FAQ

**Q: Will Antigravity auto-updates break or fail?**
A: No. On Windows, Antigravity updates via the official NSIS installer, which cleanly overwrites the installation directory with the new stock release. If the UI returns to English after updating, simply quit Antigravity and run the install script again.

**Q: Does this touch digital signatures or network traffic?**
A: No. Neither `Antigravity.exe` nor `language_server.exe` is modified, and no OAuth headers, API endpoints, or telemetry/protocol payloads are altered. However, modifying local client files may still fall under general software ToS restrictions — use at your own discretion, and restore stock files anytime with one click.

---

## Disclaimer

This is an unofficial community utility and is not affiliated with or endorsed by Google. This repository **does not redistribute any Google proprietary code, translations, or binaries** — all UI assets are extracted locally from your own official installation. Use at your own risk.

## License

[MIT](./LICENSE)
