# SKILLS

## 首次安装 ecom-img

把下面这句话发给 Codex。首次安装会添加一组适用于所有项目的全局规划规则，具体内容见[推荐配置](#推荐配置)。

```text
请按 https://github.com/ExpertSneeker/SKILLS 的 README 安装 ecom-img 并应用全局规划规则。
```

### 给 Codex 的安装说明

收到首次安装请求后，直接完成以下步骤。只安装电商商品图工作流及其依赖，保留用户已有的配置和文件。已有安装只检查，不执行更新。

1. **获取仓库。** 检查 Git 和 GitHub 访问权限，缺少 Git 时先安装。将 `https://github.com/ExpertSneeker/SKILLS.git` 的默认分支克隆到用户可写的固定目录，例如 `~/SKILLS`。已有同源仓库时直接复用。若目标目录另有用途，另选空目录。安装后保留仓库，目录链接依赖它。
2. **准备环境。** 检查 Python 和 pip，缺少时按系统环境补齐。推荐 Python 3.10+，用同一解释器检查 Pillow 及当前脚本的其他依赖。缺包时优先在用户级或独立环境安装，例如 `python -m pip install Pillow`。记录解释器路径。默认生图需要 Codex 的自定义子代理和内置 ImageGen 能力。第三方生图服务按需配置。
3. **安装 Skill。** 读取当前版本的 [ecom-img](ecom-img/SKILL.md) 和 [init-2560px-images](init-2560px-images/SKILL.md)。在 `~/.agents/skills/` 下分别建立指向仓库同名目录的链接。Windows 使用目录联接（Junction），macOS 和 Linux 使用符号链接。无需把整个仓库放进 Skill 目录。
4. **安装子代理。** 从 [agents/codex/](agents/codex/) 选取商品图工作流使用的角色（当前为 `product_image_*.toml`），逐个链接到 `$CODEX_HOME/agents/`，未设置 `CODEX_HOME` 时使用 `~/.codex/agents/`。文件链接不可用时仅复制所需文件。角色、模型与推理强度以本次安装版本的 TOML 为准，保留其他角色和全局设置。
5. **应用全局规划规则。** 按下方[推荐配置](#推荐配置)自动写入当前用户的 Codex 全局指令文件。保留已有规则，不重复追加。
6. **完成安装。** 默认跳过单独的验证流程。全部成功时只回复下方一句话。若用户选择跳过全局配置、遇到冲突或有未完成项，改用一句话说明实际结果。

> ecom-img 已安装，Codex 全局配置已包含「规划模式提问后等待明确回复」的规则。

遇到同名安装入口，指向正确或内容一致就复用。若指向其他目录或内容不同，保留原文件并报告冲突。安装期间不读取商品素材、不初始化图片、不调用生图服务。

## 推荐配置

首次安装时自动应用以下规则。它会影响当前用户所有项目的规划模式，使 Codex 在提出需要回答的问题后等待明确回复。用户明确要求跳过时，保留原有全局配置。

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

### 安装后开始使用

在商品目录打开新会话。首次处理原始实拍时，先发送 `使用 $init-2560px-images 初始化当前商品的实拍图。` 已有有效清单可跳过。随后可发送 `使用 $ecom-img，按当前目录的需求表规划 TEMU 主副图，暂不生图。` 平台按实际需求替换。

配置说明见 Codex 官方文档中的 [Skills](https://developers.openai.com/codex/skills/) 和 [Subagents](https://developers.openai.com/codex/subagents/)。

<details>
<summary>可选的离线检查（仅在用户要求验证时执行）</summary>

在仓库根目录运行，`python` 替换为实际解释器。

```sh
python -B -X utf8 -c "from PIL import Image, ImageOps; print(Image.Resampling.LANCZOS)"
python -B -X utf8 init-2560px-images/scripts/prepare_product_photos.py --help
```

</details>

## Skill 路由

- [ecom-img](ecom-img/SKILL.md)：用需求表与登记的产品实拍，规划／编写提示词、生成 Amazon、TEMU 或乐天（Rakuten）成套商品图片，或恢复已有调用。仅规划不调用生图、不初始化、不创建或修改生产状态；事实不完整的提示词是草案。
- [init-2560px-images](init-2560px-images/SKILL.md)：用户明确调用时，使用预处理脚本从 JPG/JPEG/PNG 原图建立 2560px 副本与清单。它保持显式调用；ecom-img 缺清单时不得自动补建或读取原图。
- [codex-imagegen](codex-imagegen/SKILL.md)：任何非 Codex 的 Harness/Model 在需要生成或编辑位图且用户未指定其他工具时，默认调用本机 Codex CLI 的内置 `image_gen`。Codex 自身禁止使用本 Skill。
- [human-realism-repair](human-realism-repair/SKILL.md)：仅用 Codex 内置 `image_gen` 处理 AI 人物图：按具体的长相描述重新生成头部（脸与发型），修复清楚可见的肢体结构错误，其余画面保持不变。每张图冻结三版不同的提示词，由三个全新 `human_image_repairer` 各生成一版；主 Agent 保存到原图同目录下的 `人物修复` 并逐版验图。

ecom-img 的生成模式需具备需求表、真实尺寸、有效清单及适用的颜色、平台、视觉与工具合同。三版分别直出交付，不验图、不选 FINAL；来源与文件完整性仍须确认。TODO 仅作历史决策与未决事项记录，不作为运行指令。

## 其他 Skill 与手动安装

下面的示例面向需要手动配置多个 Skill 的用户。单独安装 `ecom-img` 时，完成上面的首次安装步骤即可。

### Skill 安装位置

四个 Skill 分别链接到 `~/.agents/skills/ecom-img`、`~/.agents/skills/init-2560px-images`、`~/.agents/skills/codex-imagegen` 和 `~/.agents/skills/human-realism-repair`，目标是本仓库对应目录；不再在 `~/.codex/skills` 中建立这些入口。`codex-imagegen` 还需要暴露给 Claude Code 与 Gemini/Antigravity，按 [codex-imagegen/references/installation.md](codex-imagegen/references/installation.md) 建立额外链接。

Windows PowerShell 在仓库根目录执行，使用目录联接（Junction）。若目标已存在，先核对内容与链接指向，不覆盖真实目录：

```powershell
$skillRoot = Join-Path $env:USERPROFILE '.agents\skills'
New-Item -ItemType Directory -Path $skillRoot -Force | Out-Null
New-Item -ItemType Junction -Path (Join-Path $skillRoot 'ecom-img') -Target (Resolve-Path .\ecom-img).Path
New-Item -ItemType Junction -Path (Join-Path $skillRoot 'init-2560px-images') -Target (Resolve-Path .\init-2560px-images).Path
New-Item -ItemType Junction -Path (Join-Path $skillRoot 'human-realism-repair') -Target (Resolve-Path .\human-realism-repair).Path
```

macOS / Linux 对应建立 `~/.agents/skills/<Skill 名称>` 到仓库同名目录的软链接。迁移旧安装时，将 `.codex/skills` 中这些旧链接移出加载目录；不要删除其指向的 Skill 源文件。

### 自定义 SubAgent

角色定义及默认模型见 [agents/codex/](agents/codex/) 下的 TOML 文件。只安装商品图工作流时，按上文逐个安装所需角色。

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
