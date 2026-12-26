# SKILLS

Codex Skill集合。

## Skill 路由

- [image-to-editable-psd](image-to-editable-psd/SKILL.md)：将 PNG/JPG 商品图、海报或拼图重建为原生文字、矢量形状、独立嵌入式智能对象和补全背景；使用本地 Photoshop UXP 脚本（支持环境/字体/主体探测、原生修补、多图批处理与中断恢复）验证编辑、重开、像素保护与遮挡关系。
- [ecom-img](ecom-img/SKILL.md)：用需求表与登记的产品实拍，规划／编写提示词、生成 Amazon、TEMU 或乐天（Rakuten）成套商品图片，或恢复已有调用。仅规划不调用生图、不初始化、不创建或修改生产状态；事实不完整的提示词是草案。
- [init-2560px-images](init-2560px-images/SKILL.md)：用户明确调用时，使用预处理脚本从 JPG/JPEG/PNG 原图建立 2560px 副本与清单。它保持显式调用；ecom-img 缺清单时不得自动补建或读取原图。
- [codex-imagegen](codex-imagegen/SKILL.md)：任何非 Codex 的 Harness/Model 在需要生成或编辑位图且用户未指定其他工具时，默认调用本机 Codex CLI 的内置 `image_gen`。Codex 自身禁止使用本 Skill。
- [human-realism-repair](human-realism-repair/SKILL.md)：仅用 Codex 内置 `image_gen` 处理 AI 人物图：按具体的长相描述重新生成头部（脸与发型），修复清楚可见的肢体结构错误，其余画面保持不变。每张图冻结三版不同的提示词，由三个全新 `human_image_repairer` 各生成一版；主 Agent 保存到原图同目录下的 `人物修复` 并逐版验图。

ecom-img 以买家要解决的问题组织整套图片。先按表头、图号与关联参考确认件数、颜色、画法和可见证据，再按图生成。验收涵盖透视、形状与完整、相对尺寸、结构和用途证据，并可指定文案、标注、颜色或适配专项。默认三版，每版最多两次验收重生、一次技术替补。工作区隔离，结果不明时不重复提交。详见[运行手册](ecom-img/references/runtime.md)与[验收规则](ecom-img/references/generation-workflow.md)。TODO 仅保留历史决策和未决事项。

本地脚本需要 Python 3.10+ 与 Pillow。运行 `python -X utf8 -m unittest discover -s ecom-img/scripts` 做离线回归，`python -X utf8 ecom-img/scripts/stress_ecom.py --figures 72 --mode hybrid --faults` 做 216 版合成回执与故障恢复压力测试。测试使用临时目录，不调用生成服务。工作区断点可以在压缩或中断后恢复进度，不能清除宿主的会话历史。

## Skill 安装位置

五个 Skill 分别链接到 `~/.agents/skills/ecom-img`、`~/.agents/skills/init-2560px-images`、`~/.agents/skills/codex-imagegen`、`~/.agents/skills/human-realism-repair` 和 `~/.agents/skills/image-to-editable-psd`，目标是本仓库对应目录；不再在 `~/.codex/skills` 中建立这些入口。`codex-imagegen` 还需要暴露给 Claude Code 与 Gemini/Antigravity，按 [codex-imagegen/references/installation.md](codex-imagegen/references/installation.md) 建立额外链接。

Windows PowerShell 在仓库根目录执行，使用目录联接（Junction）。若目标已存在，先核对内容与链接指向，不覆盖真实目录：

```powershell
$skillRoot = Join-Path $env:USERPROFILE '.agents\skills'
New-Item -ItemType Directory -Path $skillRoot -Force | Out-Null
New-Item -ItemType Junction -Path (Join-Path $skillRoot 'ecom-img') -Target (Resolve-Path .\ecom-img).Path
New-Item -ItemType Junction -Path (Join-Path $skillRoot 'init-2560px-images') -Target (Resolve-Path .\init-2560px-images).Path
New-Item -ItemType Junction -Path (Join-Path $skillRoot 'human-realism-repair') -Target (Resolve-Path .\human-realism-repair).Path
New-Item -ItemType Junction -Path (Join-Path $skillRoot 'image-to-editable-psd') -Target (Resolve-Path .\image-to-editable-psd).Path
```

macOS / Linux 对应建立 `~/.agents/skills/<Skill 名称>` 到仓库同名目录的软链接。迁移旧安装时，将 `.codex/skills` 中这些旧链接移出加载目录；不要删除其指向的 Skill 源文件。

## 自定义 SubAgent

定义统一维护在 [agents/codex/](agents/codex/)，通过 `~/.codex/agents` 加载，可供不同商品任务和人物修复使用：

| Agent | 模型 | 推理强度 |
| --- | --- | --- |
| `product_image_planner`（复杂方案按需一次） | `gpt-6.3-astra` | `low` |
| `product_image_creator` | `gpt-6-luna` | `medium` |
| `product_image_inspector` | `gpt-6.1-terra` | `medium` |
| `product_image_cataloger`（大批量替代 inspector，分组暂存） | `gpt-6.1-terra` | `medium` |
| `product_image_reviewer` | `gpt-6.1-terra` | `high` |
| `human_image_repairer` | `gpt-6.1-terra` | `medium` |

克隆仓库后，在仓库根目录执行以下命令安装。若目标 `agents` 目录已存在，先备份并合并其中的定义，再移开原目录；以下命令不会覆盖现有目录。

Windows PowerShell 使用目录联接（Junction），无需管理员权限：

```powershell
$agentSource = (Resolve-Path .\agents\codex).Path
$codexRoot = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE '.codex' }
New-Item -ItemType Directory -Path $codexRoot -Force | Out-Null
New-Item -ItemType Junction -Path (Join-Path $codexRoot 'agents') -Target $agentSource
```

macOS / Linux 使用目录软链接：

```sh
codex_root="${CODEX_HOME:-$HOME/.codex}"
mkdir -p "$codex_root"
if [ ! -e "$codex_root/agents" ] && [ ! -L "$codex_root/agents" ]; then
  ln -s "$PWD/agents/codex" "$codex_root/agents"
else
  printf '%s\n' 'agents 已存在，请先备份、合并并移开原目录。' >&2
fi
```

安装后开启新的 Codex 会话加载角色。后续直接编辑仓库中的 TOML；通过个人目录修改也会写入同一份文件。整个个人 `agents` 目录均指向此仓库，新增定义也会保存在这里；仓库移动或删除后需要重建链接。分发时提交 TOML 源文件，接收者在本机创建链接。

## 维护

- 待办：[TODO.md](TODO.md)
- 归档Skill：[Archive/](Archive/)
