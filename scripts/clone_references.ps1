# 浅克隆参考项目到 reference/（只读，不提交）。登记表见 reference/README.md。
# QuantsPlaybook 的许可禁止 AI 使用，不在此列表中。
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
$refs = @(
    @{ name = "vnpy";          url = "https://github.com/vnpy/vnpy" },
    @{ name = "backtrader";    url = "https://github.com/mementum/backtrader" },
    @{ name = "rqalpha";       url = "https://github.com/ricequant/rqalpha" },
    @{ name = "hikyuu";        url = "https://github.com/fasiondog/hikyuu" },
    @{ name = "qlib";          url = "https://github.com/microsoft/qlib" },
    @{ name = "akshare-one";   url = "https://github.com/zwldarren/akshare-one" },
    @{ name = "quant-trading"; url = "https://github.com/je-suis-tm/quant-trading" }
)
foreach ($r in $refs) {
    $dest = Join-Path $root "reference/$($r.name)"
    if (Test-Path $dest) {
        Write-Output "$($r.name) 已存在，跳过"
        continue
    }
    git clone --depth 1 $r.url $dest 2>&1 | Out-Null
    $sha = git -C $dest rev-parse HEAD
    Write-Output "$($r.name) $sha"
}
