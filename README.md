<div align="center">

# Kimi WebBridge Pro

**面向本地 AI Agent 的真实浏览器控制 skill，强调隐私最小化和标签页安全**

[![Agent Skill](https://img.shields.io/badge/Agent-Skill-black.svg)](skill/SKILL.md)
[![GitHub](https://img.shields.io/badge/GitHub-yang12535%2Fkimi--webbridge--pro-181717.svg)](https://github.com/yang12535/kimi-webbridge-pro)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux%20%7C%20macOS-blue.svg)](#快速开始)
[![Privacy](https://img.shields.io/badge/Privacy-Minimized-green.svg)](#隐私与安全)

</div>

---

## 简介

Kimi WebBridge Pro 是一个独立的 Agent skill，通过本机 Kimi WebBridge daemon
控制用户真实、已登录的浏览器。

只要 Agent 能读取 Agent Skill 指令，并能执行本地 shell 或 HTTP 请求，就可以使用
核心工作流。仓库额外提供 OpenAI/Codex 元数据，但核心协议和操作说明不依赖某个
特定 Agent 产品。

它适合需要使用现有标签页、Cookie 会话或浏览器扩展状态的任务，例如：

- 阅读用户已经登录的网站
- 在现有标签页中搜索、点击和填写内容
- 保存页面截图或 PDF
- 排查点击后页面没有变化、后台标签页或弹窗拦截

本项目不是搜索引擎，也不包含浏览器驱动。它依赖 Kimi WebBridge daemon 和浏览器
扩展，并在官方 skill 的基础上补充跨 Agent 工作流约束。

> 本项目是社区维护的非官方项目，与 Moonshot AI、Kimi 或 OpenAI 无隶属或背书关系。
>
> 项目源码与问题反馈：https://github.com/yang12535/kimi-webbridge-pro

## 主要增强

| 能力 | 说明 |
|---|---|
| Windows 原生 helper | 使用 PowerShell 对象构造 UTF-8 JSON，避免命令行转义问题 |
| UTF-8 复杂参数 | PowerShell 支持 JSON 文件；Bash 还可从 stdin 直接读取中文、emoji 和嵌套参数 |
| Bash 调用 helper | 无 `jq` 依赖，支持从 UTF-8 文件或 stdin 读取中文和复杂参数 |
| Snapshot 控制 | 支持自动策略、精简 UI 摘要，或把完整快照写入临时文件 |
| Doctor 自检 | 检查 daemon binary、status、端口、PID 文件和扩展连接，可短轮询等待连接，并输出 JSON reason |
| 跨平台截图 | 支持共享路径、内联 base64 和跨文件系统整页重拍。原始截图、元素裁剪和 PDF 可用[文件接收工具](skill/references/protocol.md#transferring-an-existing-file)传输 |
| 智能等待 | 按 URL、标题或可访问性文本轮询，不重复原始点击 |
| 标签页所有权 | 区分用户原有标签页和任务新建标签页，避免误关页面 |
| 弹窗诊断 | 页面无变化时依次检查 SPA、后台标签页和浏览器弹窗拦截 |
| 隐私最小化 | 限制 Cookie、认证头、浏览器存储和无关私人内容的读取 |
| 分层文档 | Agent 操作说明、协议参考、故障恢复和人类原理文档彼此分离 |

## 快速开始

### 1. 安装与自检

daemon、浏览器客户端和本 skill 的安装步骤统一见 [setup.md](skill/references/setup.md)。其中列出了 Chrome 官方商店、官方离线包、实验性 Firefox 社区移植版和 crxsoso 第三方镜像，以及安装后自检和可选 Linux 登录自启动。

### 2. 调用

```text
使用 $kimi-webbridge-pro 查看我当前登录的网页。
```

```text
使用 $kimi-webbridge-pro 在我打开的知乎页面搜索 OpenAI。
```

```text
使用 $kimi-webbridge-pro 截取当前页面，并在完成后删除临时文件。
```

## 隐私与安全

这个 skill 能访问真实登录态，因此应按高权限工具对待。

### 数据流

```text
Local AI agent
    |
    | HTTP JSON
    v
127.0.0.1:10086 daemon
    |
    v
浏览器扩展和真实标签页
```

仓库中的 helper：

- 只向配置的 daemon 地址发送命令，默认是 `127.0.0.1:10086`
- 不保存 Cookie、密码、认证令牌或浏览器存储
- 不包含遥测或第三方分析代码
- 截图默认使用临时目录或 daemon 返回的本地路径
- 在 skill 目录维护一个本地调用计数 `stats.json`（成功/失败次数与时间戳），不上传、不含页面内容

但是，本地 daemon 不等于数据永远只停留在本机。页面 snapshot、截图内容、PDF 或网络
结果一旦返回给 agent，就会进入当前 AI 会话的处理范围。

### 默认隐私规则

- 只读取完成任务所需的最少页面内容
- 不读取或返回 Cookie、Authorization、session token、密码字段或浏览器存储
- `network` 仅用于用户确实需要的请求级诊断
- 不采集 `Cookie`、`Set-Cookie`、`Authorization` 或带令牌的请求体
- 临时截图和 PDF 在任务完成后删除，除非用户明确要求保留
- 上传、发送、发布、购买、删除和权限变更前需要确认
- 不绕过验证码、付费墙、年龄限制、浏览器警告或网站安全机制

### 本地调用计数

每个 Python helper 运行结束时会往 `skill/stats.json` 记一次成功或失败（`invoke.sh`/`invoke.ps1` 不计数）。仅当累计成功次数到达 5000 的倍数、距离上次提示已满 30 天、且总共提示未超过 5 次时，才会在 stderr 打一行提示（带 `提示（非错误）` 前缀，不影响 stdout 的 JSON）；失败的运行只计数、绝不提示。提示里写明是否转告用户由 agent 自己决定，也不会去验证你到底点没点 star。计数和提示状态在同一个加锁事务里更新，并发调用不会丢计数，也不会重复提示同一里程碑；如果拿不到锁，本次运行直接不计数也不提示，绝不做无锁写入。

该文件不含页面内容、不联网。想停：把 `"starred"` 改成 `true`（已经点过，永不再提，但仍继续计数）或 `"enabled"` 改成 `false`（彻底关闭：不再计数也不再写文件），也可以设置 `KIMI_WEBBRIDGE_PRO_NO_NOTICE=1`（同样不计数、不写文件）。skill 目录只读时会自动改写 `~/.kimi-webbridge-pro/stats.json`；文件读不出来时当次不写回，避免覆盖已有的开关。

Kimi WebBridge daemon 和浏览器扩展是外部依赖，其自身的数据处理行为不由本仓库控制。
安装和使用前应自行审阅对应产品的隐私政策与实现。

## 项目结构

```text
kimi-webbridge-pro/
├── README.md
├── .gitignore
├── .gitattributes
├── skill/
    ├── SKILL.md
    ├── agents/
    │   └── openai.yaml       # 可选的 OpenAI/Codex UI 元数据
    ├── examples/
    │   ├── login_and_fill_form.md
    │   ├── scroll_and_extract.md
    │   ├── handle_popup.md
    │   └── network_debug.md
    ├── references/
    │   ├── setup.md
    │   ├── protocol.md
    │   ├── operations.md
    │   └── how-it-works.md
    └── scripts/
        ├── invoke.ps1
        ├── invoke.sh
        ├── install_linux_autostart.sh
        ├── doctor.py
        ├── screenshot.py
        ├── snapshot.py
        ├── wait_for.py
        ├── webbridge_client.py
        └── screenshot.ps1
└── tests/
    ├── test_doctor.py
    ├── test_snapshot.py
    └── test_wait_for.py
```

- `SKILL.md`：Agent 正常执行时读取的操作手册
- `examples/`：按需读取的端到端工作流样例
- `setup.md`：daemon、浏览器客户端、skill 安装与安装后自检
- `protocol.md`：动作参数、响应和隐私约束
- `operations.md`：状态检查和 daemon 故障恢复
- `how-it-works.md`：面向人类维护者的原理说明，内容较长，不推荐 Agent 日常加载

网页终端为实验性功能，尚未经过长时间稳定性测试，不保证稳定。使用 [terminal.py](skill/scripts/terminal.py) 读屏、核对输入回显、等待提交后的输出。ttyd 和 EVE HTML5 画布各自的调用方式见[终端操作说明](skill/references/terminal.md)。

## 验证

通用检查包括 frontmatter、相对链接和脚本语法。若本机安装了 Codex 的
`skill-creator`，还可以使用其校验器：

```powershell
py -3 "$env:USERPROFILE\.codex\skills\.system\skill-creator\scripts\quick_validate.py" .\skill
```

PowerShell 语法检查：

```powershell
Get-ChildItem .\skill\scripts -Filter *.ps1 | ForEach-Object {
    $errors = $null
    [System.Management.Automation.Language.Parser]::ParseFile(
        $_.FullName,
        [ref]$null,
        [ref]$errors
    ) | Out-Null
    if ($errors.Count) { throw $errors }
}
```

无副作用的 daemon 冒烟测试：

```powershell
& .\skill\scripts\invoke.ps1 `
    -Session "kimi-webbridge-pro-smoke" `
    -Action "list_tabs"
```

Bash 调用：

```bash
./skill/scripts/invoke.sh \
  --session kimi-webbridge-pro-smoke \
  --action list_tabs
```

大型页面快照：

Windows：

```powershell
# 精简输出，适合定位输入框、按钮和链接
py -3 .\skill\scripts\snapshot.py --session demo --auto
py -3 .\skill\scripts\snapshot.py --session demo --mode compact

# 完整快照保存到指定文件；--path/--file 也是 --output 的别名
py -3 .\skill\scripts\snapshot.py --session demo --mode file --output .\snapshot.json
```

Linux / macOS：

```bash
# 精简输出，适合定位输入框、按钮和链接
python3 ./skill/scripts/snapshot.py --session demo --auto
python3 ./skill/scripts/snapshot.py --session demo --mode compact

# 完整快照保存到指定文件；--path/--file 也是 --output 的别名
python3 ./skill/scripts/snapshot.py --session demo --mode file --output ./snapshot.json
```

Windows 应使用 `py -3` 或 `py` 启动 Python，不要假定存在 `python3` 命令。

Doctor 自检：

```powershell
py -3 .\skill\scripts\doctor.py --wait-connected 20
```

跨平台截图与等待：

```powershell
py -3 .\skill\scripts\screenshot.py --session demo
py -3 .\skill\scripts\wait_for.py --session demo `
  --url-contains "example.com" --timeout 10
py -3 .\skill\scripts\wait_for.py --session demo `
  --visible-text "已保存" --timeout 10
```

回归测试：

```powershell
py -3 -m unittest discover -s tests -v
```

## 已知限制

- PowerShell helper 目前以 Windows 为主；协议本身可在其他平台通过 HTTP 调用
- Python helpers 需要 Python 3；Bash helper 需要 Bash、curl 和 Python 3（用于 UTF-8/BOM 与 JSON object 预校验）
- 合成点击和输入无法满足要求 `event.isTrusted` 的网站
- 顶层页面操作不能直接访问跨域 iframe 内容
- 浏览器可能拦截站点尝试打开的弹窗或新标签页
- `find_tab` 选择的是 WebBridge session 内的目标，不保证切换浏览器可见焦点；独立标签页应使用独立 session
- `find_tab active:true` 不能配合 `https://*/*` 可靠发现未知的当前标签页；应提供已知 URL/域名并核对快照
- `fill` 对 `contenteditable` 仍是纯文本替换，不提供粗体、斜体或范围级富文本语义
- 已检查的扩展 1.11.6 仍可能因选择错误的原生 setter 而无法填写 framework-controlled textarea；根修复在上游，受限 fallback 见 `protocol.md`
- `navigate` 的 30 秒加载等待、超时后是否返回/登记 `tabId` 由上游 daemon/扩展决定；helpers 预留 45 秒仅用于完整接收其结果
- `upload` 的 CDP `-32000 Not allowed` 需要先对齐 daemon/扩展版本；同版本仍失败属于上游能力限制
- `mouse_click`、`key_type`、`send_keys` 和通用 `cdp` 取决于 daemon/扩展版本，其中 `cdp` 属于高权限高级能力
- daemon 和扩展升级后，响应协议可能发生变化，需要重新实测

## 贡献

提交修改前请保持以下分层：

1. 脚本只保留帮助理解意图的最小注释
2. `SKILL.md` 只写 Agent 必须执行的步骤和常见问题
3. 安装步骤和浏览器客户端渠道进入 `setup.md`
4. 协议细节进入 `protocol.md`
5. 生命周期与恢复流程进入 `operations.md`
6. 原理和设计原因进入 `how-it-works.md`

涉及 daemon 协议的改动应通过真实请求验证，不能只依据旧文档推断。
