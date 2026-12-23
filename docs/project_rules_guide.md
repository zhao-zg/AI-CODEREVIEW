# 📐 项目审查规则指南（概念包装 / 术语用词 / 中文合规）

系统支持**按项目**配置审查规则：在 AI 审查时自动把规则说明与文本扫描结果注入提示词，并在 Agentic / Excel 审查中注册 `check_project_rules` 工具，供 AI 主动查询术语与重新扫描文本。

## 1. 规则能力

| 规则类型 | 作用 | 示例 |
| --- | --- | --- |
| 概念包装 / 术语用词 | 拦截错误叫法、旧叫法，统一为当前正确叫法 | `计策点 => 文化值`、`文明树/文明特征 => 文明天赋` |
| 中文合规 | 错别字、繁体字、脏字符（零宽空格/日文假名残留等） | `按装` → `安装`、`這` → `这` |
| 附加提示 | 任意追加到 system prompt 的项目约定 | 文案与注释使用规范简体中文 |

## 2. 规则来源与合并顺序

按优先级从低到高合并：

1. `conf/project_rules.yml` 的 `defaults`（所有项目共享）
2. `conf/project_rules.yml` 的 `projects.<项目名>`（项目覆盖）
3. `conf/project_rules/<项目名>.yml|.yaml|.json`（独立项目规则文件，其中 `term_rules` 会覆盖全局项目配置）
4. `conf/project_rules/<项目名>.xlsx|.xls|.csv` 或配置中 `term_glossary` 指定的术语表

> 项目名需要与 webhook 的 `project_name`（GitLab / GitHub 仓库名）或 SVN 仓库 `name` 一致。

### 2.1 全局配置 `conf/project_rules.yml`

```yaml
defaults:
  chinese_compliance:
    enabled: true
    checks: [typo, traditional, dirty_char]
  extra_prompt: |
    文案与注释需要使用规范的简体中文。

projects:
  游戏项目A:
    enabled: true
    chinese_compliance:
      enabled: true
      checks: [typo, traditional, dirty_char]
    term_rules:
      - "计策点 => 文化值 | 旧称"
      - "文明树/文明特征 => 文明天赋"
    term_glossary: conf/project_rules/游戏项目A.xlsx
    ignore_wrong_names: ["单位", "贸易"]   # 容易被普通词语误触发的错误叫法，不参与自动扫描/提示
    extra_prompt: |
      专有名词保持统一叫法。
```

- `term_rules` 每行格式：`错误叫法 => 正确叫法 | 备注`
  - 也支持 `->`、`→`、`=`；
  - 左侧多个错误叫法用 `/`、`、`、`,` 分隔；
  - 右侧多个正确叫法用 `/` 分隔；
  - `|` 之后为可选的备注说明。
- `term_glossary`：术语表文件路径（相对仓库根或 `conf/`）。
- `ignore_wrong_names`（也兼容 `term_ignore` / `ignore_terms`）：字符串列表，列出容易与日常用语
  冲突的“错误叫法”（如 `单位`、`贸易`）。这些词不会触发自动扫描，也不会出现在给 AI 的错误叫法列表中，
  避免误报；需要彻底禁用时直接在术语表里删掉对应错误叫法即可。
- `enabled: false` 可关闭整个项目的规则；未配置任何有效规则时不会向提示词注入任何内容。

### 2.2 Excel 术语表

表格约定：

| 列 | 含义 |
| --- | --- |
| A 列 | 概念 / 正确叫法（可用 `/` 分隔多个正确叫法） |
| B 列 | 含义 / 备注（其中的“旧称呼为…”“常错误称呼为…”“以前也称为…”等表述会自动识别为错误叫法） |

表头行（A 列为 `概念` 或 B 列以 `含义` 开头）以及以 `以下只提及`、`对部分概念` 开头的说明行会被跳过。
Excel 中的所有概念都会保留：没有识别出错误叫法的概念也会作为“规范概念名称”进入提示词与
`check_project_rules` 工具（可按关键词查询正确叫法与含义），用于防止概念包装用错。

### 2.3 CSV 术语表

CSV 支持两种写法（UTF-8）：

- 单列：每行 `错误叫法 => 正确叫法 | 备注`（也支持 `->`、`→`、`=`）；
- 两列：A 列为错误叫法（可用 `/`、`、`、`,` 分隔），B 列为正确叫法（可用 `/` 分隔多个）。

注意：Excel 的 A/B 列语义与 CSV 两列不同 —— Excel 是 **A=正确概念，B=含义备注**；
CSV 两列是 **A=错误叫法，B=正确叫法**。上传时请按对应格式准备文件。

### 2.4 独立项目规则文件

`conf/project_rules/<项目名>.yml`（也支持 `.yaml` / `.json`），内容与全局配置中 `projects.<项目名>` 的字段一致，例如：

```yaml
enabled: true
chinese_compliance:
  enabled: true
  checks: [typo, traditional, dirty_char]
term_rules:
  - "计策点 => 文化值"
extra_prompt: |
  保持术语统一。
```

## 3. UI 配置界面

进入「⚙️ 配置管理」→「📐 项目规则」页签：

- 查看各项目当前生效的规则概况（状态、术语规则数、错误叫法数、中文合规开关、附加提示、规则来源）；
- 选择已有项目或新建项目，编辑：
  - 是否启用该项目规则；
  - 中文合规开关与检查项（错别字 / 繁体字 / 脏字符）；
  - 术语用词规则（多行文本）；
  - 自动扫描忽略的错误叫法（`ignore_wrong_names`）；
  - 附加审查提示；
- 保存到独立项目文件（若存在）或 `conf/project_rules.yml` 的 `projects.<项目名>`，保存前自动备份为 `.backup`；
- 上传术语表（`.xlsx` / `.xls` / `.csv`），保存为 `conf/project_rules/<项目名>.<扩展名>`，下次审查自动加载。

## 4. 审查时的行为

- **普通审查 / 批量审查 / Excel 审查**：加载项目规则并自动扫描变更文本（diff / 提交说明 / Excel 内容），把规则说明与扫描发现的问题附到 system prompt。
- **自动扫描范围与定位**：传入的是结构化 changes（`str(changes)` 或 `json.dumps`）时，只扫描 unified diff 的**新增行**，
  并把问题映射回真实文件路径与新文件行号；无法解析时回退为逐行扫描传入文本。自动扫描只做字面匹配，
  结果会同时追加到最终审查报告的「📏 项目规则检查（自动扫描）」章节，并注明“请结合上下文复核”，不作为硬性扣分依据。
- **Agentic 审查**：除注入提示词外，还会注册 `check_project_rules` 工具，AI 可按关键词查询术语规则或提交文本做二次扫描。
- **无规则时**：不注入提示词、不注册工具，行为与之前完全一致。
- **规则来源优先级**：`conf/project_rules.yml` 与独立项目文件支持中文合规、附加提示、项目启用覆盖等；独立项目文件中的 `term_rules` 覆盖同样名称的全局项目 `term_rules`。规则解析结果按文件 mtime/size 缓存，避免每个批次/每个 Excel 文件重复解析术语表；修改规则文件后下一次审查自动生效。

## 5. 上线顺序与 Docker

- 首次部署 / Docker 初始化：`scripts/docker_init.py` 会从 `conf_templates/` 补齐 `conf/project_rules.yml`，并把 `conf_templates/project_rules/` 下的默认文件复制到 `conf/project_rules/`（已存在的文件不会被覆盖）。
- 模板中的 `conf_templates/project_rules.yml` 默认不含任何项目规则，未配置项目不受影响。

## 6. 常见问题

**Q：配置了规则但审查结果里没看到？**
A：确认项目名与 webhook / SVN 仓库 `name` 一致，并检查「📐 项目规则」页签中该项目状态是否为“已启用”。可在配置目录下执行为项目生成一份规则后再触发一次审查。

**Q：术语表里的错误叫法没有识别出来？**
A：直接使用 `term_rules` 的 `错误叫法 => 正确叫法` 格式更可靠；Excel 备注中的错误叫法依赖引导语（`旧称呼为`、`常错误称呼为` 等）。

**Q：中文合规误报？**
A：可在 UI 中关闭个别检查项（如繁体字），或直接在 `chinese_compliance.checks` 中指定需要的检查项。

**Q：术语规则把普通词语误报了（例如“单位”“贸易”）？**
A：把这些词加入该项目的 `ignore_wrong_names`（UI 的「自动扫描忽略的错误叫法」），自动扫描与 AI 提示词都会跳过它们。

**Q：审查结果里没有体现规则问题？**
A：如果有自动扫描问题，最终报告末尾会固定追加「📏 项目规则检查（自动扫描）」章节；若章节为空，说明新增行里未匹配到规则，或该项目规则未启用/未配置。
