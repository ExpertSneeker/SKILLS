# 安装

当前验证范围与已知限制见 [validation.md](validation.md)。四图已完成原位编辑/替换实机测试，按仓库的目录联接方式安装。

在仓库 README 的 Skill 路由加入 `image-to-editable-psd`，并在 Windows 仓库根运行：

```powershell
$psdSkillSource = (Resolve-Path -LiteralPath '.\image-to-editable-psd').Path
$psdSkillEntry = Join-Path $env:USERPROFILE '.agents\skills\image-to-editable-psd'
if (Test-Path -LiteralPath $psdSkillEntry) {
    Get-Item -LiteralPath $psdSkillEntry | Select-Object FullName, LinkType, Target
    # 核对现有指向；不要覆盖或递归删除真实目录。
} else {
    New-Item -ItemType Junction -Path $psdSkillEntry -Target $psdSkillSource
}
```

重新打开会话，确认技能目录可发现；显式调用 `$image-to-editable-psd`，或使用“把这张图片转为可编辑 PSD”自然语言。自动发现由 agents/openai.yaml 的 allow_implicit_invocation 配置开启。

不要把 output 内的 PSD、生成素材、输入附件或大体积 QA 图复制到技能目录。
