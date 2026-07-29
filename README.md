# Creator Workspace

Creator Workspace 是面向个人视频创作者的 Windows 本地优先桌面工作台。当前版本已打通音频工作流，并支持把 iPhone 长备忘录保存为可追溯来源文档、拆分审核后批量转为 Inbox 或 Idea。

## 当前能力

- Dashboard：未处理、待转写和失败数量卡片
- Inbox：文本与音频导入、批量转写、播放器、原始/编辑转录、摘要、归档和软删除
- Jobs：真实任务队列、阶段进度、失败、协作式取消、重试和目标跳转
- Ideas：从 Inbox 唯一转换、紧凑双栏查看与编辑、归档、软删除和来源跳转
- Long Notes：粘贴或导入 TXT/Markdown、规则/AI 拆分、批次化重新拆分、审核、合并、再拆分、去重和批量转换
- Search：顶部跨模块全文检索、范围限定、结果跳转，以及 Inbox、Ideas、Long Notes 页面内筛选
- Settings：浅色、深色、跟随系统，并持久化用户选择
- AI / Gemini：Windows 凭据管理器保存 Key、连接测试、动态模型列表和分任务模型配置
- Projects：项目类型、状态、阶段、下一步、阻碍、说明与项目内任务管理
- 多屏工作：当前栏目可通过“新窗口”或 `Ctrl+Shift+W` 独立打开并拖到其他显示器
- 可调阅读布局：Long Notes 顶部区域可向上折叠；Long Notes、Inbox、Ideas、Projects 的多文本区域均可拖动分隔条调整高度
- 数据库：首轮全部核心实体，另预留媒体资产实体
- 恢复策略：启动时把旧 `running` 任务标记为 `interrupted`，不自动重复执行

原始媒体保存在文件系统中，数据库只保存元数据、状态、关系与路径。删除 Inbox 记录不会删除媒体文件。`data/` 下的真实用户数据均被 Git 忽略。

## 环境与安装

推荐 Windows + Python 3.12；Python 3.13 也可使用支持该版本的依赖发行包。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev,transcription]"
```

如果需要 Gemini 摘要 Provider：

```powershell
python -m pip install -e ".[dev,transcription,summary]"
```

复制 `.env.example` 为 `.env` 可调整配置。API Key 不应提交到 Git，也不会写入日志。

## Whisper 配置

```dotenv
WHISPER_MODEL_SIZE=small
WHISPER_DEVICE=auto
WHISPER_COMPUTE_TYPE=auto
# WHISPER_LANGUAGE=
```

模型在第一条任务中延迟加载，随后由同一个 `TranscriptionService` 复用。线程池最大并发为 1，避免重复加载模型和显存竞争。CPU 环境可设置 `WHISPER_DEVICE=cpu`、`WHISPER_COMPUTE_TYPE=int8`；NVIDIA 环境可按 CTranslate2 支持情况选择 CUDA 与计算类型。

取消采用协作式机制：按钮先写入 `cancel_requested`，Worker 在模型加载后、每个 segment 和保存前检查。底层调用尚未返回 segment 时不会强制终止线程，UI 会显示“正在取消”。

## Gemini 与摘要配置

在 `Settings → AI / Gemini` 中填写 API Key。Key 通过系统 Keyring 保存到 Windows 凭据管理器，不写入 SQLite、`.env` 或日志；如果安全存储不可用，界面会明确标记为“仅本次会话”。用户可测试连接、动态加载支持文本生成的模型，并分别指定默认、摘要、长笔记拆分和标题模型。

应用使用官方 `google-genai` SDK。摘要与长笔记 AI 拆分共用统一 Gemini Client，但继续保留各自的 Provider 接口。未配置 Key 时原始数据不改变，并可从提示直接打开 AI 设置。

`ai_call_logs` 只记录任务类型、模型、字符/估算 Token 数、耗时和错误分类，不保存 Key、Prompt、私人正文或完整输出。

摘要 Prompt 集中在 `services/summary_service.py`，要求忠实、不虚构、1–3 句和约 30–100 字。

## 外观主题

在 `Settings → Appearance` 中选择：

- 跟随系统（`system`）
- 浅色（`light`）
- 深色（`dark`）

选择保存于本地 `app_settings`，重启后继续生效。全局 Palette 和 QSS 由 `ui/theme_manager.py` 集中维护，覆盖主要页面、对话框、输入框、表格、菜单、滚动条和音频进度条。

## 从 iPhone 备忘录导入长笔记

当前过渡流程：

```text
iPhone 备忘录 → 全选复制 → Windows Creator Workspace
→ Long Notes → 新建粘贴 → 仅保存原文 / 导入并规则拆分
→ 审核候选片段 → 批量转为 Inbox 或 Idea
```

也可导入 `.txt` 和 `.md`。RTF 暂不解析，界面会提示先转换为 UTF-8 TXT 或 Markdown。本轮不读取 Apple Notes 私有数据库。

每次导入先保存不可被片段编辑覆盖的 `source_documents.raw_content`。片段通过字符偏移映射回原文；AI 只返回结构化 JSON 偏移和建议字段，程序在本地截取原句。如果 AI 返回非法 JSON、重叠/越界偏移或遗漏非空原文，任务会失败并保留错误。

每次重新拆分都会建立新的活动批次，候选片段始终从 1 连续编号。旧的未转换候选会退出当前审核列表；已经转为 Inbox 或 Idea 的内容及其来源关系会完整保留。

Long Notes 支持多篇来源文档同时保持“处理中”状态，并可从来源文档下拉框随时切换。批量接受、放弃以及转 Inbox/Idea 使用后台线程和单事务批处理，不会逐条阻塞界面或反复重排编号。

Inbox 只在音频记录中显示播放器与文件位置控件；纯文本或从长笔记转换来的记录不占用音频操作空间。

默认没有 Gemini Key 时仍可使用规则拆分和手工摘要。配置完成后，同一 Gemini Client 可用于 AI 辅助拆分及批量片段摘要。

## 检索

顶部搜索框使用 `Ctrl+K` 聚焦，可限定全部、Inbox、Ideas、原始笔记或候选片段；结果支持双击或 Enter 跳转原记录。`Ctrl+F` 聚焦当前页面搜索框。

SQLite FTS5 承担统一索引，数据库触发器在创建、编辑、归档、软删除和恢复后同步更新。英文、数字和文件名优先使用 FTS；中文查询同时使用受限的规范化 `LIKE` 补充并合并去重，第一版不宣称语义检索。Settings 中可通过后台 `search_reindex` Job 重建索引。

## 键盘操作

主导航已移到窗口顶部，`Ctrl+1` 至 `Ctrl+7` 可直接切换页面。常用操作包括：

- `Ctrl+N` 新建，`Ctrl+S` 保存，`Ctrl+Enter` 确认或接受，`F5` 刷新
- `Ctrl+K` 全局检索，`Ctrl+F` 当前页面筛选
- 列表中的 `Delete` 删除或放弃，`Enter` 打开、编辑或接受当前项
- Inbox 中 `Space` 播放/暂停，`Ctrl+T` 开始转写
- Long Notes 中 `Alt+Up` / `Alt+Down` 合并相邻候选
- Ideas 中 `Ctrl+Shift+A` 归档
- `Ctrl+Shift+W` 在独立窗口打开当前栏目，用于多屏对照与编辑

顶部的“快捷键”按钮可随时查看速查表。删除与重新生成等不可逆的工作流操作仍会要求确认。

去重分为：

- 规范化文本 SHA-256：阻止完整重复来源文档
- `SequenceMatcher`：提示与现有 Inbox/Idea 的近似重复，不自动删除或合并

## 启动

```powershell
creator-workspace
```

也可以：

```powershell
python -m creator_workspace.main
```

首次启动会自动建立数据库；旧版数据库会自动执行 Alembic 迁移。迁移不会删除旧 `transcript`，而是复制到 `transcript_raw`。

开发环境也可显式执行版本化迁移：

```powershell
alembic upgrade head
```

## 测试

```powershell
pytest
```

无显示器环境下可做 GUI 冒烟测试：

```powershell
$env:QT_QPA_PLATFORM="offscreen"
python -c "from creator_workspace.app import create_application; app, window = create_application([]); print(window.windowTitle())"
```

真实音频手动验证脚本（音频和产生的数据均应位于 Git 忽略目录）：

```powershell
python scripts/manual_audio_validation.py C:\path\to\audio.wav --model tiny
```

脚本验证真实模型加载、后台 Job、转录持久化、原始稿恢复、手动摘要、Idea 来源关系和数据库重启，不把转录全文输出到日志。

长笔记本地验收：

```powershell
python scripts/manual_long_note_validation.py C:\path\to\your-note.txt
```

真实私人备忘录和产生的数据库应放在 `data/` 或其他 Git 忽略目录，不要加入测试 fixture。

## 结构

```text
src/creator_workspace/
├── core/        配置与路径
├── db/          SQLAlchemy 模型、会话、Alembic 迁移
├── services/    Inbox、Idea、来源文档、片段、拆分、转写、摘要与 Job 业务逻辑
├── workers/     单并发非阻塞工作流运行器
└── ui/          Model/View GUI、页面与主窗口
tests/           数据库、Inbox、路径与任务状态测试
data/            本地数据库和媒体工作区（真实内容不入 Git）
```

## 架构边界

MediaSmartIndex 继续独立负责媒体分析和索引生成。Creator Workspace 后续通过容错导入接口读取 Markdown、JSON 或 SQLite 结果，不修改原始索引文件，也不假设所有 Markdown 格式一致。

## 本轮尚未实现

- Projects 与 Tasks 的高级排期、依赖和看板
- MediaSmartIndex Markdown/JSON 导入
- iPhone、云同步、登录和多人协作
- 转录 segment 的时间轴/SRT 展示与导出
- Apple Notes 私有数据库、iOS 快捷指令和自动同步入口
- RTF 富文本解析与附件导入
# Creator Workspace

## 项目创作与多设备文件同步

Settings 的“数据库存储与同步”区域提供两条独立路径：本地 SQLite 数据库路径，以及由 Google Drive、OneDrive 等桌面客户端负责同步的本地云盘目录。Configure 将路径写入 `.env`；数据库路径变更需重启程序后生效。Push 会生成一致的数据库快照并写入云盘目录下的 `creator_workspace.db`，Pull 会先校验云端数据库、备份当前本地数据库，再覆盖本地文件。双向同步会根据上次成功同步的内容指纹判断方向；如果本地和云端都发生变化，会在云盘的 `conflicts/` 中保留两个数据库副本，再让用户选择采用本地、采用云端或暂时保留两份。Pull 完成后应立即重启程序。

Projects 提供项目概览、剧本正文、分镜设计和场景参考四个工作区。所有多行文本框支持 `Ctrl + 鼠标滚轮` 调整字号。

Settings 中可选择 OneDrive、Google Drive Desktop 或其他已同步到本机的目录。同步采用显式操作：

- “导出到云盘”以当前数据库内容写出 `projects/` 和 `ideas/`。
- “从云盘导入”读取项目稿件、`ideas/`、`inbox/`，并登记 `references/` 中的图片。
- 不自动删除文件，也不在后台静默覆盖；导入时云盘文件为准，导出时本机数据库为准。

手机端可通过对应云盘 App 编辑导出的 Markdown/TXT 文件；桌面云盘客户端完成落盘后，再在 Creator Workspace 中手动导入。

## 结构化 Projects 工作区

Projects 同时保留自由剧本、原有分镜文字和场景参考说明，并新增独立的 Scene、Storyboard Shot 与 Scene Reference 实体：

- Scene 支持新增、复制、上移/下移、软删除、恢复，以及动作、对白、旁白、声音和拍摄备注等轻量结构化字段。
- Shot 可关联或暂不关联 Scene，支持卡片/表格视图、复制、排序、拍摄状态和参考图片路径；视图选择会持久化。
- Reference 以画廊方式登记原始图片，保存 Hash、关联 Scene/Shot 和离线状态；缩略图在线程池生成，不复制或删除原图。
- Projects 页面提供当前项目搜索；Project、Scene、Shot、Reference 已进入全局搜索并支持跳转。
- AI 工具要求用户先勾选上下文并显示字符数/估算 Token；项目摘要在确认后创建后台 Job，输出只作为建议，不覆盖项目。

云盘项目目录采用 schema version 2，额外导出 `project.md`、`scenes/`、`storyboard/`、`references/index.json` 和 `manifest.json`。Manifest 记录项目版本时间与逐文件 SHA-256，同时继续保留旧格式文件以兼容导入。
