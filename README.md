# SKILLS

## 首次安装 ecom-img

复制给 Codex 即可。首次安装会把[规划模式下的提问与等待规则](#推荐配置)加入当前用户的全局配置，适用于所有项目。

```text
请按 https://github.com/ExpertSneeker/SKILLS 的 README 安装并验证 ecom-img（含全局规划规则）。
```

## 更新 ecom-img

已安装的用户复制下面这句。更新会同步配套组件和依赖，保留个人配置及本地修改。

```text
请按 https://github.com/ExpertSneeker/SKILLS 的 README 更新并验证 ecom-img，保留个人配置。
```

两种操作都默认执行[轻量验证](#轻量验证)，不读取商品素材，不启动子代理，不调用生图服务。

## 给 Codex 的执行说明

只处理用户指定的操作。安装或更新范围包括 `ecom-img`、配套的实拍初始化 Skill、商品图子代理和所需依赖。保留其他 Skill、角色和全局设置。

### 首次安装流程

1. 检查 Git 和 GitHub 访问权限，缺少 Git 时先安装。将 `https://github.com/ExpertSneeker/SKILLS.git` 的默认分支克隆到固定的可写目录，例如 `~/SKILLS`。已有同源仓库时复用，目标目录另有用途时另选空目录。安装后保留仓库，目录链接依赖它。
2. 按[环境与组件](#环境与组件)安装缺失项。同名入口指向正确或内容一致就复用，指向其他来源或内容冲突时保留原文件并说明。已有完整安装时只验证，不切换版本。
3. 自动应用[推荐配置](#推荐配置)，执行[轻量验证](#轻量验证)，按实际结果回复一句话。

### 更新流程

1. 从 `~/.agents/skills/ecom-img` 的实际指向定位仓库，确认远端对应 `ExpertSneeker/SKILLS`。记录当前提交，检查分支和本地修改。找不到安装来源时保留现有文件，说明缺少的信息。
2. 用 `git fetch` 获取远端最新提交，识别远端默认分支。当前分支对应默认分支且可安全快进时，使用 `git merge --ff-only <远端名>/<默认分支>` 合入该版本。若分支已分叉、存在未发布提交或更新会覆盖本地改动，保留现场并说明原因。不要强制重置、清理或推送用户仓库。
3. 重新读取目标版本的 README 和 Skill 说明，按[环境与组件](#环境与组件)补齐依赖、链接和新增角色。已正确链接的文件随仓库更新。复制安装的文件只有在与更新前仓库版本一致时才替换，个人修改保留并提示。按[推荐配置](#推荐配置)补齐缺失规则，尊重用户明确选择的跳过项。
4. 确认本地提交与目标版本一致，再执行[轻量验证](#轻量验证)。已是最新版也要完成检查，避免遗漏依赖。

### 环境与组件

- **运行环境**　检查 Python 和 pip，缺少时按系统环境补齐。推荐 Python 3.10+，用同一解释器检查 Pillow 及当前版本的其他依赖。优先使用用户级或独立环境，例如 `python -m pip install Pillow`。实际生图默认需要 Codex 的自定义子代理和内置 ImageGen 能力，第三方服务按需配置。
- **Skill**　读取 [ecom-img](ecom-img/SKILL.md) 和 [init-2560px-images](init-2560px-images/SKILL.md)。在 `~/.agents/skills/` 下分别建立指向仓库同名目录的链接。Windows 使用目录联接（Junction），macOS 和 Linux 使用符号链接。
- **子代理**　将 [agents/codex/](agents/codex/) 下商品图工作流使用的角色（当前为 `product_image_*.toml`）逐个链接到 `$CODEX_HOME/agents/`，未设置 `CODEX_HOME` 时使用 `~/.codex/agents/`。文件链接不可用时仅复制所需文件。模型和推理强度以当前版本的角色定义为准。

### 轻量验证

安装和更新完成前均执行以下本地检查。发现缺失项时先补齐，再复查受影响的项目。

1. 确认两个 Skill 入口均可访问，`SKILL.md` 的名称和实际指向正确。按本次安装版本核对商品图角色的文件、名称和 TOML 语法。
2. 读取生效的全局指令文件，确认推荐规则完整且没有重复。若用户明确跳过，保持原配置。
3. 在仓库根目录执行下方命令，将 `python` 替换为安装所用的解释器。确认两条命令均正常退出。若当前版本另有商品图主脚本，也检查它的无副作用帮助入口。

```sh
python -B -X utf8 -c "from PIL import Image, ImageOps; print(Image.Resampling.LANCZOS)"
python -B -X utf8 init-2560px-images/scripts/prepare_product_photos.py --help
```

验证仅覆盖本地文件、依赖和脚本启动。完成后只回复一句话，按实际情况说明结果。若有冲突、跳过项或失败，指出具体项目，避免误报成功。

- 安装成功示例　「ecom-img 已安装并通过本地验证，全局规划模式已设置为提问后等待明确回复。」
- 更新成功示例　「ecom-img 已更新至 `<短提交号>` 并通过本地验证，个人配置已保留。」
- 已是最新版示例　「ecom-img 已是最新版，本地验证通过。」

## 推荐配置

首次安装时自动应用以下规则，更新时仅补齐缺失项。它会影响当前用户所有项目的规划模式，使 Codex 在提出需要回答的问题后等待明确回复。用户明确要求跳过时，保留原有全局配置。

- **确定文件。** 使用 `CODEX_HOME` 指定的目录，未设置时使用 `~/.codex`。按 [Codex 全局指令加载顺序](https://developers.openai.com/codex/guides/agents-md/)，默认写入 `AGENTS.md`。若该目录已有非空的 `AGENTS.override.md`，只写入这份优先生效的文件。不要新建覆盖文件或修改项目目录中的配置。
- **保留已有内容。** 文件不存在时以 UTF-8 创建。已有文件时只在末尾另起一节，原样追加下方代码块内的内容，不包含代码围栏。保留原有文本和换行格式。
- **避免重复。** 已有相同规则时跳过写入。若同名章节内容不同或已有规则与之冲突，保留原文并报告冲突。

```markdown
## Plan mode（规划模式）下的提问与等待

- 在规划模式中，凡向用户提出需要回答的问题，提问后立即暂停规划，等待用户明确回复。可将多个问题编号后一次提出。
- 优先使用会暂停并等待用户作答的同步提问工具。如果只有异步提问工具或无法确定工具是否会等待，直接在普通聊天回复中列出问题和选项，然后结束本轮，等用户回复后再继续。
- 不得用计时或短暂休眠代替等待。超时、沉默、预选项、推荐项和工具返回的 accepted 均不代表用户已作答或授权。
- 用户只回答部分问题时，仅追问未解决的部分。除非用户明确授权自行决定，否则在问题全部解决前，不得自行假设答案、提交最终计划（含 proposed_plan）、请求实施或开始执行。
```

## 安装后开始使用

在商品目录打开新会话。首次处理原始实拍时，先发送 `使用 $init-2560px-images 初始化当前商品的实拍图。` 已有有效清单可跳过。随后可发送 `使用 $ecom-img，按当前目录的需求表规划 TEMU 主副图，暂不生图。` 平台按实际需求替换。

配置说明见 Codex 官方文档中的 [Skills](https://developers.openai.com/codex/skills/) 和 [Subagents](https://developers.openai.com/codex/subagents/)。

## Skill 路由

- [image-to-editable-psd](image-to-editable-psd/SKILL.md)：将 PNG/JPG 商品图、海报或拼图重建为原生文字、矢量形状、独立嵌入式智能对象和补全背景；使用本地 Photoshop UXP 脚本（支持环境/字体/主体探测、原生修补、多图批处理与中断恢复）验证编辑、重开、像素保护与遮挡关系。
- [ecom-img](ecom-img/SKILL.md)：用需求表与登记的产品实拍，规划／编写提示词、生成 Amazon、TEMU 或乐天（Rakuten）成套商品图片，或恢复已有调用。仅规划不调用生图、不初始化、不创建或修改生产状态；事实不完整的提示词是草案。
- [init-2560px-images](init-2560px-images/SKILL.md)：用户明确调用时，使用预处理脚本从 JPG/JPEG/PNG 原图建立 2560px 副本与清单。它保持显式调用；ecom-img 缺清单时不得自动补建或读取原图。
- [codex-imagegen](codex-imagegen/SKILL.md)：任何非 Codex 的 Harness/Model 在需要生成或编辑位图且用户未指定其他工具时，默认调用本机 Codex CLI 的内置 `image_gen`。Codex 自身禁止使用本 Skill。
- [human-realism-repair](human-realism-repair/SKILL.md)：仅用 Codex 内置 `image_gen` 处理 AI 人物图：按具体的长相描述重新生成头部（脸与发型），修复清楚可见的肢体结构错误，其余画面保持不变。每张图冻结三版不同的提示词，由三个全新 `human_image_repairer` 各生成一版；主 Agent 保存到原图同目录下的 `人物修复` 并逐版验图。

ecom-img 以买家要解决的问题组织整套图片。先按表头、图号与关联参考确认件数、颜色、画法和可见证据，再按图生成。验收涵盖透视、形状与完整、相对尺寸、结构和用途证据，并可指定文案、标注、颜色或适配专项。默认三版，每版最多两次验收重生、一次技术替补。工作区隔离，结果不明时不重复提交。详见[运行手册](ecom-img/references/runtime.md)与[验收规则](ecom-img/references/generation-workflow.md)。TODO 仅保留历史决策和未决事项。

本地脚本需要 Python 3.10+ 与 Pillow。运行 `python -X utf8 -m unittest discover -s ecom-img/scripts` 做离线回归，`python -X utf8 ecom-img/scripts/stress_ecom.py --figures 72 --mode hybrid --faults` 做 216 版合成回执与故障恢复压力测试。测试使用临时目录，不调用生成服务。工作区断点可以在压缩或中断后恢复进度，不能清除宿主的会话历史。

## 其他 Skill 与手动安装

下面的示例面向需要手动配置多个 Skill 的用户。单独安装 `ecom-img` 时，完成上面的首次安装步骤即可。

### Skill 安装位置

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

### 自定义 SubAgent

角色定义及默认模型见 [agents/codex/](agents/codex/) 下的 TOML 文件。只安装商品图工作流时，按上文逐个安装所需角色。

| Agent | 模型 | 推理强度 |
| --- | --- | --- |
| `product_image_planner`（复杂方案按需一次） | `gpt-6.3-astra` | `low` |
| `product_image_creator` | `gpt-6-luna` | `medium` |
| `product_image_inspector` | `gpt-6.1-terra` | `medium` |
| `product_image_cataloger`（大批量替代 inspector，分组暂存） | `gpt-6.1-terra` | `medium` |
| `product_image_reviewer` | `gpt-6.1-terra` | `high` |
| `human_image_repairer` | `gpt-6.1-terra` | `medium` |

如需加载仓库的**全部角色**，且个人 `agents` 目录尚不存在，可在仓库根目录执行下方对应命令。已有目录时保留其内容，逐个添加需要的角色。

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
  printf '%s\n' 'agents 已存在，请保留原目录，按需逐个安装角色。' >&2
fi
```

链接整个 `agents` 目录后，通过个人目录创建或编辑角色也会改变本地仓库。移动仓库后需重建链接。

## 维护

- 待办：[TODO.md](TODO.md)
- 归档Skill：[Archive/](Archive/)
