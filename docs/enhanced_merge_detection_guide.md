# SVN Merge 检测与跳过判断

## 用途

SVN merge 检测只服务一个目的：**决定 merge 提交是否跳过 AI 审查**。

- 仓库配置 `enable_merge_review: true`（默认）：所有 merge 提交照常审查，**不执行任何检测**
- 仓库配置 `enable_merge_review: false`：对每个提交执行检测，识别为 merge 则跳过审查

因此默认配置下没有检测开销（不发起 `svn propget` 远程调用），也不会输出「识别为merge提交」日志。

## 检测维度

实现位于 `biz/svn/svn_worker.py:detect_merge`，采用**强/弱证据两层计分**：
只有强证据能单独越过阈值；弱证据全部命中合计仅 0.35，不足以单独判定为 merge。

### 1. 📝 提交消息（强证据 0.5）

命中 merge 关键词即判定，例如：

```text
Merged branch feature/login into trunk
Auto-merged r12340-12345
合并分支 dev 到 trunk
```

关键词正则在模块加载时预编译（29 条），覆盖中英文常见写法。

### 2. 🔍 SVN 元信息：`svn:mergeinfo`（强证据 0.6）

`svn:mergeinfo` 是 SVN 记录合并的权威标志。即使提交信息完全没提"merge"
（如只写「sync branch work」），只要合并目标目录的 `svn:mergeinfo` 在
r(N-1) → rN 发生变化，就能识别出来。

注意：`svn log -v` 的路径只携带 `prop-mods` 标记，无法区分 `svn:mergeinfo` 与
`svn:ignore` 等普通属性变更，所以必须用 `svn propget` 比对属性值。
只在「目录有属性变更」时查询，通常最多 1 个候选；
读取失败一律按「不是合并」处理（宁可多审一次，也不误跳过）。

### 3. 📁 文件路径（弱证据 0.1）

- **跨线修改**（trunk 与 branches/xxx 等多个线同时变化）：0.1
- 文件数 > 20：0.1；> 10：0.05

> ⚠️ 「路径中包含 `/trunk/`」**不算**特征：标准 SVN 布局下每个提交都在 trunk 里，
> 把它当信号会让任意提交白拿分（这正是历史上普通提交被误判为 merge 的原因）。

### 4. 📈 变更统计（弱证据 0.05）

修改占比 > 80%（绝大多数路径是 M 而非 A/D）。文件数量已在路径维度计分，此处不重复计分。

### 5. 👤 作者（弱证据 0.1）

自动化账户提交（`buildbot` / `jenkins` / `ci` / `auto` / `merge` / `system`）。
按词元精确匹配：`gitlab-ci`、`jenkins` 正常命中，`cindy`、`garcia` 等真人账号不会误伤。

## 判断机制

```python
def detect_merge(commit, svn_handler=None):
    confidence = 0.0

    # 强证据（消息命中后不再查询 mergeinfo，省两次 svn 调用）
    if message_indicates_merge(commit.message):
        confidence += 0.5
    elif has_mergeinfo_change(commit, svn_handler):
        confidence += 0.6

    # 弱证据：全部命中最多 0.35
    confidence += path_evidence(commit.paths)      # 0 ~ 0.2
    confidence += stats_evidence(commit.paths)     # 0 ~ 0.05
    confidence += author_evidence(commit.author)   # 0 ~ 0.1

    return confidence >= MERGE_DETECTION_THRESHOLD
```

## 实际效果

| 提交类型 | 消息 | 文件数 | 是否 merge | 置信度 |
|---------|------|-------|-----------|--------|
| 明确 merge | "Merged branch feature/login into trunk" | 3 | ✅ | 0.50 |
| 自动 merge | "Auto merge r12340-12345"（buildbot，25 文件） | 25 | ✅ | 0.70+ |
| 隐式 merge | "sync branch work"（svn:mergeinfo 变更） | 2 | ✅ | 0.65 |
| 普通大提交 | "修改房间rid显示等 3 项"（trunk 内 24 文件） | 24 | ❌ | 0.10 |
| 普通提交 | "Fix bug in payment module" | 1 | ❌ | 0.00 |
| 普通属性变更 | "add ignore rule"（svn:ignore，mergeinfo 未变） | 1 | ❌ | 0.00 |

## 配置

```bash
# merge 检测置信度阈值（0.0-1.0，越高越严格）
MERGE_DETECTION_THRESHOLD=0.45
```

- **默认值**：`.env.dist` 中为 `0.45`，未配置时代码回退 `0.4`
- **推荐范围**：`0.4 ~ 0.5`
- ⚠️ 阈值低于 `0.35` 时，弱证据也可能单独判定为 merge（不推荐）

仓库级开关（`SVN_REPOSITORIES` 中的字段）：

```json
{
  "name": "my-project",
  "remote_url": "svn://example.com/repo/trunk",
  "local_path": "data/svn/my-project",
  "enable_merge_review": false
}
```

`enable_merge_review: false` 表示「不审查 merge 提交」→ 才会执行检测并跳过。

## 调优

1. 从 `MERGE_DETECTION_THRESHOLD=0.45` 开始
2. 观察一周日志中的置信度分布
3. 漏检较多 → 降到 `0.35~0.4`；误检较多 → 提到 `0.5~0.6`

## 故障排除

**配置不生效**

- 确认修改的是实际加载的 `.env`（`conf/.env`），并重启服务
- `MERGE_DETECTION_THRESHOLD` 为全局配置，仓库级仅 `enable_merge_review`

**明明是 merge 却没被跳过**

- 确认该仓库配置了 `enable_merge_review: false`（默认是审查 merge）
- 查看日志中是否出现 `识别为merge提交 (置信度: ...)`
- 若消息无关键词，确认操作确实产生了 `svn:mergeinfo` 变化（`svn propget svn:mergeinfo`）
- 若 `svn propget` 因权限/网络失败，检测会按「不是合并」处理

**普通提交被误判为 merge**

- 查看日志中的 `方法` 字段，定位是哪个维度贡献了分数
- 只有强证据（`message` / `svn`）能单独越过默认阈值；若出现误判，通常阈值被调得过低
