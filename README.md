# 执行不准时烦死
方案二：使用外部定时器触发（100% 准时，终极方案）
1. 在你的 .yml 文件中，添加 workflow_dispatch 触发器（允许外部/手动触发）：
2. 使用免费的外部定时网站（如 Cron-job.org 或 Google Cloud Scheduler），让它们在北京时间 00:30 准时向 GitHub 发送一个 API 请求，去触发这个 Action。由于 API 触发是即时响应的，完全不需要在本地排队，基本能做到秒级启动。

## 🚀 临时解决方案：使用 GitHub CLI 批量触发

本方案通过 Windows PowerShell 环境，利用 GitHub 官方命令行工具（GitHub CLI）批量激活当前仓库下的所有 `run_` 开头的工作流。

### 1. 前置准备
在 Windows 终端中安装 **GitHub CLI** 并完成登录授权。

```powershell
# 1. 使用 winget 安装 GitHub CLI
winget install --id GitHub.cli

# 2. 验证安装并使用绝对路径进行账号登录授权（根据提示在浏览器完成授权）
& "C:\Program Files\GitHub CLI\gh.exe" auth login
```

### 2. 一键批量触发脚本
打开 PowerShell 并切换到当前项目根目录下（例如 `D:\Code\autoScript`），复制并运行以下脚本：

```powershell
# 定义你要触发的工作流文件名列表
$workflows = @(
    "run_ai_checkin.yml",
    "run_baidu_task.yml",
    "run_gm_daily_checkin.yml",
    "run_qdjob-daily.yml"
)

# 循环一键触发所有工作流
foreach ($wf in $workflows) {
    Write-Host "正在手动触发工作流: $wf ..." -ForegroundColor Cyan
    & "C:\Program Files\GitHub CLI\gh.exe" workflow run $wf --ref main
}
```