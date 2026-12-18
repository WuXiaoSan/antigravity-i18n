# Antigravity Desktop 官方多语言启用工具（Windows）

**简体中文** | [English](./README_EN.md)

纯 Python 标准库编写、零第三方依赖、完全开源透明的 **Google Antigravity 桌面端（Windows）** 官方多语言解锁工具。

Antigravity 客户端安装包内原本就打包了完整的官方多语言资源包（`2.42.0+` 内置 30 种语言、`zh-CN.json` 共 7311 条官方翻译，且已内置官方「设置 → 外观 → 语言」选择器），但通过 `enable-i18n` 灰度开关默认隐藏。本工具仅在本地解锁该官方开关，不引入任何第三方翻译或外部网络请求。

---

## 核心特性

- **100% 官方翻译**：直接从本机 `language_server.exe` 内嵌的 Web UI 资源包提取官方语言包，无需联网下载任何外部资源。
- **自适应版本更新（无硬编码版本号）**：
  - 自动读取 `app.asar/package.json` 中的真实版本号，自动搜索注册表及常见安装路径；
  - **`2.42.0+` 原生模式**：自动识别官方内置的「设置 → 外观 → 语言」下拉框，仅采用多策略结构匹配解锁 `enable-i18n` 开关，零自定义 UI 注入，支持全部 30 种语言及免刷新实时热切换；
  - **`<= 2.41.x` 兼容模式**：自动解锁 i18n 加载器并在「设置 → 外观」注入原生风格下拉框（带独立 React ErrorBoundary 防报错）；
  - **官方放开自动识别**：若未来某版本官方移除了 `enable-i18n` 限制，脚本会自动提示直接使用官方原版。
- **不破坏数字签名**：不修改 `Antigravity.exe` 与 `language_server.exe`，两个官方二进制文件的 `Google LLC` 数字签名完全保持 `Valid`。
- **多层防呆与安全兜底**：
  - 启动参数仅在非 WSL 模式下生效（不干扰 WSL 远程窗口）；
  - 绑定版本号与文件存在性校验，一旦不匹配自动静默回退官方内置界面，不会白屏；
  - 自动检测进程运行状态，并在本机存在 Node.js 时执行 `node --check` 语法校验，校验失败立即中止写入；
  - 自动备份原版 `app.asar` 至 `%LOCALAPPDATA%\antigravity-i18n\backup\`，一键还原时执行 SHA256 校验逐字节恢复。

---

## 快速使用（Windows）

### 环境要求
- Windows 10 / 11
- 已安装 [Python 3.8+](https://www.python.org/downloads/)（安装时勾选 `Add Python to PATH`）
- 已安装 Google Antigravity 桌面端

### 开启中文与多语言切换
1. **彻底退出 Antigravity**（注意检查右下角系统托盘图标是否也已退出）。
2. 双击运行 **`一键开启中文与语言设置.cmd`**。
3. 等待窗口提示“安装完成”后，重新打开 Antigravity：
   - 中文系统会自动显示官方简体中文界面；
   - 打开 **设置 (Settings) → 外观 (Appearance)**，即可在顶部看到 **「语言 (Language)」** 下拉框，随时切换全部 30 种官方语言。

### 一键还原官方原版
1. **彻底退出 Antigravity**。
2. 双击运行 **`一键还原官方原版.cmd`**，脚本会自动校验原版备份 SHA256 并逐字节还原 `app.asar`，同时清理提取的前端目录。

### 命令行用法（可选）
```powershell
# 查看当前安装目录、版本号与补丁状态
python patch_antigravity_i18n.py status

# 安装或更新补丁（支持指定自定义安装目录）
python patch_antigravity_i18n.py install --install-dir "D:\Apps\antigravity"

# 模拟测试（不修改官方安装目录，仅输出测试产物与语法校验）
python patch_antigravity_i18n.py install --dry-run

# 一键还原官方原版
python patch_antigravity_i18n.py uninstall
```

---

## 实现原理（完全透明可审计）

1. **提取内置前端**：从 `resources\bin\language_server.exe` 定位并提取官方内嵌的 Web UI ZIP 资源包到 `%LOCALAPPDATA%\antigravity-i18n\web\<版本号>\`。
2. **解锁前端开关**：对提取出的 `main.js` 解锁 `enable-i18n` 开关，使客户端启用内置多语言和官方语言设置界面。
3. **挂载外部前端目录**：使用纯 Python 重打包 `resources\app.asar`（仅修改 `dist/languageServer.js` 并重算 SHA256 `integrity`，其余文件逐字节原样保留），在启动 `language_server.exe` 时附加官方原生支持的 `--web_bundle_path=<目录>` 参数。

---

## 常见问题

**Q：Antigravity 自动更新时会不会报错或卡住？**
A：不会。Windows 端走的是官方 NSIS 整包覆盖安装，直接点「重启并更新」即可正常更新为新版官方原版。更新完如果界面变回英文，退出后重新双击 `一键开启中文与语言设置.cmd` 即可自动适配新版本（无需更新脚本）。

**Q：修改客户端会有风险吗？**
A：本工具不修改任何 `.exe` 文件与数字签名，也不改动发往 Google 服务端的 OAuth 认证、请求头或业务逻辑，仅在本地开启客户端自带的官方 UI 多语言开关。但从软件服务条款字面角度仍属于修改本地客户端文件，请自行评估风险后使用；随时可通过 `一键还原官方原版.cmd` 恢复 100% 官方原版。

---

## 免责声明

本项目为非官方开源社区工具，与 Google 或 Antigravity 官方无任何关联。仓库中**不包含任何 Google 专有代码、语言包或二进制文件**，所有资源均在用户本机从已安装的官方客户端中提取。使用本工具即表示您了解并自行承担修改本地软件文件可能带来的风险。

## License

[MIT](./LICENSE)
