# Antigravity Desktop Official i18n Enabler (Windows)

A transparent, zero-dependency, pure Python standard-library tool to unlock the **built-in official multi-language UI** in **Google Antigravity Desktop** on Windows.

Antigravity Desktop already ships with official localization packs inside `language_server.exe` (`2.42.0+` bundles **30 official languages** — including Simplified Chinese, Traditional Chinese, Japanese, Korean, French, German, Spanish, etc. — along with the native **Settings → Appearance → Language** selector), gated behind the `enable-i18n` feature flag. This tool unlocks that official flag locally with zero third-party translations and zero network requests.

<details>
<summary><b>🇨🇳 简体中文说明（点击展开 / Click to expand Chinese README）</b></summary>

<br>

## 简介

纯 Python 标准库编写、零第三方依赖、完全开源透明的 **Google Antigravity 桌面端（Windows）** 官方多语言解锁工具。

Antigravity 客户端安装包内原本就打包了完整的官方多语言资源包（`2.42.0+` 内置 **30 种官方语言**、`zh-CN.json` 共 7311 条官方翻译，且已内置官方「设置 → 外观 → 语言」选择器），但通过 `enable-i18n` 灰度开关默认隐藏。本工具仅在本地解锁该官方开关，不引入任何第三方翻译或外部网络请求。

### 核心特性

- **100% 官方翻译**：直接从本机 `language_server.exe` 内嵌的 Web UI 资源包提取官方语言包，无需联网下载。
- **自适应版本更新（无硬编码版本号）**：
  - 自动读取 `app.asar/package.json` 真实版本号，并自动探测常见目录与 Windows 卸载注册表；
  - **`2.42.0+` 原生模式**：自动识别官方内置的「设置 → 外观 → 语言」下拉框，采用作用域安全校验仅解锁 `enable-i18n` 开关，零自定义 UI 注入，支持全部 30 种语言免刷新实时切换；
  - **`<= 2.41.x` 兼容模式**：自动解锁 i18n 加载器并在「设置 → 外观」注入原生风格下拉框（带独立 React `ErrorBoundary`）；
  - **官方放开自动识别**：若未来某版本官方移除了 `enable-i18n` 限制，脚本会自动提示无需再打补丁。
- **不破坏数字签名**：不修改 `Antigravity.exe` 与 `language_server.exe`，两个官方二进制文件的 `Google LLC` 数字签名完全保持 `Valid`。
- **多层防呆与安全兜底**：
  - 跳过 Microsoft Store 假 `python.exe` 占位符，优先探测真实 Python 3.8+；
  - 仅在非 WSL 模式下且版本号、文件均匹配时才挂载外部前端，否则静默回退官方内置界面；
  - 提取与打补丁先在临时目录 `web.staging` 内完成并防 Zip Slip 路径穿越，通过 `node --check`（若本机已安装 Node.js）后才原子替换；
  - 原版 `app.asar` 自动备份至 `%LOCALAPPDATA%\antigravity-i18n\backup\`（默认保留最近 3 个版本），一键还原时经 SHA256 校验逐字节恢复。

### 快速使用（Windows）

1. **环境要求**：Windows 10 / 11，已安装 [Python 3.8+](https://www.python.org/downloads/) 与 Google Antigravity 桌面端。
2. **开启中文与多语言切换**：
   - **彻底退出 Antigravity**（检查右下角系统托盘图标是否也已退出）；
   - 双击 **`一键开启中文与语言设置.cmd`**；
   - 看到“安装完成”后重新打开 Antigravity：中文系统自动显示简体中文，在 **设置 → 外观** 顶部即可随时切换全部 30 种官方语言。
3. **一键还原官方原版**：
   - 彻底退出 Antigravity 后，双击 **`一键还原官方原版.cmd`**，脚本会自动校验备份 SHA256 并逐字节还原 `app.asar`，同时清理提取的前端目录。

### 命令行用法

```powershell
# 查看当前安装目录、版本号与补丁状态
python patch_antigravity_i18n.py status --lang zh

# 安装或更新补丁（支持指定自定义安装目录）
python patch_antigravity_i18n.py install --lang zh --install-dir "D:\Apps\antigravity"

# 模拟测试（不修改官方安装目录）
python patch_antigravity_i18n.py install --lang zh --dry-run

# 一键还原官方原版
python patch_antigravity_i18n.py uninstall --lang zh
```

### 常见问题

- **Antigravity 自动更新时会不会报错？** 不会。Windows 端使用官方 NSIS 安装包整包覆盖更新，直接点「重启并更新」即可正常升到新版官方原版；更新完若变回英文，退出后重新双击安装脚本即可自动适配新版本。
- **会触发封号吗？** 本工具不修改任何 `.exe` 文件与数字签名，也不修改发往 Google 服务器的 OAuth 认证、请求头或业务逻辑。但修改本地客户端文件从字面上仍属于用户自担风险的本地魔改，随时可通过还原脚本恢复 100% 官方原版。

### 免责声明

本项目为非官方开源社区工具，与 Google 或 Antigravity 官方无任何关联。仓库中**不包含任何 Google 专有代码、语言包或二进制文件**，所有资源均在用户本机从已安装的官方客户端中提取。使用本工具即表示您了解并自行承担相关风险。

</details>

---

## Features

- **100% Official Translations**: Extracts the official Web UI and localization packs directly from your locally installed `language_server.exe` (no external downloads, no third-party translation files).
- **Version-Agnostic & Future-Proof**:
  - Reads the real app version directly from `app.asar/package.json` and auto-discovers Antigravity across standard paths and the Windows Uninstall registry (no hardcoded version numbers);
  - **`2.42.0+` Native Mode**: Detects the built-in official **Settings → Appearance → Language** UI and uses balanced-scope matching to unlock `enable-i18n` only — **zero custom UI injection**, supporting all 30 official languages with instant zero-reload live switching;
  - **`<= 2.41.x` Legacy Mode**: Unlocks the i18n loader and injects a native-styled Language selector into **Settings → Appearance** wrapped in an isolated React `ErrorBoundary`;
  - **Auto-detects Official Rollout**: If a future release removes the `enable-i18n` gate completely, the script automatically notifies you that no patch is needed.
- **Preserves Official Digital Signatures**: Never modifies `Antigravity.exe` or `language_server.exe`; both binaries keep their valid `Google LLC` Authenticode signatures intact.
- **Built-in Safety Guards**:
  - Skips the Windows Store fake `python.exe` execution alias and validates Python 3.8+ cleanly;
  - Skips `--web_bundle_path` in WSL mode so Linux `language_server` instances are unaffected;
  - Locks the extracted web bundle to the matching app version and file existence check — automatically falls back to the built-in official UI on any mismatch (never white-screens);
  - Performs Zip Slip validation and atomic staging (`web.staging`) with `node --check` syntax verification (when Node.js is available) before touching live files;
  - Backs up the unmodified `app.asar` to `%LOCALAPPDATA%\antigravity-i18n\backup\` (retaining up to 3 recent versions) with SHA256 verification for one-click bit-identical restoration.

---

## Quick Start (Windows)

### Prerequisites
- Windows 10 / 11
- [Python 3.8+](https://www.python.org/downloads/) (with `Add Python to PATH` enabled)
- Google Antigravity Desktop installed

### Launcher Files
| Action | English Launcher | Chinese Launcher |
| --- | --- | --- |
| Enable official i18n | `enable-i18n.cmd` | `一键开启中文与语言设置.cmd` |
| Restore stock client | `restore-original.cmd` | `一键还原官方原版.cmd` |

### Enable Official Multi-Language UI
1. **Completely quit Antigravity** (make sure the system tray icon is exited too).
2. Double-click **`enable-i18n.cmd`** (or **`一键开启中文与语言设置.cmd`** for Chinese terminal output).
3. Reopen Antigravity:
   - The UI automatically follows your Windows OS display language;
   - Go to **Settings → Appearance** to find the **Language** dropdown at the top and switch between all 30 official languages anytime.

### Restore Original Stock Client
1. **Completely quit Antigravity**.
2. Double-click **`restore-original.cmd`** (or **`一键还原官方原版.cmd`**). The script verifies the backup SHA256, restores `app.asar` bit-for-bit, and cleans up the extracted web directory.

### CLI Usage
```powershell
# Check detected install directory, app version, and patch status
python patch_antigravity_i18n.py status

# Install or update patch (optional custom install directory & CLI language)
python patch_antigravity_i18n.py install --lang en --install-dir "D:\Apps\antigravity"

# Dry-run test (does not modify the installation directory)
python patch_antigravity_i18n.py install --dry-run

# Restore original unmodified app.asar
python patch_antigravity_i18n.py uninstall
```

---

## How It Works

1. **Extract Built-in Web Bundle**: Locates the embedded Web UI ZIP inside `resources\bin\language_server.exe` (scanning candidate EOCD offsets with Zip Slip checks) and extracts it to an isolated staging directory before promoting to `%LOCALAPPDATA%\antigravity-i18n\web\<version>\`.
2. **Unlock `enable-i18n`**: Patches only the extracted `main.js` to unlock the official `enable-i18n` switch.
3. **Pass `--web_bundle_path`**: Uses pure Python to surgically update `dist/languageServer.js` inside `resources\app.asar` (keeping all other files bit-identical and recalculating SHA256 integrity metadata) to pass the native `--web_bundle_path=<dir>` flag when launching `language_server.exe`.

---

## FAQ

**Q: Will Antigravity auto-updates break or fail?**
A: No. On Windows, Antigravity updates via the official NSIS installer, which cleanly overwrites the installation directory with the new stock release. If the UI returns to English after updating, simply quit Antigravity and re-run `enable-i18n.cmd`.

**Q: Does this touch digital signatures or network traffic?**
A: No. Neither `Antigravity.exe` nor `language_server.exe` is modified, and no OAuth headers, API endpoints, or protocol payloads are altered. However, modifying local client files may still fall under general software ToS restrictions — use at your own discretion, and restore stock files anytime with one click.

---

## Disclaimer

This is an unofficial community utility and is not affiliated with or endorsed by Google. This repository **does not redistribute any Google proprietary code, translations, or binaries** — all UI assets are extracted locally from your own official installation. Use at your own risk.

## License

[MIT](./LICENSE)
