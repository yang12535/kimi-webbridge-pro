# Kimi WebBridge Pro 的工作原理

> **仅供人类维护者阅读。高度耗费上下文，不推荐 agent 在正常任务中查看。**
>
> Agent 执行浏览器任务时只需要阅读 `SKILL.md`，并按需查看
> `protocol.md` 或 `operations.md`。本文解释设计原因，而不是提供操作步骤。

## 它解决的是什么问题

普通网页搜索面对的是公开互联网。Kimi WebBridge 面对的是用户正在使用的真实浏览器：

- 已登录的网站
- 用户现有的 Cookie 和会话
- 已打开的标签页
- 浏览器扩展提供的页面控制能力

因此，它不是搜索引擎，也不是一个独立浏览器。它是一条连接 agent、电脑上的本地
daemon、浏览器扩展和真实标签页的桥。

```text
Agent
  |
  | HTTP JSON commands
  v
Local daemon :10086
  |
  | extension connection
  v
Browser extension
  |
  v
Real browser tabs and logged-in sessions
```

## 为什么需要本地 daemon

Agent 不直接调用浏览器扩展。它向 `127.0.0.1:10086` 发送结构化命令，本地 daemon
负责转发、维护 session，并统一返回结果。

这样做有几个好处：

- agent 不需要理解浏览器扩展内部通信协议
- 浏览器和 agent 可以独立升级
- 同一个任务可以通过 session 持续控制同一组标签页
- daemon 可以把截图、PDF 等大数据先落到本地文件，避免塞满上下文

代价是系统存在三个需要同时健康的部分：daemon、扩展、浏览器。`status` 只能证明
前两者是否连接，不能保证具体网站一定接受自动化操作。

## Session 不是浏览器登录会话

WebBridge 的 `session` 是 agent 侧的任务标识，用来关联一组标签页。它不是网站的
登录 session，也不会创建新的浏览器用户配置。

同一个 WebBridge session 应在一个任务中复用，因为动作通常隐式依赖“当前选中的
标签页”。不同任务使用不同 session，可以降低串页和误操作风险。

## 标签页所有权为什么重要

标签页分成两类：

- 用户所有：任务开始前已经存在，通过 `list_browser_tabs` 和 `attach_tab` 借用，或在旧版中通过 `find_tab` 找到
- 任务所有：agent 使用 `navigate` 和 `newTab:true` 创建

这一区分直接决定清理策略。关闭任务创建的标签页通常是合理的；关闭用户原本打开的
页面可能丢失输入内容、阅读位置或其他临时状态。

新版用 `borrowed` 标记借用页。只有 `/status` 声明 `capabilities.tab_lifecycle:1` 时，
才能用 `mark_tab` 保留交付页或待操作页，并用当前 `workId` 完成清理。
旧版默认保留页面。不要用 `close_session` 模拟自动清理，也不要对借用页直接调用 `close_tab`。

## Snapshot 为什么优先于 CSS

`snapshot` 返回页面的可访问性树，并为可交互元素分配 `@e` 引用。它比手写 CSS
选择器更适合 agent：

- 不依赖经常变化的哈希类名
- 带有角色和可读名称，较容易理解页面语义
- 生成的命令更短

这些引用不是永久 ID。页面导航、重新渲染或大幅 DOM 更新后，旧引用可能失效，所以
需要重新 snapshot。

## 为什么点击后页面可能“没有变化”

常见原因并不相同：

- SPA 只替换了页面内容，没有传统整页跳转
- 网站在后台标签页打开了目标
- 浏览器拦截了弹窗或新窗口
- 点中了卡片内部的非主链接区域
- 网站拒绝了合成事件

因此恢复顺序是先检查 URL 和 snapshot，再看标签页列表，最后才判断是否被浏览器
阻止。盲目重复点击可能打开多个页面或产生重复提交。

## 合成事件的边界

`click` 和 `fill` 通常通过页面内 JavaScript 触发 DOM 事件。它们不是操作系统产生的
真实鼠标和键盘事件，因此 `event.isTrusted` 为 false。

大多数内容站点接受这种方式，但银行、验证码、安全确认和部分富文本编辑器可能拒绝。
这是浏览器安全模型的边界，不应该通过伪造或绕过网站保护来解决。

跨域 iframe 也是类似边界。顶层页面脚本不能直接读取另一个来源的 iframe 内容。
合适时可以导航到 iframe 自己的 URL，否则只能说明限制。

## 为什么使用 PowerShell helper

直接在 PowerShell 命令行中手写 JSON 很容易遇到引号、换行和中文编码问题。
`invoke.ps1` 使用对象构造请求并显式发送 UTF-8，减少协议格式错误。

Bash 中也有类似问题，尤其是中文和嵌套 JSON 同时出现时。`invoke.sh` 不依赖 `jq`，
并支持从 UTF-8 JSON 文件读取动作参数。文件输入不是为了改变协议，而是把 shell
转义和字符编码从请求逻辑中分离出去。

截图数据可能很大。不同 daemon 版本可能：

- 直接返回本地文件路径
- 返回 base64 图片数据

`screenshot.py` 和 `screenshot.ps1` 同时兼容两种形式，并统一给 agent 一个本地
文件路径。这也是 `SKILL.md` 不建议直接调用截图动作的原因。

`snapshot` 的问题不同：它返回 JSON，但复杂页面可能有数万字。daemon 当前没有提供
服务端过滤参数，因此 `snapshot.py` 在客户端提供两种选择：

- `compact` 只保留 URL、标题、语义地标和可操作引用
- `file` 原样保存完整响应，Agent 再按任务需要读取局部

这不是丢弃协议能力，而是避免无关页面内容一次性进入上下文。

Python helper 共用 `webbridge_client.py`，因此 UTF-8 输出、HTTP 错误和 daemon 错误
只在一处处理。`wait_for.py` 也只重复观察页面状态，不会替 Agent 重复点击或提交。

## 隐私边界

WebBridge 使用真实浏览器，意味着它可能接触到普通公开网页工具看不到的信息。隐私
风险不只来自“是否上传文件”，还来自读取页面本身：

- snapshot 可能包含私信、订单、地址或内部页面文字
- screenshot 和 PDF 可能保留页面上的个人信息
- network 可能出现 Cookie、Authorization 和接口响应
- evaluate 理论上能够读取页面脚本可访问的存储和表单内容

这些能力不应该被默认使用到最大范围。Pro 版采用最小化原则：只读取完成任务所需的
页面部分，不读取认证材料，不把无关私人内容带回 agent 上下文，不为“以后可能有用”
而保存网络记录或截图。

本地 daemon 位于 loopback 地址，但“本地通信”不代表页面内容永远只停留在电脑上。
当 snapshot、截图文字或网络结果返回给 agent 后，它们会进入当前 AI 会话的处理
范围。因此，敏感程度应按“会被 AI 处理”来判断，而不是仅按 daemon 是否监听本地
端口来判断。

临时截图和 PDF 也是隐私数据。正常做法是任务完成后删除；只有用户明确要求保留时，
才把它们当作交付文件保存。

批量图片提取或下载没有作为默认 helper 提供。它会扩大页面抓取范围，容易把头像、
追踪像素、广告和无关私人图片一并保存，也可能带来版权和存储问题。确有需要时，应先
限定正文区域、文件数量和保留目的，再执行针对性的提取。

通用文章正文提取也没有内置站点选择器表。站点 DOM 变化快，预设选择器容易在不报错
的情况下抓到评论、推荐或隐藏内容。需要正文时，优先使用 snapshot 的完整落盘模式，
再让 Agent 只读取与任务相关的部分。

## 为什么 Pro 版与上游版分开

WebBridge 安装器可能在 `.agents/skills/kimi-webbridge` 更新官方 skill。若直接修改
那个目录，升级可能覆盖本地改动。

`kimi-webbridge-pro` 独立存在，承担跨 Agent 场景下的增强：

- Windows 原生 helper
- Bash/POSIX 调用 helper
- 大型 snapshot 的客户端精简与落盘
- 更严格的标签页所有权
- 新旧截图协议兼容
- 明确的触发边界和失败恢复

上游版本负责随产品发布更新，Pro 版负责本机工作流的稳定性。目录名虽然不同，但两个
skill 同时被一个 Agent 发现时仍可能产生选择歧义；因此新装 daemon 时应
使用官方 installer 的 Windows `-NoSkill` 或 POSIX `--no-skill` 参数，或由用户明确决定保留哪一个。`doctor.py` 只在同一
根目录确实检测到两个 skill 时给出确定告警；跨已知根目录时只给条件式提醒，因为那些
目录也可能属于不同 Agent。它不会自动删除任何副本。

`agents/openai.yaml` 是 OpenAI/Codex 的可选 UI 元数据，不参与 WebBridge 协议。
其他 Agent 可以忽略它，只要能读取 `SKILL.md`、参考文档并执行对应的本地命令即可。

## 维护原则

- `SKILL.md` 只放 agent 完成任务必须知道的内容
- `protocol.md` 记录动作参数和协议约束
- `setup.md` 记录 daemon、浏览器客户端、skill 安装和安装后自检
- `operations.md` 记录状态和故障恢复
- `scripts/` 保持小而确定，只写必要注释
- 本文只解释原理和取舍，不参与日常执行

当 daemon 行为变化时，先通过真实请求验证响应，再更新协议和脚本。不要只依据旧文档
猜测当前实现。
