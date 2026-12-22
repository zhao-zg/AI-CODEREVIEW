import os
import json
import re
import traceback
from datetime import datetime, timezone
from typing import List, Dict, Tuple

from biz.entity.review_entity import SvnReviewEntity
from biz.event.event_manager import event_manager
from biz.svn.svn_handler import SVNHandler, filter_svn_changes
from biz.utils.code_reviewer import CodeReviewer, BatchCodeReviewer, is_api_error_message
from biz.utils.agentic_reviewer import AgenticCodeReviewer
from biz.utils.im import notifier
from biz.utils.log import logger
from biz.utils.config_manager import ConfigManager

# === SVN增量检查集成 ===
from biz.utils.svn_checkpoint import SVNCheckpointManager
# === SVN增量检查集成 END ===

def get_config_bool(key: str, default: bool = False) -> bool:
    """从 ConfigManager 获取布尔值配置"""
    try:
        config_manager = ConfigManager()
        env_config = config_manager.get_env_config()
        value = env_config.get(key, '0' if not default else '1')
        return value.lower() in ('1', 'true', 'yes', 'on')
    except:
        return default

def get_config_str(key: str, default: str = '') -> str:
    """从 ConfigManager 获取字符串配置"""
    try:
        config_manager = ConfigManager()
        env_config = config_manager.get_env_config()
        return env_config.get(key, default)
    except:
        return default

def get_config_int(key: str, default: int = 0) -> int:
    """从 ConfigManager 获取整数配置"""
    try:
        config_manager = ConfigManager()
        env_config = config_manager.get_env_config()
        value = env_config.get(key, str(default))
        return int(value)
    except:
        return default
# === 版本追踪集成 ===
from biz.utils.version_tracker import VersionTracker
# === 版本追踪集成 END ===


# === 简单的revision缓存（内存级别） ===
_processed_revisions_cache = {}  # 格式: {repo_name: {revision: timestamp}}
_cache_ttl = 3600  # 缓存1小时

def _clean_revision_cache(repo_name: str):
    """清理指定仓库的过期缓存"""
    try:
        current_time = int(datetime.now().timestamp())
        if repo_name not in _processed_revisions_cache:
            return
        repo_cache = _processed_revisions_cache[repo_name]
        expired_revisions = [
            rev for rev, timestamp in repo_cache.items()
            if current_time - timestamp > _cache_ttl
        ]
        for rev in expired_revisions:
            del repo_cache[rev]
    except Exception as e:
        logger.warning(f'清理revision缓存失败: {e}')


def is_revision_recently_processed(repo_name: str, revision: str) -> bool:
    """
    检查revision是否在最近已经处理过（只读，不写入缓存）
    """
    try:
        if repo_name not in _processed_revisions_cache:
            return False
        _clean_revision_cache(repo_name)
        if revision in _processed_revisions_cache.get(repo_name, {}):
            logger.debug(f'Revision r{revision} 在缓存中找到，跳过处理')
            return True
        return False
    except Exception as e:
        logger.warning(f'检查revision缓存失败: {e}')
        return False


def mark_revision_processed(repo_name: str, revision: str):
    """将revision标记为已处理（在成功处理后调用）"""
    try:
        if repo_name not in _processed_revisions_cache:
            _processed_revisions_cache[repo_name] = {}
        _processed_revisions_cache[repo_name][revision] = int(datetime.now().timestamp())
    except Exception as e:
        logger.warning(f'写入revision缓存失败: {e}')

# === 简单的revision缓存 END ===


def handle_multiple_svn_repositories(repositories_config: str = None, check_hours: int = None, check_limit: int = 100, trigger_type: str = "scheduled"):
    """
    处理多个SVN仓库的变更
    :param repositories_config: SVN仓库配置JSON字符串，如果为None则从环境变量读取
    :param check_hours: 检查最近多少小时的变更，如果为None则使用各仓库的配置
    """
    try:
        # 解析仓库配置
        if repositories_config is None:
            repositories_config = get_config_str('SVN_REPOSITORIES')
          # 详细的配置调试信息
        logger.debug(f"SVN仓库配置字符串长度: {len(repositories_config)}")
        logger.debug(f"SVN仓库配置前50字符: {repr(repositories_config[:50])}")
          # 尝试自动修复常见的JSON格式问题
        original_config = repositories_config
        
        # 修复1: 去除可能的BOM字符（优先处理）
        if repositories_config.startswith('\ufeff'):
            logger.warning("⚠️ 检测到BOM字符，自动移除")
            repositories_config = repositories_config[1:]
        
        # 修复2: 清理多余的空白字符
        repositories_config = repositories_config.strip()
          # 修复3: 处理引号问题
        if "'" in repositories_config and '"' not in repositories_config:
            logger.warning("⚠️ 检测到配置使用单引号，自动转换为双引号")
            repositories_config = repositories_config.replace("'", '"')
        elif '"' not in repositories_config and ':' in repositories_config:
            # 修复4: 处理完全没有引号的情况（如 {name:value} 格式）
            logger.warning("⚠️ 检测到配置缺少引号，尝试自动添加引号")
            repositories_config = _fix_unquoted_json(repositories_config)
        
        if repositories_config != original_config:
            logger.info("✅ 已自动修复配置格式问题")
        
        try:
            repositories = json.loads(repositories_config)
        except json.JSONDecodeError as e:
            logger.error(f"SVN仓库配置JSON解析失败: {e}")
            logger.error(f"配置内容: {repr(repositories_config)}")
            logger.error(f"错误位置: 行{e.lineno}, 列{e.colno}, 字符{e.pos}")
            
            # 尝试显示错误上下文
            if e.pos < len(repositories_config):
                error_char = repositories_config[e.pos]
                logger.error(f"错误字符: {repr(error_char)} (ASCII: {ord(error_char)})")
                
                # 显示错误周围的字符
                start = max(0, e.pos - 10)
                end = min(len(repositories_config), e.pos + 10)
                context = repositories_config[start:end]
                logger.error(f"错误上下文: {repr(context)}")
            return
        
        if not repositories:
            logger.info("没有配置SVN仓库")
            return
        
        logger.info(f"开始检查 {len(repositories)} 个SVN仓库")
        
        # 检查仓库配置唯一性，避免 name 重复
        seen_keys = set()
        for repo_config in repositories:
            repo_name = repo_config.get('name', 'unknown')
            if repo_name in seen_keys:
                logger.error(f"检测到重复的仓库配置: name={repo_name}，请确保唯一！")
                notifier.send_notification(content=f"❌ 检测到重复的SVN仓库配置：\nname={repo_name}\n请检查配置，确保每个仓库唯一！")
                return
            seen_keys.add(repo_name)
        
        # 处理每个仓库
        for repo_config in repositories:
            try:
                repo_name = repo_config.get('name', 'unknown')
                remote_url = repo_config.get('remote_url')
                local_path = repo_config.get('local_path')
                username = repo_config.get('username')
                password = repo_config.get('password')
                repo_check_hours = check_hours or repo_config.get('check_hours', 24)
                # 使用仓库特定的check_limit，如果没有则使用全局默认值
                repo_check_limit = repo_config.get('check_limit', check_limit)
                
                if not remote_url or not local_path:
                    logger.error(f"仓库 {repo_name} 配置不完整，跳过")
                    continue
                
                logger.info(f"开始检查仓库: {repo_name}")
                handle_svn_changes(remote_url, local_path, username, password, repo_check_hours, repo_check_limit, repo_name, trigger_type, repo_config)
                
            except Exception as e:
                error_message = f'处理仓库 {repo_config.get("name", "unknown")} 时出现错误: {str(e)}\n{traceback.format_exc()}'
                logger.error(error_message)
                notifier.send_notification(content=error_message)
                
    except Exception as e:
        error_message = f'多仓库SVN变更检测出现未知错误: {str(e)}\n{traceback.format_exc()}'
        notifier.send_notification(content=error_message)
        logger.error('多仓库SVN变更检测出现未知错误: %s', error_message)


def handle_svn_changes(svn_remote_url: str, svn_local_path: str, svn_username: str = None, svn_password: str = None, check_hours: int = 24, check_limit: int = 100, repo_name: str = None, trigger_type: str = "scheduled", repo_config: dict = None):
    """
    处理SVN变更事件 - 支持增量检查
    :param svn_remote_url: SVN远程仓库URL
    :param svn_local_path: SVN本地路径
    :param svn_username: SVN用户名
    :param svn_password: SVN密码
    :param check_hours: 检查最近多少小时的变更（仅在手动触发时使用）
    :param check_limit: 限制检查的提交数量
    :param repo_name: 仓库名称
    """
    try:
        display_name = repo_name or os.path.basename(svn_local_path)
        logger.info(f'开始检查SVN变更，仓库: {display_name}，远程URL: {svn_remote_url}')
        
        # 创建SVN处理器
        svn_handler = SVNHandler(svn_remote_url, svn_local_path, svn_username, svn_password)
        
        # 更新工作副本
        if not svn_handler.update_working_copy():
            logger.error(f'仓库 {display_name} SVN工作副本更新失败')
            return
        
        # === 增量检查逻辑 ===
        # 定时任务自动使用增量检查，手动触发使用固定时间窗口
        # 增量检查以 revision 为游标（查询 游标+1 ~ HEAD），而不是以"上次检查时间"为游标：
        # 检查点时间是在所有提交审查完之后才写入的，按时间查询会漏掉审查期间新进来的提交；
        # 同时也避免本机与 SVN 服务器的时钟偏差造成漏检。
        next_revision = None  # 本次检查完成后游标应推进到的 revision
        cursor_reset = False
        if trigger_type == "scheduled":
            # 初始化检查点管理器
            SVNCheckpointManager.init_db()
            
            head_revision = svn_handler.get_head_revision()
            if head_revision is None:
                logger.error(f'仓库 {display_name} 获取HEAD版本号失败，本次不推进检查点，下次检查时重试')
                return
            
            last_revision = SVNCheckpointManager.get_last_revision(display_name)
            if last_revision is not None and last_revision > head_revision:
                # 同名仓库的远程地址被换成了另一个仓库等场景，旧游标已无意义
                logger.warning(f'仓库 {display_name} 检查点 r{last_revision} 大于当前HEAD r{head_revision}，'
                               f'游标已失效，回退为按上次检查时间检查')
                last_revision = None
                cursor_reset = True
            
            if last_revision is not None:
                logger.info(f'仓库 {display_name} 使用增量检查，上次检查到: r{last_revision}, 当前HEAD: r{head_revision}')
                if last_revision == head_revision:
                    recent_commits = []
                else:
                    recent_commits = svn_handler.get_commits_by_range(f'{last_revision + 1}:{head_revision}', check_limit)
            else:
                # 没有 revision 游标（首次检查 / 旧版本遗留的检查点 / 检查点被重置）：
                # 本次按上次检查时间（无记录则为24小时前）取起点，之后改用 revision 游标
                last_check_time = SVNCheckpointManager.get_last_check_time(display_name)
                start_time_str = datetime.fromtimestamp(last_check_time, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
                logger.info(f'仓库 {display_name} 无revision检查点，本次按时间检查，起点: {datetime.fromtimestamp(last_check_time)}, 当前HEAD: r{head_revision}')
                recent_commits = svn_handler.get_commits_by_range(f'{{{start_time_str}}}:{head_revision}', check_limit)
            
            if recent_commits is None:
                # 查询失败不能当成"没有提交"，否则推进检查点后这段范围内的提交会被永久跳过
                logger.error(f'仓库 {display_name} 获取SVN提交记录失败，本次不推进检查点，下次检查时重试')
                return
            
            recent_commits.sort(key=lambda c: int(c['revision']))
            if recent_commits and len(recent_commits) >= int(check_limit):
                # 达到 check_limit 说明结果可能被截断：游标只推进到已取回的最大revision，剩余提交留给下次检查
                next_revision = int(recent_commits[-1]['revision'])
                logger.warning(f'仓库 {display_name} 本次提交数达到上限 {check_limit}，'
                               f'r{next_revision} 之后的提交将在下次检查时处理')
            else:
                next_revision = head_revision
        else:
            # 手动触发使用固定时间窗口
            logger.info(f'仓库 {display_name} 使用固定时间窗口检查，检查范围: {check_hours} 小时')
            recent_commits = svn_handler.get_recent_commits(hours=check_hours, limit=check_limit)
        # === 增量检查逻辑 END ===
        
        if not recent_commits:
            logger.info(f'仓库 {display_name} 没有发现最近的SVN提交')
            
            # 即使没有新提交，也要更新检查点（定时任务）
            if trigger_type == "scheduled":
                SVNCheckpointManager.update_checkpoint(display_name, str(next_revision), force=cursor_reset)
            
            return
        
        logger.info(f'仓库 {display_name} 发现 {len(recent_commits)} 个最近的提交')
        
        processed_count = 0
        
        # 处理每个提交
        for commit in recent_commits:
            revision = commit.get('revision', '')
            
            # === 简单的revision重复检查 ===
            if revision and is_revision_recently_processed(display_name, revision):
                logger.info(f'SVN r{revision} 最近已处理，跳过')
                continue
            # === 简单的revision重复检查 END ===

            # 提前写入缓存，防止并发任务（如独立任务和全局任务同时触发）重复处理同一 revision
            if revision:
                mark_revision_processed(display_name, revision)

            # 处理提交（所有情况都会返回结果，包括错误信息）
            process_svn_commit(svn_handler, commit, svn_local_path, display_name, trigger_type, repo_config)
            processed_count += 1
        
        logger.info(f'仓库 {display_name} 实际处理了 {processed_count} 个提交')
        
        # 更新检查点（定时任务）
        if trigger_type == "scheduled":
            SVNCheckpointManager.update_checkpoint(display_name, str(next_revision), force=cursor_reset)
            
    except Exception as e:
        display_name = repo_name or os.path.basename(svn_local_path)
        error_message = f'仓库 {display_name} SVN变更检测出现未知错误: {str(e)}\n{traceback.format_exc()}'
        notifier.send_notification(content=error_message)
        logger.error('SVN变更检测出现未知错误: %s', error_message)


def _path_svn_line(path: str) -> str:
    """从单个仓库根相对路径中提取 SVN 线（trunk / branches/分支名 / tags/标签名）。

    线目录可能位于路径任意深度（如 /d4/devel/trunk/server/x.java），取第一个匹配的线段；
    不存在标准线目录时返回空串。
    """
    parts = (path or '').strip('/').split('/')
    for i, part in enumerate(parts):
        if part in ('trunk', 'branches', 'tags'):
            if part in ('branches', 'tags') and i + 1 < len(parts) and parts[i + 1]:
                return f"{part}/{parts[i + 1]}"
            return part
    return ''


def _extract_svn_line(commit: Dict) -> str:
    """从提交路径中提取 SVN 线（trunk / branches_xxx / tags_xxx），用于按线匹配推送 Webhook。

    commit['paths'] 是仓库根相对路径（如 /trunk/config/item.xlsx、/branches/dev/code.py）。
    实际仓库中标准线目录可能位于路径任意深度（如 /d4/devel/trunk/server/x.java、
    /project/branches/dev/code.py），因此从路径中定位第一个 trunk / branches/分支名 /
    tags/标签名 段，再做 slug 化（非字母数字字符替换为下划线，如 branches/dev-1.0 → branches_dev_1_0）。
    路径中不存在标准线目录（如仓库根直接放代码）或无法提取时返回空串，调用方回退默认 Webhook。
    多个路径分属不同线时取首个，跨线提交本身极少见。
    """
    for path_info in commit.get('paths') or []:
        line = _path_svn_line(path_info.get('path') or '')
        if line:
            # slug 化：branches/dev-1.0 → branches_dev_1_0（环境变量键须为字母数字下划线）
            return re.sub(r'[^A-Za-z0-9]+', '_', line).strip('_') or ''
    return ''


def _extract_excel_changes(commit: Dict) -> List[Dict]:
    """从 svn log 的 paths 中提取 Excel 配置表变更（action=A/M），用于 Excel 配置表审查。

    Excel 是二进制文件，svn diff 不会产出可用的 diff 内容，因此不经过 filter_svn_changes，
    而是直接基于 paths 里的扩展名判断。
    """
    extensions = tuple(
        ext.strip().lower()
        for ext in get_config_str('EXCEL_SUPPORTED_EXTENSIONS', '.xlsx,.xls,.csv').split(',')
        if ext.strip()
    )
    excel_changes = []
    for path_info in commit.get('paths', []):
        action = path_info.get('action', '')
        path = path_info.get('path', '')
        if action not in ('A', 'M'):
            continue
        if not path.lower().endswith(extensions):
            continue
        excel_changes.append({'file_path': path, 'action': action})
    return excel_changes


def _review_excel_changes(svn_handler: SVNHandler, excel_changes: List[Dict], revision: str,
                          commits_text: str = "", project_name: str = None) -> tuple:
    """执行 Excel 配置表审查：svn cat 原始字节 → 解析 → 规则预检 → AI 语义审查。

    :return: (report, score)；report 为空表示无需/未能审查
    """
    try:
        from biz.excel.excel_reader import WorkbookData, parse_workbook, compare_workbooks, format_change_summary
        from biz.excel.excel_reviewer import review_excel_files
    except ImportError as e:
        logger.error(f'Excel 配置表审查模块导入失败: {e}')
        return (f"❌ Excel 配置表审查模块导入失败（请检查 openpyxl / xlrd 及 LLM 客户端依赖"
                f"是否安装完整）：{type(e).__name__}: {e}", 0)

    max_files = get_config_int('EXCEL_REVIEW_MAX_FILES', 5)
    files_to_review = excel_changes[:max_files] if max_files > 0 else excel_changes
    prev_revision = str(int(revision) - 1) if str(revision).isdigit() else None

    excel_files = []
    for ec in files_to_review:
        path = ec['file_path']
        new_bytes = svn_handler.svn_cat_bytes(path, str(revision))
        if new_bytes is None:
            wb_new = WorkbookData(file_name=path, sheets=[],
                                  error=f"无法从 SVN 获取 r{revision} 的文件内容")
        else:
            wb_new = parse_workbook(new_bytes, path)
        wb_old = None
        change_summary = None
        if ec['action'] == 'M' and prev_revision:
            old_bytes = svn_handler.svn_cat_bytes(path, prev_revision)
            if old_bytes is not None:
                wb_old = parse_workbook(old_bytes, path)
                change_summary = format_change_summary(compare_workbooks(wb_old, wb_new))
        excel_files.append({
            'file_path': path,
            'status': ec['action'],
            'wb_new': wb_new,
            'wb_old': wb_old,
            'change_summary': change_summary,
        })

    if not excel_files:
        return "", 0

    agentic = get_config_bool('AGENTIC_REVIEW_ENABLED', False)
    tool_context = None
    if agentic:
        # read_excel_file 绑定当前 revision：工作副本在批量处理多提交时停在最新 HEAD，
        # 若不绑定版本，跨表引用验证可能读到比被审查提交更新的配置内容。
        tool_context = {
            'read_excel_file': lambda fp, sheet=None, max_rows=100: svn_handler.read_excel_table(
                fp, sheet=sheet, max_rows=max_rows, revision=str(revision)
            ),
        }
    try:
        report, score = review_excel_files(
            excel_files, commits_text=commits_text, agentic=agentic, tool_context=tool_context,
            project_name=project_name,
        )
    except Exception as e:
        logger.error(f'Excel 配置表审查异常: {type(e).__name__}: {e}')
        return f"❌ Excel 配置表审查失败: {type(e).__name__}: {str(e)[:200]}", 0
    if report and max_files > 0 and len(excel_changes) > len(files_to_review):
        # 超限文件被静默跳过，报告里给出提示
        report += (f"\n\n> ⚠️ 本次提交共有 {len(excel_changes)} 个配置表，受 "
                   f"EXCEL_REVIEW_MAX_FILES={max_files} 限制，仅审查了前 {len(files_to_review)} 个")
    return report, score


def process_svn_commit(svn_handler: SVNHandler, commit: Dict, svn_path: str, repo_name: str = None, trigger_type: str = "scheduled", repo_config: dict = None):
    """
    处理单个SVN提交，使用结构化diff JSON输入AI审查
    :param svn_handler: SVN处理器
    :param commit: 提交信息
    :param svn_path: SVN路径
    :param repo_name: 仓库名称
    注意：所有情况都会处理并记录结果（包括错误信息作为审查结果）
    """
    try:
        revision = commit['revision']
        author = commit['author']
        message = commit['message']
        logger.info(f'处理SVN提交: r{revision} by {author}')

        # === Merge提交检查 ===
        # 仅当仓库禁用 merge 审查（enable_merge_review=false）时才会检测并跳过
        if repo_config and should_skip_merge_commit(repo_config, commit, svn_handler):
            logger.info(f'跳过merge提交 r{revision}: {message[:100]}...')
            return  # merge提交跳过，直接返回
        # === Merge提交检查 END ===

        # 获取提交的变更
        changes = svn_handler.get_commit_changes(commit)
        logger.info(f'变更文件数: {len(changes)}')

        # 过滤变更
        changes = filter_svn_changes(changes)

        # === Excel 配置表变更检测 ===
        # Excel 是二进制文件，svn diff 对二进制只输出 "Cannot display"，会被 _parse_diff_output 跳过，
        # 因此不能走 filter_svn_changes（SUPPORTED_EXTENSIONS 过滤），需单独从 svn log 的 paths 提取，
        # 后续用 svn cat 原始字节读取。
        excel_changes = _extract_excel_changes(commit)

        # 排除已被 Excel 审查捕获的表格文件：若用户把 .csv 同时加入 SUPPORTED_EXTENSIONS，
        # 避免同一文件被代码审查 + Excel 审查双重处理。
        if excel_changes:
            excel_paths = {ec['file_path'] for ec in excel_changes}
            changes = [
                c for c in changes
                if (c.get('full_path') or c.get('new_path')) not in excel_paths
            ]

        if not changes and not excel_changes:
            logger.info(f'提交 r{revision} 没有包含需要审查的文件类型')
            return  # 没有需要审查的文件，直接返回
        # 统计新增和删除的代码行数
        additions = sum(change.get('additions', 0) for change in changes)
        deletions = sum(change.get('deletions', 0) for change in changes)

        # 版本追踪用变更集合：代码变更 + Excel 配置表变更（diff 为空，仅用于内容 hash 去重）
        changes_for_tracking = list(changes)
        for ec in excel_changes:
            changes_for_tracking.append({
                'new_path': ec['file_path'],
                'full_path': ec['file_path'],
                'action': ec['action'],
                'diff': '',
                'additions': 0,
                'deletions': 0,
            })

        # 获取项目名称
        project_name = repo_name or os.path.basename(svn_path.rstrip('/\\'))

        # 提取 SVN 线（trunk / branches_xxx / tags_xxx），供通知按线匹配推送 Webhook
        svn_line = _extract_svn_line(commit)

        # 构造提交信息
        commit_info = [{
            'revision': revision,
            'message': message,
            'author': author,
            'date': commit['date']
        }]

        # === 版本追踪集成 - 检查是否已审查 ===
        version_tracking_enabled = get_config_bool('VERSION_TRACKING_ENABLED')
        if version_tracking_enabled:
            # 检查该revision是否已审查（追踪内容包含 Excel 配置表路径，保证纯配置表提交也能正确去重）
            existing_review = VersionTracker.is_version_reviewed(project_name, commit_info, changes_for_tracking)
            if existing_review:
                logger.info(f'SVN版本 r{revision} 已审查，跳过重复审查。')
                return  # 已审查的提交，直接返回
        # === 版本追踪集成 END ===

        review_result = ""
        score = 0
        review_successful = False
        svn_review_enabled = get_config_bool('SVN_REVIEW_ENABLED')

        files_json = None  # 在所有代码路径下定义，供 version_tracker 使用

        if svn_review_enabled and changes:
            try:
                # 构造结构化diff JSON（供 BatchCodeReviewer 使用）
                files_json = []
                for change in changes:
                    status = change.get('action', '')
                    files_json.append({
                        'file_path': change.get('full_path') or change.get('new_path'),
                        'status': status,  # A/M/D等
                        'diff': change.get('diff', ''),
                        'additions': change.get('additions', 0),
                        'deletions': change.get('deletions', 0)
                    })
                
                # 使用 BatchCodeReviewer 进行分批审查（自动处理 token 超限和合并报告）
                # === Agentic审查集成：审查过程中AI可主动读取工作副本内完整文件/检索代码库，
                # 补充diff之外的上下文；仅当LLM客户端支持function calling时生效，否则自动降级 ===
                commits_text = json.dumps(commit_info, ensure_ascii=False, indent=2)
                if get_config_bool('AGENTIC_REVIEW_ENABLED', False):
                    # read_file 绑定当前审查的 revision：工作副本在批量处理多个提交时始终停在
                    # 最新HEAD，若不绑定revision直接读磁盘，AI可能看到比被审查提交更新的代码状态，
                    # 从而基于"未来"代码得出错误结论（例如误以为某个函数早已支持某参数）。
                    tool_context = {
                        'read_file': lambda file_path: svn_handler.read_working_copy_file(
                            file_path, revision=commit['revision']
                        ),
                        'search_code': svn_handler.search_working_copy,
                    }
                    reviewer = AgenticCodeReviewer(tool_context=tool_context, project_name=project_name)
                else:
                    reviewer = BatchCodeReviewer(project_name=project_name)
                review_result = reviewer.review_in_batches(files_json, commits_text)
                # === Agentic审查集成 END ===
                # 无论审查结果如何（包括错误信息），都记录并处理
                if review_result and review_result.strip():
                    if is_api_error_message(review_result):
                        logger.warning(f'代码审查遇到API错误，错误信息已作为审查结果: {review_result[:200]}...')
                        score = 0
                    else:
                        score = CodeReviewer.parse_review_score(review_text=review_result)
                        logger.info(f'代码审查完成，评分: {score}')
                    review_successful = True
                else:
                    logger.warning(f'代码审查返回空结果，使用默认消息')
                    review_result = "代码审查返回空结果"
                    score = 0
                    review_successful = True
            except Exception as e:
                logger.error(f'代码审查过程中发生异常: {e}，将异常信息作为审查结果')
                review_result = f"❌ AI审查失败: 代码审查过程异常\n\n详细信息:\n- 错误类型: {type(e).__name__}\n- 错误消息: {str(e)}\n- 建议: 请查看日志获取更多信息"
                score = 0
                review_successful = True
        elif svn_review_enabled:
            logger.info(f'SVN提交 r{revision} 没有包含需要审查的文件，跳过审查')
            review_result = "无需要审查的文件"
            review_successful = True
        else:
            logger.info(f'SVN代码审查未启用，跳过审查')
            review_result = "SVN代码审查未启用"
            review_successful = True

        # === Excel 配置表审查（格式合规 + 异常数值规则预检 + AI 语义检查） ===
        # 受 SVN_REVIEW_ENABLED 控制：该开关的 UI 语义为"关闭后仅记录提交信息，不调用AI审查"，
        # Excel 语义审查同样调用 AI，因此必须一并受控。
        if excel_changes and svn_review_enabled and get_config_bool('EXCEL_REVIEW_ENABLED', True):
            excel_commits_text = json.dumps(commit_info, ensure_ascii=False, indent=2)
            excel_report, excel_score = _review_excel_changes(
                svn_handler, excel_changes, revision, excel_commits_text,
                project_name=project_name,
            )
            if excel_report and excel_report.strip():
                if review_result and review_result.strip() \
                        and review_result not in ("无需要审查的文件", "SVN代码审查未启用"):
                    # 混合提交（代码 + 配置表）：报告分节合并，分数保持代码审查分数
                    review_result = f"{review_result}\n\n---\n\n# 📊 Excel 配置表审查\n\n{excel_report}"
                else:
                    # 纯配置表提交：以 Excel 报告为主，分数取 Excel 总分
                    review_result = f"# 📊 Excel 配置表审查\n\n{excel_report}"
                    score = excel_score
        # === Excel 配置表审查 END ===

        # 触发事件
        event_manager['svn_reviewed'].send(SvnReviewEntity(
            project_name=project_name,
            author=author,
            revision=revision,
            updated_at=int(datetime.now().timestamp()),
            commits=commit_info,
            score=score,
            review_result=review_result,
            svn_path=svn_path,
            additions=additions,
            deletions=deletions,
            trigger_type=trigger_type,
            branch=svn_line
        ))

        # 注意：通知已经通过事件管理器发送，不需要重复发送
        # 原来的直接通知代码已移除，避免重复推送
        
        # === 版本追踪集成 ===
        version_tracking_enabled = get_config_bool('VERSION_TRACKING_ENABLED', True)
        if version_tracking_enabled:
            VersionTracker.record_version_review(
                project_name=project_name,
                commits=commit_info,
                changes=changes_for_tracking,
                author=author,
                branch='',
                review_type='svn',
                review_result=review_result,
                score=score,
                commit_message=message,
                commit_date=commit['date'],
                additions_count=additions,
                deletions_count=deletions,
            )
            if is_api_error_message(review_result):
                logger.info(f'SVN版本 r{revision} AI审查失败，已记录到版本追踪以防止重复推送（可在UI手动重试）。')
            else:
                logger.info(f'SVN版本 r{revision} 审查结果已记录到版本追踪（包含详细信息）。')

    except Exception as e:
        error_message = f'处理SVN提交 r{commit.get("revision", "unknown")} 时出现错误: {str(e)}\n{traceback.format_exc()}'
        notifier.send_notification(content=error_message)
        logger.error('处理SVN提交时出现错误: %s', error_message)
        # 异常情况也不影响检查点更新


# merge 提交消息关键词（模块加载时预编译，避免每次检测重建正则列表）
_MERGE_MESSAGE_PATTERNS = tuple(re.compile(p) for p in (
    r'merged?\s+.*from\s+',      # "merged xxx from yyy"
    r'merged?\s+.*into\s+',      # "merged xxx into yyy"
    r'merged?\s+.*to\s+',        # "merged xxx to yyy"
    r'merged?\s+/branches',      # "merged /branches/xxx"
    r'merged?\s+r?\d+',          # "merged r12345"
    r'merged?\s+branch',         # "merged branch xxx"
    r'merge\s+branch',           # "merge branch"
    r'merge\s+pull\s+request',   # "merge pull request"
    r'merge\s+pr\s+',            # "merge pr #123"
    r'auto-?merged?',            # "auto-merged" or "automerged"
    r'merged?\s+via\s+svn',      # "merged via svn"
    r'^merged?$',                # 单独的"merge"或"merged"
    r'merge\s*[:;-]',            # "merge:" or "merge-"
    r'merging\s+',               # "merging changes"
    r'merge\s+from\s+',          # "merge from trunk"
    r'merge\s+to\s+',            # "merge to branch"
    r'merge\s+into\s+',          # "merge into main"
    r'merge\s+of\s+',            # "merge of changes"
    r'merge\s+rev',              # "merge rev"
    r'合并\s*[:;-]',             # 中文的"合并:"或"合并-"
    r'合并\s*分支',              # "合并分支"
    r'合并\s*请求',              # "合并请求"
    r'合并\s*提交',              # "合并提交"
    r'合并\s*变更',              # "合并变更"
    r'合并\s*代码',              # "合并代码"
    r'合并\s*到',                # "合并到"
    r'合并\s*从',                # "合并从"
    r'合并\s*主线',              # "合并主线"
    r'合并了修改版本号',          # "合并了修改版本号"
))

# ============================================================
# merge 检测：强/弱证据两层计分
# 强证据单独命中即可越过默认阈值（.env.dist 推荐 0.45，未配置时回退 0.4）；
# 弱证据全部命中合计 0.35，不足以单独判定为 merge——
# 避免「trunk 线内一次改了几十个文件」这类普通提交被误判（曾是真实误报来源）。
# ============================================================
MERGE_WEIGHT_MESSAGE = 0.5          # 强证据：提交消息命中 merge 关键词
MERGE_WEIGHT_MERGEINFO = 0.6        # 强证据：svn:mergeinfo 属性实际变更
MERGE_WEIGHT_LARGE_FILES = 0.1      # 弱证据：文件数 > MERGE_LARGE_FILE_COUNT
MERGE_WEIGHT_MODERATE_FILES = 0.05  # 弱证据：文件数 > MERGE_MODERATE_FILE_COUNT
MERGE_WEIGHT_CROSS_LINE = 0.1       # 弱证据：跨线修改（trunk 与 branches/xxx 同时变化）
MERGE_WEIGHT_HIGH_MOD_RATIO = 0.05  # 弱证据：修改占比 > MERGE_HIGH_MOD_RATIO
MERGE_WEIGHT_AUTOMATED_AUTHOR = 0.1  # 弱证据：自动化账户提交
MERGE_LARGE_FILE_COUNT = 20
MERGE_MODERATE_FILE_COUNT = 10
MERGE_HIGH_MOD_RATIO = 0.8

# 自动化账户关键词：按词元精确匹配（短词如 ci 用子串会误伤 cindy/garcia 等真人账号）
_AUTOMATED_AUTHOR_TOKENS = frozenset({'buildbot', 'jenkins', 'ci', 'auto', 'merge', 'system'})


def message_indicates_merge(message: str) -> bool:
    """
    提交信息是否包含 merge 关键词（检测的一个证据维度，不是唯一判据）
    常见模式：
    - "Merged ..."
    - "Merge branch ..."
    - "Merge pull request ..." 
    - "Auto-merged ..."
    - 包含 "merge" 关键词的其他模式
    """
    if not message:
        return False

    message_lower = message.lower().strip()
    return any(pattern.search(message_lower) for pattern in _MERGE_MESSAGE_PATTERNS)


def _detect_mergeinfo_evidence(commit: Dict, svn_handler=None) -> List[str]:
    """用 svn:mergeinfo 属性变化确认是否真的发生了合并（SVN 合并的权威标志）。

    `svn log -v` 的路径只带 prop-mods 标记，无法区分是 svn:mergeinfo 还是 svn:ignore 等
    普通属性变更，所以这里对候选目录做一次 propget 比对（rN 与 r(N-1)）。
    只在「目录有属性变更」时查询，通常最多 1 个候选；读取失败一律视为不是合并证据。
    """
    if svn_handler is None or not hasattr(svn_handler, 'has_mergeinfo_change'):
        return []
    revision = str(commit.get('revision', ''))
    for path_info in commit.get('paths') or []:
        if not path_info.get('prop_mods') or path_info.get('kind') != 'dir':
            continue
        path = path_info.get('path') or ''
        if svn_handler.has_mergeinfo_change(path, revision):
            return [f'mergeinfo_changed: {path}']
    return []


def _detect_path_evidence(paths: List[Dict]) -> Tuple[List[str], float]:
    """路径维度弱证据：文件数量 + 跨线修改。"""
    indicators, score = [], 0.0

    if len(paths) > MERGE_LARGE_FILE_COUNT:
        indicators.append(f'large_file_count: {len(paths)} files')
        score += MERGE_WEIGHT_LARGE_FILES
    elif len(paths) > MERGE_MODERATE_FILE_COUNT:
        indicators.append(f'moderate_file_count: {len(paths)} files')
        score += MERGE_WEIGHT_MODERATE_FILES

    # 跨线修改（如同时改动 trunk 与 branches/xxx）才是合并特征。
    # 注意不能把「路径里出现 /trunk/」当成信号：标准 SVN 布局下每个提交都在 trunk 里，
    # 那样会让任意提交白拿分（这正是普通提交被误判为 merge 的原因）。
    lines = {_path_svn_line(p.get('path') or '') for p in paths}
    lines.discard('')
    if len(lines) > 1:
        indicators.append(f'cross_line: {", ".join(sorted(lines))}')
        score += MERGE_WEIGHT_CROSS_LINE

    return indicators, score


def _detect_stats_evidence(paths: List[Dict]) -> Tuple[List[str], float]:
    """变更统计弱证据：高修改占比（文件数量已在路径维度计分，这里不重复计分）。"""
    if not paths:
        return [], 0.0
    modified = sum(1 for p in paths if p.get('action', 'M') == 'M')
    mod_ratio = modified / len(paths)
    if mod_ratio > MERGE_HIGH_MOD_RATIO:
        return [f'high_modification_ratio: {mod_ratio:.2f}'], MERGE_WEIGHT_HIGH_MOD_RATIO
    return [], 0.0


def _detect_author_evidence(author: str) -> Tuple[List[str], float]:
    """作者维度弱证据：自动化账户（CI/构建机器人）提交。"""
    tokens = set(re.split(r'[^a-z0-9]+', (author or '').lower()))
    if tokens & _AUTOMATED_AUTHOR_TOKENS:
        return [f'automated_author: {author}'], MERGE_WEIGHT_AUTOMATED_AUTHOR
    return [], 0.0


def detect_merge(commit: Dict, svn_handler=None) -> Dict:
    """
    检测 SVN 提交是否为 merge（多维度、强/弱证据综合判断）

    只有「强证据」才足以判定为 merge：命中 merge 关键词（MERGE_WEIGHT_MESSAGE）
    或 svn:mergeinfo 变更（MERGE_WEIGHT_MERGEINFO）。弱证据（文件数量、跨线路径、
    修改占比、自动账户）合计不超过 0.35，低于默认阈值。

    Args:
        commit: SVN提交信息字典
        svn_handler: SVN处理器实例（可选，用于 svn:mergeinfo 校验）

    Returns:
        检测结果字典：{
            'is_merge': bool,
            'confidence': float,
            'detection_methods': list,
            'evidence': dict
        }
    """
    result = {
        'is_merge': False,
        'confidence': 0.0,
        'detection_methods': [],
        'evidence': {}
    }

    def add_evidence(method: str, indicators, score: float):
        if indicators:
            result['detection_methods'].append(method)
            result['evidence'][method] = indicators
            result['confidence'] += score

    paths = commit.get('paths', [])

    # 强证据：消息关键词；未命中时才做 svn:mergeinfo 比对（省两次 svn 远程调用）
    if message_indicates_merge(commit.get('message', '')):
        add_evidence('message', {'patterns_matched': True}, MERGE_WEIGHT_MESSAGE)
    else:
        add_evidence('svn', _detect_mergeinfo_evidence(commit, svn_handler), MERGE_WEIGHT_MERGEINFO)

    # 弱证据
    add_evidence('paths', *_detect_path_evidence(paths))
    add_evidence('stats', *_detect_stats_evidence(paths))
    add_evidence('author', *_detect_author_evidence(commit.get('author', '')))

    result['confidence'] = min(1.0, result['confidence'])

    # 最终判断（置信度阈值可配置）
    from biz.utils.default_config import get_env_with_default
    confidence_threshold = float(get_env_with_default('MERGE_DETECTION_THRESHOLD', '0.4'))

    # 修复浮点数精度问题，添加小的容差 (1e-10)
    result['is_merge'] = (result['confidence'] + 1e-10) >= confidence_threshold

    return result


def should_skip_merge_commit(repo_config: dict, commit: Dict, svn_handler=None) -> bool:
    """
    判断提交是否为 merge 且按仓库配置应跳过审查。

    先查 `enable_merge_review`（默认 True = merge 也审查）：开启时无论是否 merge 都不跳过，
    直接短路返回，不执行任何检测——避免白跑 svn:mergeinfo 远程比对，也避免输出
    「识别为merge提交」这类容易让人误以为提交被跳过的日志。

    :param repo_config: 仓库配置字典
    :param commit: 完整的提交信息字典
    :param svn_handler: SVN处理器实例（可选，用于 svn:mergeinfo 校验）
    :return: True表示应该跳过，False表示应该处理
    """
    if repo_config.get('enable_merge_review', True):
        return False

    detection_result = detect_merge(commit, svn_handler)
    if not detection_result['is_merge']:
        return False

    logger.info(f'识别为merge提交 (置信度: {detection_result["confidence"]:.2f}, '
                f'方法: {", ".join(detection_result["detection_methods"])})，'
                f'已禁用 merge 审查，跳过: {commit.get("message", "")[:100]}...')
    return True


def _fix_unquoted_json(config_str: str) -> str:
    """
    修复无引号的JSON配置
    将 {name:value,key:value} 格式转换为 {"name":"value","key":"value"} 格式
    """
    try:
        # 这是一个简化的修复，适用于基本的键值对
        # 模式: 匹配键值对格式 key:value
        
        # 1. 为所有的键添加双引号 (如果还没有引号的话)
        # 匹配模式: 逗号或左括号后的单词（键）
        config_str = re.sub(r'([,\[\{]\s*)([a-zA-Z_][a-zA-Z0-9_]*)\s*:', r'\1"\2":', config_str)
        
        # 2. 为字符串值添加双引号（排除数字）
        # 匹配模式: 冒号后的非数字值（不包含引号、逗号、括号的字符串）
        config_str = re.sub(r':\s*([^",\}\]\d][^",\}\]]*?)(\s*[,\}\]])', r':"\1"\2', config_str)
        
        # 3. 处理开头的情况（第一个键）
        config_str = re.sub(r'^(\s*\[\s*\{\s*)([a-zA-Z_][a-zA-Z0-9_]*)\s*:', r'\1"\2":', config_str)
        
        logger.debug(f"JSON修复结果: {config_str[:100]}...")
        return config_str
        
    except Exception as e:
        logger.error(f"JSON自动修复失败: {e}")
        return config_str


def main():
    """SVN 后台任务主函数"""
    try:
        logger.info("🚀 启动 SVN 后台检查任务")
        
        # 检查 SVN 是否启用
        if not get_config_bool('SVN_CHECK_ENABLED'):
            logger.info("ℹ️ SVN 检查已禁用")
            return
        
        # 获取配置
        repositories_config = get_config_str('SVN_REPOSITORIES')
        check_limit = get_config_int('SVN_CHECK_LIMIT')
        
        if not repositories_config:
            logger.warning("⚠️ 未配置 SVN 仓库，跳过 SVN 检查")
            return
        
        logger.info(f"📂 开始检查 SVN 仓库: {repositories_config[:50]}...")
        
        # 执行 SVN 检查
        handle_multiple_svn_repositories(
            repositories_config=repositories_config,
            check_limit=check_limit
        )
        
        logger.info("✅ SVN 检查任务完成")
        
    except Exception as e:
        logger.error(f"❌ SVN 后台任务执行失败: {e}")
        logger.error(f"详细错误: {traceback.format_exc()}")


if __name__ == "__main__":
    main()
