# Orchestrate V2.1FlashDeepSeek

Orchestrate V2.1FlashDeepSeek 是一个独立的通用优化与决策讨论框架，继承 Orchestrate V2Flash 的双边验证机制，但不导入、不修改原 V2Flash 或 V2 运行时。

[English README](README.md)

## 核心协议

框架固定使用四步双边验证：

1. DeepSeek 先提出一个具体、可验证的方案。
2. Codex 挑战关键假设，并提出替代路线。
3. DeepSeek 回应质疑、修正方案并给出最终推荐。
4. V2.1FlashDeepSeek 生成决策简报，明确指出可行路径及带来的好处。

最终回应必须包含以下固定章节：

```text
## 可行路径
## 带来的好处
## 证据计划
## 兜底方案
## 停止条件
## 挑战回应
```

框架会将这些章节提取到 `decision-brief.md`。如果缺少章节，决策简报和机器证据都会明确标记。

## 框架能力

- 双边提案、挑战和修正。
- 明确给出可行路径及预期好处。
- 轻量串行 DAG 验证。
- Codex 和 DeepSeek 双 agent 配置。
- Windows 长提示文件传输。
- 原子写、任务锁和可恢复状态。
- 确定性机器门禁。
- JSON 任务状态、证据和 Markdown 报告。

## 新主机要求

新主机需要先安装：

- Windows PowerShell 5.1+ 或 PowerShell 7+。
- Python 3.10+。
- Codex CLI，并完成登录认证。
- DeepSeek Harness（DSH），并完成登录认证。

默认 DSH 路径：

```text
%APPDATA%\DSH Desktop\host-commands\desktop\bin\dsh.cmd
```

如果 DSH 安装在其他位置，请修改 `config\agents.json`。

## 安装和运行

```powershell
git clone https://github.com/mtj5576-tech/orchestrate-v2.1-flash-.git
Set-Location .\orchestrate-v2.1-flash-
pwsh -ExecutionPolicy Bypass -File .\bootstrap.ps1
.\run.ps1 doctor
```

运行 mock 验证：

```powershell
.\verify.ps1
.\run.ps1 discuss --brief-file examples\decision_brief.md --mock
```

运行真实双边决策讨论：

```powershell
.\run.ps1 discuss --brief-file examples\decision_brief.md --constraints "预算和时间有限，7天内决定"
```

也可以直接传入简报：

```powershell
.\run.ps1 discuss "评估这条优化路径是否值得执行。" --constraints "一个人执行，7天决策窗口"
```

## 命令

```text
doctor        检查 Codex 和 DeepSeek 命令。
discuss       执行提案、挑战、回应并生成决策简报。
run           运行单个任务 JSON。
run-plan      运行串行 DAG 计划。
plan          让 Codex 生成计划。
orchestrate   创建或载入计划并执行。
status        查看任务状态。
report        生成 Markdown 报告。
```

## 输出目录

```text
bus/
  discussions/  提案、挑战、回应和决策简报
  tasks/        任务状态
  evidence/     机器门禁和证据
  logs/         stdout、stderr 和综合日志
  prompts/      完整任务提示
  plans/        生成的计划
  artifacts/    任务产物
```

## 使用边界

适合：

- 比较多个可执行路径。
- 在投入资源前挑战关键假设。
- 明确证据、收益、兜底和停止条件。
- 为视频、软件、产品、研究、运营或市场任务做轻量决策。

不适合：

- 视频渲染或远程媒体任务执行器。
- 正式发布链的替代品。
- 高风险部署、权限或资金执行系统。

## 许可证

MIT，详见 `LICENSE`。
