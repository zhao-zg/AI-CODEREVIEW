"""
页面组件模块
"""

import streamlit as st
import requests
import os
import json
import datetime
from dotenv import load_dotenv
from biz.utils.config_manager import ConfigManager
from .utils import get_platform_status, get_review_stats, get_available_authors, get_available_projects
from .data_display import display_version_tracking_data, display_legacy_data

def apply_config_changes():
    """应用配置更改，使其立即生效"""
    # 先加载环境变量
    load_dotenv('conf/.env')
    
    success_count = 0
    total_attempts = 0
    
    try:
        # 方法1: 尝试通过 ConfigReloader 热重载
        try:
            from biz.utils.config_reloader import ConfigReloader
            reloader = ConfigReloader()
            result = reloader.reload_all_configs()
            
            if result.get("success", False):
                success_count += 1
                st.info("✅ 配置热重载成功")
            else:
                st.warning(f"⚠️ 配置热重载部分成功: {result.get('message', '未知错误')}")
                
            total_attempts += 1
            
        except Exception as e:
            st.warning(f"⚠️ 配置热重载失败: {e}")
        
        # 方法2: 尝试通过 API 端点重载配置
        try:
            # 使用API_URL配置
            api_url_base = os.environ.get('API_URL', 'http://localhost:5001')
            api_url = f"{api_url_base}/reload-config"
            
            response = requests.post(api_url, timeout=5)
            if response.status_code == 200:
                success_count += 1
                st.info("✅ API服务配置重载成功")
            else:
                st.warning(f"⚠️ API服务配置重载失败: {response.text}")
                
            total_attempts += 1
            
        except requests.exceptions.ConnectionError:
            st.info("ℹ️ API服务不可达，可能未启动")
        except Exception as e:
            st.warning(f"⚠️ API服务配置重载失败: {e}")
        
        # 方法3: 重新加载当前进程的环境变量
        try:
            load_dotenv("conf/.env", override=True)
            success_count += 1
            st.info("✅ UI进程环境变量重载成功")
            total_attempts += 1
            
        except Exception as e:
            st.warning(f"⚠️ UI进程环境变量重载失败: {e}")
        
        # 判断整体成功率
        if total_attempts == 0:
            return False
        
        success_rate = success_count / total_attempts
        return success_rate >= 0.5  # 50%以上成功率认为成功
        
    except Exception as e:
        st.error(f"❌ 应用配置更改时发生异常: {e}")
        return False

def test_current_configuration(reload_env=True):
    """测试当前配置的有效性"""
    # 可选择是否重新加载环境变量（测试时可以设为 False）
    if reload_env:
        load_dotenv('conf/.env')
    
    results = {
        "ai_model": {"status": "unknown", "message": ""},
        "database": {"status": "unknown", "message": ""},
        "gitlab": {"status": "unknown", "message": ""},
        "github": {"status": "unknown", "message": ""},
        "messaging": {"status": "unknown", "message": ""}
    }
    
    try:
        # 测试AI模型配置
        llm_provider = os.environ.get('LLM_PROVIDER', '').lower().strip()
        if llm_provider:
            ai_config_valid = False
            provider_message = ""
            
            if llm_provider == 'deepseek':
                api_key = os.environ.get('DEEPSEEK_API_KEY', '').strip()
                if api_key:
                    ai_config_valid = True
                    provider_message = "DeepSeek API密钥已配置"
                else:
                    provider_message = "DeepSeek已选择但API密钥未配置"
                    
            elif llm_provider == 'openai':
                api_key = os.environ.get('OPENAI_API_KEY', '').strip()
                if api_key:
                    ai_config_valid = True
                    provider_message = "OpenAI API密钥已配置"
                else:
                    provider_message = "OpenAI已选择但API密钥未配置"
                    
            elif llm_provider == 'zhipuai':
                api_key = os.environ.get('ZHIPUAI_API_KEY', '').strip()
                if api_key:
                    ai_config_valid = True
                    provider_message = "智谱AI API密钥已配置"
                else:
                    provider_message = "智谱AI已选择但API密钥未配置"
                    
            elif llm_provider == 'qwen':
                api_key = os.environ.get('QWEN_API_KEY', '').strip()
                if api_key:
                    ai_config_valid = True
                    provider_message = "Qwen API密钥已配置"
                else:
                    provider_message = "Qwen已选择但API密钥未配置"
                    
            elif llm_provider == 'ollama':
                api_base = os.environ.get('OLLAMA_API_BASE_URL', '').strip()
                model = os.environ.get('OLLAMA_API_MODEL', '').strip()
                if api_base and model:
                    ai_config_valid = True
                    provider_message = f"Ollama API地址已配置，模型: {model}"
                elif api_base:
                    provider_message = "Ollama API地址已配置但未指定模型"
                else:
                    provider_message = "Ollama已选择但API地址未配置"
                    
            elif llm_provider == 'jedi':
                api_key = os.environ.get('JEDI_API_KEY', '').strip()
                api_base = os.environ.get('JEDI_API_BASE_URL', '').strip()
                model = os.environ.get('JEDI_API_MODEL', '').strip()
                if api_key and api_base and model:
                    ai_config_valid = True
                    provider_message = f"Jedi API已配置，模型: {model}"
                elif api_key and api_base:
                    provider_message = "Jedi API密钥和地址已配置但未指定模型"
                elif api_key:
                    provider_message = "Jedi API密钥已配置但缺少API地址"
                else:
                    provider_message = "Jedi已选择但API密钥未配置"
            else:
                provider_message = f"不支持的AI模型提供商: {llm_provider}"
            
            if ai_config_valid:
                results["ai_model"] = {"status": "success", "message": provider_message}
            else:
                results["ai_model"] = {"status": "error", "message": provider_message}
        else:
            results["ai_model"] = {"status": "warning", "message": "未选择AI模型提供商"}
        
        # 测试数据库连接
        try:
            from biz.service.review_service import ReviewService
            review_service = ReviewService()
            # 简单测试数据库连接 - 只获取少量数据进行测试
            import time
            current_time = int(time.time())
            one_week_ago = current_time - (7 * 24 * 60 * 60)  # 一周前
            df = review_service.get_mr_review_logs(updated_at_gte=one_week_ago)
            results["database"] = {"status": "success", "message": f"数据库连接正常，最近一周有{len(df)}条记录"}
        except Exception as e:
            results["database"] = {"status": "error", "message": f"数据库连接失败: {str(e)[:100]}"}
        
        # 测试GitLab配置
        if os.environ.get('GITLAB_ENABLED', '').lower() == 'true':
            if os.environ.get('GITLAB_ACCESS_TOKEN') and os.environ.get('GITLAB_URL'):
                results["gitlab"] = {"status": "success", "message": "GitLab配置完整"}
            else:
                results["gitlab"] = {"status": "error", "message": "GitLab已启用但配置不完整"}
        else:
            results["gitlab"] = {"status": "info", "message": "GitLab功能未启用"}
        
        # 测试GitHub配置
        if os.environ.get('GITHUB_ENABLED', '').lower() == 'true':
            if os.environ.get('GITHUB_ACCESS_TOKEN'):
                results["github"] = {"status": "success", "message": "GitHub配置完整"}
            else:
                results["github"] = {"status": "error", "message": "GitHub已启用但配置不完整"}
        else:
            results["github"] = {"status": "info", "message": "GitHub功能未启用"}
        
        # 测试消息推送配置
        messaging_enabled = False
        messaging_status = []
        
        if os.environ.get('DINGTALK_ENABLED', '').lower() == 'true':
            if os.environ.get('DINGTALK_WEBHOOK_URL'):
                messaging_status.append("钉钉✅")
                messaging_enabled = True
            else:
                messaging_status.append("钉钉❌")
        
        if os.environ.get('WECOM_ENABLED', '').lower() == 'true':
            if os.environ.get('WECOM_WEBHOOK_URL'):
                messaging_status.append("企业微信✅")
                messaging_enabled = True
            else:
                messaging_status.append("企业微信❌")
        
        if os.environ.get('FEISHU_ENABLED', '').lower() == 'true':
            if os.environ.get('FEISHU_WEBHOOK_URL'):
                messaging_status.append("飞书✅")
                messaging_enabled = True
            else:
                messaging_status.append("飞书❌")
        
        if messaging_enabled:
            results["messaging"] = {"status": "success", "message": f"消息推送: {', '.join(messaging_status)}"}
        elif messaging_status:
            results["messaging"] = {"status": "warning", "message": f"消息推送配置不完整: {', '.join(messaging_status)}"}
        else:
            results["messaging"] = {"status": "info", "message": "消息推送功能未启用"}
            
    except Exception as e:
        results["error"] = {"status": "error", "message": f"配置测试异常: {e}"}
    
    return results

def display_test_results(results):
    """显示配置测试结果"""
    st.markdown("#### 🧪 配置测试结果")
    
    for component, result in results.items():
        status = result["status"]
        message = result["message"]
        
        if status == "success":
            st.success(f"✅ {component.upper()}: {message}")
        elif status == "error":
            st.error(f"❌ {component.upper()}: {message}")
        elif status == "warning":
            st.warning(f"⚠️ {component.upper()}: {message}")
        elif status == "info":
            st.info(f"ℹ️ {component.upper()}: {message}")
        else:
            st.text(f"❓ {component.upper()}: {message}")

def data_analysis_page():
    """数据分析页面 - 优化版本"""
    # 页面标题
    st.markdown("""
    <div class="config-card">
        <h2 style="margin: 0; text-align: center;">📊 代码审查数据分析</h2>
        <p style="margin: 0.5rem 0 0 0; text-align: center; font-size: 1.1rem;">分析代码审查数据，洞察代码质量趋势</p>
    </div>
    """, unsafe_allow_html=True)
      # 获取平台开关配置
    from biz.utils.config_manager import ConfigManager
    config_manager = ConfigManager()
    try:
        platforms = get_platform_status(config_manager)
        
        # 检查是否有启用的平台
        if not any(platforms.values()):
            st.warning("⚠️ 所有代码托管平台都已禁用，请在配置管理中启用至少一个平台。")
            with st.expander("💡 如何启用平台？"):
                st.markdown("""
                1. 点击侧边栏的 "⚙️ 配置管理"
                2. 在 "平台开关配置" 部分启用需要的平台
                3. 保存配置并刷新页面
                """)
            return
        
        # 使用缓存获取审查统计数据
        with st.spinner("📊 正在加载统计数据..."):
            review_stats = get_review_stats(platforms)
        
        # 显示整体数据概览
        _display_data_overview(review_stats, platforms)
        
        # 分隔线
        st.markdown("---")
        
        # 数据分析主体
        _display_detailed_analysis(review_stats, platforms)
        
    except Exception as e:
        st.error(f"❌ 加载数据分析页面失败: {e}")
        with st.expander("🔧 故障排除"):
            st.markdown("""
            **可能的原因：**
            1. 配置文件损坏或缺失
            2. 数据库连接问题
            3. 权限不足
            
            **解决方案：**
            1. 检查配置管理页面的配置项
            2. 重启应用程序
            3. 查看日志文件获取详细错误信息
            """)

def _display_data_overview(review_stats, platforms):
    """显示数据概览"""
    st.markdown("### 📈 数据概览")
    
    # 计算总数
    total_reviews = sum([
        review_stats.get('mr_count', 0),
        review_stats.get('push_count', 0), 
        review_stats.get('svn_count', 0),
        review_stats.get('github_count', 0)
    ])
    
    # 概览指标
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        st.metric(
            label="📊 总审查数",
            value=f"{total_reviews:,}",
            help="所有平台的审查记录总数"
        )
    
    with col2:
        active_platforms = sum(platforms.values())
        st.metric(
            label="🔗 活跃平台", 
            value=f"{active_platforms}/3",
            help="已启用的代码托管平台数量"
        )
    
    with col3:
        # 计算最活跃的平台
        platform_counts = {
            'GitLab': review_stats.get('mr_count', 0) + review_stats.get('push_count', 0),
            'SVN': review_stats.get('svn_count', 0),
            'GitHub': review_stats.get('github_count', 0)
        }
        most_active = max(platform_counts, key=platform_counts.get) if total_reviews > 0 else "无"
        st.metric(
            label="🏆 主力平台",
            value=most_active,
            help="审查记录最多的平台"
        )
    
    with col4:
        # 今日新增（模拟数据，实际需要从数据库查询）
        st.metric(
            label="📅 近7天",
            value="暂无",
            help="最近7天的审查记录数"
        )

def _display_detailed_analysis(review_stats, platforms):
    """显示详细数据分析"""
    st.markdown("### 🔍 详细数据分析")
    
    # 根据平台开关动态生成可用的审查类型
    available_types = []
    type_labels = {}
    
    # 根据实际数据显示可用类型
    if platforms.get('gitlab') and review_stats.get('mr_count', 0) > 0:
        available_types.append('mr')
        type_labels['mr'] = f"🔀 GitLab MR ({review_stats['mr_count']} 条)"
    
    if platforms.get('gitlab') and review_stats.get('push_count', 0) > 0:
        available_types.append('push')
        type_labels['push'] = f"📤 GitLab Push ({review_stats['push_count']} 条)"
    
    if platforms.get('svn') and review_stats.get('svn_count', 0) > 0:
        available_types.append('svn')
        type_labels['svn'] = f"📂 SVN 提交 ({review_stats['svn_count']} 条)"
    
    if platforms.get('github') and review_stats.get('github_count', 0) > 0:
        available_types.append('github')
        type_labels['github'] = f"🐙 GitHub ({review_stats['github_count']} 条)"
    
    # 如果没有数据但平台启用了，显示暂无数据提示
    if not available_types:
        enabled_platforms = [k for k, v in platforms.items() if v]
        if enabled_platforms:
            st.info(f"📊 已启用的平台 ({', '.join(enabled_platforms)}) 暂无审查数据")
            st.markdown("""
            **💡 可能的原因：**
            - 系统刚配置完成，还没有审查记录
            - 审查功能尚未触发
            - 数据同步延迟
            
            **建议操作：**
            - 检查Webhook配置是否正确
            - 查看应用日志确认审查功能是否正常工作
            - 手动触发一次代码提交测试
            """)
        return
    
    # 审查类型选择
    col_select, col_refresh = st.columns([3, 1])
    
    with col_select:
        review_type = st.selectbox(
            "选择审查类型",
            available_types,
            format_func=lambda x: type_labels.get(x, x),
            help="选择要分析的代码审查类型"
        )
    
    with col_refresh:
        st.markdown("<br>", unsafe_allow_html=True)  # 对齐按钮
        if st.button("🔄 刷新数据", key="refresh_data_btn", help="刷新页面数据"):
            st.rerun()
    
    # 高级筛选选项
    with st.expander("🔍 高级筛选选项", expanded=False):
        filter_col1, filter_col2 = st.columns(2)
        
        with filter_col1:
            # 作者筛选 - 优化加载性能
            with st.spinner("加载作者列表..."):
                available_authors = get_available_authors([review_type])
            
            selected_authors = st.multiselect(
                "筛选作者", 
                available_authors,
                help="选择要分析的作者，留空表示包含所有作者"
            )
            
            # 项目筛选
            with st.spinner("加载项目列表..."):
                available_projects = get_available_projects([review_type])
            
            selected_projects = st.multiselect(
                "筛选项目",
                available_projects,
                help="选择要分析的项目，留空表示包含所有项目"
            )
        
        with filter_col2:
            # 时间范围筛选 - 提供预设选项
            st.markdown("**时间范围**")
            time_preset = st.radio(
                "快速选择",
                ["自定义", "最近7天", "最近30天", "最近90天"],
                horizontal=True,
                help="选择分析的时间范围"
            )
            
            if time_preset == "自定义":
                date_range = st.date_input(
                    "自定义时间范围",
                    value=(),
                    help="选择自定义时间范围"
                )
            else:
                # 计算预设时间范围
                from datetime import datetime, timedelta
                today = datetime.now().date()
                
                if time_preset == "最近7天":
                    date_range = (today - timedelta(days=7), today)
                elif time_preset == "最近30天":
                    date_range = (today - timedelta(days=30), today)
                elif time_preset == "最近90天":
                    date_range = (today - timedelta(days=90), today)
                
                st.info(f"时间范围: {date_range[0]} 到 {date_range[1]}")
            
            # 评分范围筛选
            score_range = st.slider(
                "评分范围",
                min_value=0,
                max_value=100,
                value=(0, 100),
                help="选择评分范围"
            )
      # 显示选中类型的详细数据
    if review_type:
        # 处理时间范围
        processed_date_range = None
        if hasattr(date_range, '__len__') and len(date_range) == 2:
            processed_date_range = date_range
        elif hasattr(date_range, '__len__') and len(date_range) == 1:
            processed_date_range = (date_range[0], date_range[0])
        
        # 显示版本追踪数据
        with st.spinner(f"📊 正在加载 {review_type.upper()} 数据..."):
            display_version_tracking_data(
                review_type=review_type,
                authors=selected_authors if selected_authors else None,
                projects=selected_projects if selected_projects else None,
                date_range=processed_date_range,
                score_range=score_range            )

# 支持的 AI 供应商（与「🤖 AI模型」标签页中的顺序保持一致）
LLM_PROVIDERS = ["deepseek", "openai", "zhipuai", "qwen", "jedi", "ollama"]

# 思考程度可选项（默认 high 开启深度思考；档位只增强推理深度，输出温度统一低温保证审查稳定）
THINKING_LEVELS = ["off", "low", "medium", "high", "max"]
THINKING_LEVEL_LABELS = {
    "off": "关闭（不思考）",
    "low": "低（轻量推理）",
    "medium": "中（平衡）",
    "high": "高（深度推理，默认）",
    "max": "最高（极限推理，最慢最贵）",
}
# 思考程度 → 请求参数的具体含义（随供应商展示在 help 中，2026-08 简化规则：开启思考不传 temperature）
THINKING_LEVEL_HELP = {
    "deepseek": "开启思考：只传 reasoning_effort + thinking，不传 temperature；关闭（off）：temperature=0.0（官方代码场景建议）",
    "openai": "通用 OAI 兼容网关：开启思考只传 reasoning_effort 不传 temperature（new-api/one-api 等转换型中转站会自动翻译为下游原生参数）；关闭（off）传低温 0.2",
    "zhipuai": "开启思考：只传 thinking 不传 temperature；关闭（off）传低温 0.2（旧非思考模型请保持 off）",
    "qwen": "qwen3 系开启思考：enable_thinking + thinking_budget（高=8192 / 最高=16384 tokens），不传 temperature；关闭（off）传低温 0.2",
    "jedi": "Jedi 网关无原生思考参数，用 temperature 档位模拟思考强度",
    "ollama": "开启思考：think=True 不传 temperature；关闭（off）think=False + 低温 0.2（需要较新的 Ollama 版本）",
}
# 各供应商默认上下文窗口（Tokens），随模型调整（2026-08 官方规格：
# deepseek-v4 / qwen3.7+/3.8 / glm-5.2 均为 1M；gpt-5 基础 128K；Jedi/Ollama 取决于部署）
DEFAULT_CONTEXT_WINDOWS = {
    "deepseek": 1048576,
    "openai": 1048576,
    "zhipuai": 1048576,
    "qwen": 1048576,
    "jedi": 65536,
    "ollama": 65536,
}

# 配置总览的分类定义
CONFIG_CATEGORIES = {
    "🤖 AI模型": ["LLM_PROVIDER", "DEEPSEEK_API_KEY", "DEEPSEEK_API_BASE_URL", "DEEPSEEK_API_MODEL",
                "DEEPSEEK_THINKING_LEVEL", "DEEPSEEK_CONTEXT_WINDOW",
                "OPENAI_API_KEY", "OPENAI_API_BASE_URL", "OPENAI_API_MODEL",
                "OPENAI_THINKING_LEVEL", "OPENAI_CONTEXT_WINDOW",
                "ZHIPUAI_API_KEY", "ZHIPUAI_API_MODEL",
                "ZHIPUAI_THINKING_LEVEL", "ZHIPUAI_CONTEXT_WINDOW",
                "QWEN_API_KEY", "QWEN_API_BASE_URL", "QWEN_API_MODEL",
                "QWEN_THINKING_LEVEL", "QWEN_CONTEXT_WINDOW",
                "JEDI_API_KEY", "JEDI_API_BASE_URL", "JEDI_API_MODEL",
                "JEDI_THINKING_LEVEL", "JEDI_CONTEXT_WINDOW",
                "OLLAMA_API_BASE_URL", "OLLAMA_API_MODEL",
                "OLLAMA_THINKING_LEVEL", "OLLAMA_CONTEXT_WINDOW"],
    "🎯 审查设置": ["SUPPORTED_EXTENSIONS", "EXCLUDE_PATTERNS",
                "SVN_DIFF_CONTEXT_LINES",
                "AGENTIC_REVIEW_ENABLED", "AGENTIC_REVIEW_MAX_TOOL_ROUNDS",
                "EXCEL_REVIEW_ENABLED", "EXCEL_SUPPORTED_EXTENSIONS",
                "EXCEL_REVIEW_MAX_ROWS", "EXCEL_REVIEW_MAX_SHEETS", "EXCEL_REVIEW_MAX_FILES",
                "VERSION_TRACKING_ENABLED", "REUSE_PREVIOUS_REVIEW_RESULT", "VERSION_TRACKING_RETENTION_DAYS"],
    "🔀 平台开关": ["SVN_CHECK_ENABLED", "GITLAB_ENABLED", "GITHUB_ENABLED"],
    "🔗 GitLab": ["GITLAB_URL", "GITLAB_ACCESS_TOKEN", "PUSH_REVIEW_ENABLED",
                "MERGE_REVIEW_ONLY_PROTECTED_BRANCHES_ENABLED"],
    "🐙 GitHub": ["GITHUB_URL", "GITHUB_ACCESS_TOKEN"],
    "📂 SVN": ["SVN_REVIEW_ENABLED", "SVN_CHECK_CRONTAB", "SVN_CHECK_LIMIT", "SVN_REPOSITORIES",
             "MERGE_DETECTION_THRESHOLD"],
    "🔔 通知推送": ["NOTIFICATION_MODE", "DINGTALK_ENABLED", "DINGTALK_WEBHOOK_URL",
                "WECOM_ENABLED", "WECOM_WEBHOOK_URL", "FEISHU_ENABLED", "FEISHU_WEBHOOK_URL",
                "EXTRA_WEBHOOK_ENABLED", "EXTRA_WEBHOOK_URL"],
    "🖥️ 系统运行": ["API_PORT", "API_URL", "UI_PORT", "UI_URL", "TZ", "LOG_LEVEL", "LOG_FILE",
                 "LOG_MAX_BYTES", "LOG_BACKUP_COUNT", "QUEUE_DRIVER", "REDIS_HOST", "REDIS_PORT",
                 "REPORT_CRONTAB_EXPRESSION"],
    "👤 Dashboard": ["DASHBOARD_USER", "DASHBOARD_PASSWORD"],
}

# 需要在界面上打码的配置项关键字
SENSITIVE_KEY_HINTS = ("PASSWORD", "TOKEN", "KEY", "SECRET", "WEBHOOK")

# 环境快速配置模板（只覆盖列出的配置项）
ENV_TEMPLATES = {
    "🔧 开发环境": {
        "LLM_PROVIDER": "deepseek",
        "LOG_LEVEL": "DEBUG",
        "SVN_CHECK_ENABLED": "1",
        "GITLAB_ENABLED": "1",
        "GITHUB_ENABLED": "1",
        "DINGTALK_ENABLED": "0",
        "WECOM_ENABLED": "0",
        "FEISHU_ENABLED": "0",
    },
    "🚀 生产环境": {
        "LLM_PROVIDER": "openai",
        "LOG_LEVEL": "INFO",
        "SVN_CHECK_ENABLED": "1",
        "GITLAB_ENABLED": "1",
        "GITHUB_ENABLED": "1",
        "DINGTALK_ENABLED": "1",
        "WECOM_ENABLED": "1",
        "FEISHU_ENABLED": "1",
    },
    "🧪 测试环境": {
        "LLM_PROVIDER": "ollama",
        "LOG_LEVEL": "DEBUG",
        "SVN_CHECK_ENABLED": "1",
        "GITLAB_ENABLED": "1",
        "GITHUB_ENABLED": "0",
        "DINGTALK_ENABLED": "0",
        "WECOM_ENABLED": "0",
        "FEISHU_ENABLED": "0",
    },
}


def _is_sensitive_key(key):
    """判断配置项是否为敏感信息"""
    return any(hint in key.upper() for hint in SENSITIVE_KEY_HINTS)


def _env_int(env_config, key, default):
    """安全地把配置项解析为整数，解析失败时回退默认值，避免脏配置导致配置页无法打开"""
    try:
        return int(str(env_config.get(key, "")).strip() or default)
    except (TypeError, ValueError):
        return default


def _env_float(env_config, key, default):
    """安全地把配置项解析为浮点数，解析失败时回退默认值"""
    try:
        return float(str(env_config.get(key, "")).strip() or default)
    except (TypeError, ValueError):
        return default


def _render_thinking_controls(env_config, provider, default_ctx):
    """渲染某个 AI 供应商的「思考程度 + 上下文窗口」控件，返回 (thinking_level, context_window)

    :param provider: 供应商小写名，如 deepseek / qwen
    :param default_ctx: 该供应商默认上下文窗口（Tokens）
    """
    prefix = provider.upper()
    # 注意：本函数会被 6 个供应商卡片各调用一次，Streamlit 控件必须带唯一 key，
    # 否则相同 label 的控件会因自动生成 ID 相同而报错（multiple elements with the same ID）。
    current_level = str(env_config.get(f"{prefix}_THINKING_LEVEL") or "high").lower().strip()
    thinking_level = st.selectbox(
        "思考程度",
        THINKING_LEVELS,
        index=THINKING_LEVELS.index(current_level) if current_level in THINKING_LEVELS else 0,
        format_func=lambda x: THINKING_LEVEL_LABELS.get(x, x),
        key=f"thinking_level_{provider}",
        help=f"控制模型在回答前的推理强度，默认 high（开启深度思考）。"
             f"简化规则：开启思考时只下发思考参数、不传 temperature；关闭（off）时传低温保证审查输出稳定。"
             f"{THINKING_LEVEL_HELP.get(provider, '')}",
    )
    context_window = st.number_input(
        "上下文窗口 (Tokens)",
        min_value=4096, max_value=2000000, step=4096,
        value=_env_int(env_config, f"{prefix}_CONTEXT_WINDOW", default_ctx),
        key=f"context_window_{provider}",
        help="所选模型的上下文窗口大小。「🎯 审查设置」中的「单次审查最大 Token 数」不应超过此值，"
             "否则审查内容会被模型截断",
    )
    return thinking_level, context_window


def _mask_value(value):
    """对敏感配置值打码，仅保留末尾4位便于核对"""
    if not value:
        return "未设置"
    return "••••••••" + value[-4:] if len(value) > 4 else "••••••••"


def _render_config_summary(env_config):
    """渲染配置页顶部的状态摘要"""
    enabled_platforms = [
        name for key, name in (
            ("SVN_CHECK_ENABLED", "SVN"),
            ("GITLAB_ENABLED", "GitLab"),
            ("GITHUB_ENABLED", "GitHub"),
        ) if env_config.get(key, "0") == "1"
    ]
    enabled_channels = [
        name for key, name in (
            ("DINGTALK_ENABLED", "钉钉"),
            ("WECOM_ENABLED", "企业微信"),
            ("FEISHU_ENABLED", "飞书"),
            ("EXTRA_WEBHOOK_ENABLED", "自定义"),
        ) if env_config.get(key, "0") == "1"
    ]
    configured_count = len([v for v in env_config.values() if v and str(v).strip()])
    total_count = len(env_config)

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("当前AI供应商", env_config.get("LLM_PROVIDER") or "未配置")
    col2.metric("已启用平台", "、".join(enabled_platforms) if enabled_platforms else "无")
    col3.metric("通知渠道", "、".join(enabled_channels) if enabled_channels else "无")
    col4.metric("配置完成度", f"{configured_count}/{total_count}" if total_count else "0/0")


def _save_env_config(config_manager, updates, removed_keys=None):
    """保存环境配置：与磁盘上的现有配置合并后整体写回

    ConfigManager.save_env_config 会整体重写 conf/.env，若只传入表单字段，
    界面上没有覆盖到的配置项（如 SVN_CHECK_CRONTAB 等）会被静默丢弃，因此先合并。
    :param removed_keys: 需要从 .env 中真正移除的键（如用户在 UI 上删掉的按线定制 webhook 键）。
        不能写成空值——_get_webhook_url 会匹配到空值导致推送发往空地址而失败，必须整体删除。
    """
    merged = config_manager.get_env_config() or {}
    if removed_keys:
        for key in removed_keys:
            merged.pop(key, None)
    merged.update({key: ("" if value is None else str(value)) for key, value in updates.items()})
    return config_manager.save_env_config(merged)


# ============================ 按项目 / SVN 线定制推送地址（KEY=VALUE 编辑器） ============================

_EXTRA_WEBHOOK_PREFIXES = ("DINGTALK", "WECOM", "FEISHU", "EXTRA")


def _is_extra_webhook_key(key: str) -> bool:
    """判断是否为按项目/SVN线定制的附加 webhook 键（形如 DINGTALK_WEBHOOK_URL_TRUNK）。

    仅匹配"基础地址带后缀"的键（DINGTALK_WEBHOOK_URL_TRUNK），不匹配基础键本身
    （DINGTALK_WEBHOOK_URL）——基础键在表单里有独立输入框。
    """
    if not key:
        return False
    for prefix in _EXTRA_WEBHOOK_PREFIXES:
        base = f"{prefix}_WEBHOOK_URL_"
        if key.startswith(base) and len(key) > len(base):
            return True
    return False


def _format_extra_webhook_config(env_config: dict) -> str:
    """把 env_config 中的附加 webhook 键格式化为 KEY=VALUE 多行文本（编辑器初始内容）"""
    lines = []
    for key in sorted(env_config.keys()):
        if _is_extra_webhook_key(key) and env_config.get(key):
            lines.append(f"{key}={env_config.get(key)}")
    return "\n".join(lines)


def _parse_extra_webhook_config(text: str):
    """解析 KEY=VALUE 多行文本（# 开头为注释）→ (updates: dict, errors: list)"""
    updates = {}
    errors = []
    for line_no, raw in enumerate((text or "").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            errors.append(f"第{line_no}行缺少 '=': {line}")
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not _is_extra_webhook_key(key):
            errors.append(f"第{line_no}行键名不合法（须以 DINGTALK/WECOM/FEISHU/EXTRA_WEBHOOK_URL_ 开头并带后缀）: {key}")
            continue
        if not value:
            errors.append(f"第{line_no}行 {key} 值为空")
            continue
        updates[key] = value
    return updates, errors


# ============================ SVN 仓库管理（表单 + JSON 双模式） ============================

def _validate_svn_repo(repo, existing, exclude_idx=None):
    """校验单个 SVN 仓库配置：必填字段 + name 唯一性。返回错误列表（空表示通过）"""
    errors = []
    name = str(repo.get("name", "")).strip()
    if not name:
        errors.append("仓库名称 (name) 不能为空")
    if not str(repo.get("remote_url", "")).strip():
        errors.append("远程 URL (remote_url) 不能为空")
    if not str(repo.get("local_path", "")).strip():
        errors.append("本地检出路径 (local_path) 不能为空")
    if name:
        for i, candidate in enumerate(existing):
            if exclude_idx is not None and i == exclude_idx:
                continue
            if exclude_idx is None and candidate is repo:
                continue
            if str(candidate.get("name", "")).strip() == name:
                errors.append(f"仓库名称 '{name}' 已存在，请使用唯一名称")
                break
    return errors


def _render_svn_repo_form(idx, repo, is_new=False):
    """渲染单个 SVN 仓库的添加/编辑表单（在 popover 中使用）

    :param idx: 仓库在列表中的下标；新增时传 "new"（仅用于生成唯一控件 key）
    :param repo: 当前仓库配置 dict；新增时传 {}
    """
    prefix = f"f_{idx}_"
    name = st.text_input("仓库名称 *", value=repo.get("name", ""), key=f"{prefix}name", placeholder="project_main")
    remote_url = st.text_input("远程 URL *", value=repo.get("remote_url", ""), key=f"{prefix}url",
                               placeholder="svn://192.168.0.220/project/trunk")
    local_path = st.text_input("本地检出路径 *", value=repo.get("local_path", ""), key=f"{prefix}path",
                               placeholder="data/svn/project_main")
    username = st.text_input("用户名", value=repo.get("username", ""), key=f"{prefix}user")
    has_pwd = bool(repo.get("password"))
    password = st.text_input(
        "密码", type="password", value=repo.get("password", ""), key=f"{prefix}pwd",
        help="已设置密码时以占位符显示，留空表示保持不变" if has_pwd else "SVN 访问密码（可选）"
    )
    if not password and has_pwd:
        password = repo.get("password")  # 留空继承原密码

    col_hours, col_limit = st.columns(2)
    with col_hours:
        check_hours = st.number_input("检查范围 (小时)", min_value=1, max_value=720,
                                      value=_env_int(repo, "check_hours", 24),
                                      key=f"{prefix}hours", help="检查最近多少小时的提交，默认 24")
    with col_limit:
        check_limit = st.number_input("单次检查最大提交数", min_value=1, max_value=1000,
                                      value=_env_int(repo, "check_limit", 100), key=f"{prefix}limit")

    col_cron, col_merge = st.columns(2)
    with col_cron:
        check_crontab = st.text_input("自定义检查周期 (Cron)", value=repo.get("check_crontab", ""),
                                      key=f"{prefix}cron", placeholder="留空使用全局默认",
                                      help="可选，覆盖全局 SVN_CHECK_CRONTAB，如 0 2 * * *")
    with col_merge:
        merge_raw = repo.get("enable_merge_review", True)
        if isinstance(merge_raw, str):
            merge_raw = merge_raw.lower() in ("1", "true", "yes")
        # 注意：此项控制「是否审查 merge 提交」，与检测逻辑无关。
        # 默认勾选 = merge 提交照常审查，此时不会执行任何 merge 检测。
        enable_merge = st.checkbox("审查 Merge 提交", value=merge_raw,
                                   key=f"{prefix}merge",
                                   help="取消勾选后，该仓库识别出的 merge 提交将跳过 AI 审查")

    if st.button("✅ 添加仓库" if is_new else "✅ 保存修改", type="primary", key=f"{prefix}save",
                 use_container_width=True):
        new_repo = {
            "name": name.strip(),
            "remote_url": remote_url.strip(),
            "local_path": local_path.strip(),
            "username": username.strip(),
            "password": password,
            "check_hours": int(check_hours),
            "check_limit": int(check_limit),
            "check_crontab": check_crontab.strip(),
            "enable_merge_review": enable_merge,
        }
        # 移除空的可选字段，保持配置整洁
        for opt_key in ("username", "password", "check_crontab"):
            if not new_repo.get(opt_key):
                new_repo.pop(opt_key, None)
        errors = _validate_svn_repo(new_repo, st.session_state["svn_repos"],
                                    exclude_idx=None if is_new else idx)
        if errors:
            st.session_state["svn_form_error"] = "；".join(errors)
        else:
            if is_new:
                st.session_state["svn_repos"].append(new_repo)
            else:
                st.session_state["svn_repos"][idx] = new_repo
            st.session_state.pop("svn_form_error", None)
        st.rerun()


# ============================ Prompt 模板管理 ============================

PROMPT_TEMPLATES_FILE = "conf/prompt_templates.yml"
PROMPT_TEMPLATES_DIST_FILE = "conf_templates/prompt_templates.yml"

# 各模板 user_prompt 的必填占位符（user_prompt 运行时走 str.format()，缺失会抛 KeyError 导致审查失败）
PROMPT_REQUIRED_PLACEHOLDERS = {
    "code_review_prompt": ("diffs_text", "commits_text"),
    "code_review_batch_prompt": ("diffs_text", "commits_text"),
    "code_review_merge_prompt": ("batch_results", "commits_text"),
    "code_review_agentic_prompt": ("diffs_text", "commits_text"),
    "excel_review_prompt": ("commits_text", "change_summary", "rule_issues", "table_content", "table_statistics"),
}

# 模板展示名（未列出的模板用原始 key 展示）
PROMPT_LABELS = {
    "code_review_prompt": "📌 主审查（单次提交的标准完整审查）",
    "code_review_batch_prompt": "📦 分批审查（变更文件多/超 Token 限制时逐批审查）",
    "code_review_merge_prompt": "🔗 合并报告（多批审查结果汇总为一份统一报告）",
    "code_review_agentic_prompt": "🤖 Agentic 审查（工具调用式，可读完整文件/检索代码库）",
    "excel_review_prompt": "📊 Excel 配置表审查（配置表规则与 AI 语义检查）",
}


def _load_prompt_templates():
    """读取 conf/prompt_templates.yml；不存在/解析失败时回退 conf_templates/ 默认模板"""
    import yaml
    for path in (PROMPT_TEMPLATES_FILE, PROMPT_TEMPLATES_DIST_FILE):
        try:
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    data = yaml.safe_load(f) or {}
                if isinstance(data, dict):
                    return data
        except Exception:
            continue
    return {}


def _scan_prompt_keys(prompt_config):
    """动态扫描所有顶层 *_prompt 模板 key（保持文件中的出现顺序）"""
    return [k for k in prompt_config.keys() if isinstance(k, str) and k.endswith("_prompt")]


def _check_prompt_template(pkey, cfg):
    """校验单个模板完整性，返回 (状态, 问题列表)"""
    issues = []
    if not isinstance(cfg, dict):
        return "⚠️ 格式错误", [f"{pkey} 不是字典"]
    sys_prompt = cfg.get("system_prompt") or ""
    usr_prompt = cfg.get("user_prompt") or ""
    if not str(sys_prompt).strip():
        issues.append("缺少 system_prompt")
    if not str(usr_prompt).strip():
        issues.append("缺少 user_prompt")
    # user_prompt 走 str.format()：检查必填占位符
    for ph in PROMPT_REQUIRED_PLACEHOLDERS.get(pkey, ()):
        if "{" + ph + "}" not in str(usr_prompt):
            issues.append(f"user_prompt 缺少占位符 {{{ph}}}")
    # user_prompt 花括号必须配对（str.format() 会解析）；system_prompt 走 Jinja2 不检查
    if str(usr_prompt).count("{") != str(usr_prompt).count("}"):
        issues.append("user_prompt 花括号不配对（str.format() 会解析失败）")
    status = "✅ 完整" if not issues else "⚠️ 需检查"
    return status, issues


def _save_prompt_template(pkey, system_text, user_text):
    """merge 语义保存单个模板：只更新该模板，其余模板/字段原样保留；写盘前自动备份"""
    import shutil
    import yaml
    data = _load_prompt_templates()
    data[pkey] = {"system_prompt": system_text, "user_prompt": user_text}
    os.makedirs(os.path.dirname(PROMPT_TEMPLATES_FILE), exist_ok=True)
    if os.path.exists(PROMPT_TEMPLATES_FILE):
        shutil.copy2(PROMPT_TEMPLATES_FILE, PROMPT_TEMPLATES_FILE + ".backup")
    with open(PROMPT_TEMPLATES_FILE, "w", encoding="utf-8") as f:
        yaml.dump(data, f, default_flow_style=False, allow_unicode=True, sort_keys=False)
    return True


def _restore_prompt_template(pkey):
    """从 conf_templates/ 恢复单个模板为默认内容（merge 写回），返回 (成功, 错误信息)"""
    import yaml
    if not os.path.exists(PROMPT_TEMPLATES_DIST_FILE):
        return False, "未找到默认模板文件 conf_templates/prompt_templates.yml"
    try:
        with open(PROMPT_TEMPLATES_DIST_FILE, "r", encoding="utf-8") as f:
            dist_data = yaml.safe_load(f) or {}
    except Exception as e:
        return False, f"读取默认模板文件失败: {e}"
    dcfg = dist_data.get(pkey)
    if not isinstance(dcfg, dict):
        return False, f"默认模板中未找到 {pkey}"
    _save_prompt_template(pkey, dcfg.get("system_prompt", "") or "", dcfg.get("user_prompt", "") or "")
    return True, ""


def _clear_prompt_editor_state():
    """切换模板时清空编辑区草稿，强制下次渲染使用新模板的 value（保留 selectbox 自身的 key）"""
    for k in [k for k in st.session_state.keys() if k.startswith("prompt_editor_") and k != "prompt_editor_select"]:
        del st.session_state[k]


# ============================ 项目审查规则管理 ============================

PROJECT_RULES_FILE = "conf/project_rules.yml"
PROJECT_RULES_DIST_FILE = "conf_templates/project_rules.yml"
PROJECT_RULES_DIR = "conf/project_rules"
PROJECT_RULES_DIST_DIR = "conf_templates/project_rules"

COMPLIANCE_CHECK_OPTIONS = [
    ("typo", "错别字"),
    ("traditional", "繁体字（应统一为简体）"),
    ("dirty_char", "脏字符 / 日文假名残留"),
]


def _load_project_rules_config():
    """读取 conf/project_rules.yml；不存在/解析失败时回退 conf_templates/ 默认配置"""
    import yaml
    for path in (PROJECT_RULES_FILE, PROJECT_RULES_DIST_FILE):
        if not os.path.exists(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
        except Exception as e:
            raise ValueError(f"解析 {path} 失败: {e}") from e
        if not isinstance(data, dict):
            raise ValueError(f"{path} 顶层必须是字典")
        return data
    return {}


def _save_project_rules_config(config):
    """保存项目规则配置，写盘前自动备份到 project_rules.yml.backup"""
    import shutil
    import yaml
    os.makedirs(os.path.dirname(PROJECT_RULES_FILE), exist_ok=True)
    if os.path.exists(PROJECT_RULES_FILE):
        shutil.copy2(PROJECT_RULES_FILE, PROJECT_RULES_FILE + ".backup")
    with open(PROJECT_RULES_FILE, "w", encoding="utf-8") as f:
        yaml.dump(config or {}, f, default_flow_style=False, allow_unicode=True, sort_keys=False)
    return True


def _find_project_rule_file(project_name):
    """查找 conf/project_rules/<项目>.yml|.yaml|.json 独立规则文件"""
    for ext in (".yml", ".yaml", ".json"):
        candidate = os.path.join(PROJECT_RULES_DIR, f"{project_name}{ext}")
        if os.path.isfile(candidate):
            return candidate
    return None


def _read_rule_file(path):
    import yaml
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) if path.lower().endswith((".yml", ".yaml")) else json.load(f)
    except Exception as e:
        raise ValueError(f"解析规则文件 {path} 失败: {e}") from e
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError(f"规则文件 {path} 顶层必须是字典")
    return data


def _write_rule_file(path, config):
    import shutil
    import yaml
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        shutil.copy2(path, path + ".backup")
    with open(path, "w", encoding="utf-8") as f:
        if path.lower().endswith(".json"):
            json.dump(config or {}, f, ensure_ascii=False, indent=2)
        else:
            yaml.dump(config or {}, f, default_flow_style=False, allow_unicode=True, sort_keys=False)
    return True


def _safe_project_filename(name):
    """把项目名规范为可用作术语表/规则文件名的安全名称（防目录穿越）"""
    import re
    safe = re.sub(r'[\\/:*?"<>|\s]+', "_", str(name or "").strip()).strip("._")
    return safe


def _list_template_glossary_files():
    """列出 conf_templates/project_rules 下可下载的示例术语表文件"""
    if not os.path.isdir(PROJECT_RULES_DIST_DIR):
        return []
    files = []
    for fname in sorted(os.listdir(PROJECT_RULES_DIST_DIR)):
        path = os.path.join(PROJECT_RULES_DIST_DIR, fname)
        if os.path.isfile(path) and fname.lower().endswith((".xlsx", ".xls", ".csv")):
            files.append(path)
    return files


def _format_term_rules_lines(term_rules):
    """把配置中的 term_rules 转为多行文本 `错误叫法 => 正确叫法 | 说明`"""
    lines = []
    if isinstance(term_rules, str):
        return [line.strip() for line in term_rules.splitlines() if line.strip()]
    if isinstance(term_rules, dict):
        if any(k in term_rules for k in ("wrong", "wrong_names", "old", "old_names", "from", "error")):
            term_rules = [term_rules]
        else:
            # 形如 {错误叫法: 正确叫法} 的映射
            for wrong, correct in term_rules.items():
                if isinstance(wrong, (list, tuple)):
                    wrong = "/".join(str(w).strip() for w in wrong if str(w).strip())
                if isinstance(correct, (list, tuple)):
                    correct = "/".join(str(c).strip() for c in correct if str(c).strip())
                wrong, correct = str(wrong).strip(), str(correct).strip()
                if wrong and correct:
                    lines.append(f"{wrong} => {correct}")
            return lines
    if not isinstance(term_rules, list):
        return lines
    for item in term_rules:
        if isinstance(item, str):
            lines.append(item)
        elif isinstance(item, dict):
            wrong = item.get("wrong", item.get("wrong_names", item.get("old",
                    item.get("old_names", item.get("from", item.get("error", ""))))))
            correct = item.get("correct", item.get("correct_names", item.get("right",
                    item.get("new", item.get("to", item.get("concept", ""))))))
            if isinstance(wrong, (list, tuple)):
                wrong = "/".join(str(w).strip() for w in wrong if str(w).strip())
            if isinstance(correct, (list, tuple)):
                correct = "/".join(str(c).strip() for c in correct if str(c).strip())
            wrong, correct = str(wrong).strip(), str(correct).strip()
            if wrong and correct:
                meaning = str(item.get("meaning", item.get("note", "")) or "").strip()
                lines.append(f"{wrong} => {correct}" + (f" | {meaning}" if meaning else ""))
    return lines


def _render_project_rules_tab():
    """项目审查规则管理：查看各项目规则概况，编辑中文合规开关、术语规则、附加提示，上传术语表"""
    import pandas as pd
    try:
        from biz.rules import available_projects_with_rules, rules_summary, load_project_rules
    except Exception as e:
        st.error(f"❌ 加载项目规则模块失败: {e}")
        return

    try:
        rules_config = _load_project_rules_config()
    except Exception as e:
        st.error(f"❌ 读取项目规则配置失败: {e}")
        return
    projects_map = rules_config.get("projects")
    if not isinstance(projects_map, dict):
        projects_map = {}
    try:
        available = available_projects_with_rules()
    except Exception:
        available = []
    project_names = []
    for name in list(projects_map.keys()) + list(available):
        name = str(name)
        if name and name not in project_names:
            project_names.append(name)

    st.caption("按项目配置「概念包装 / 术语用词」与「中文合规」规则，审查时自动注入提示词；"
               "Agentic 审查还会注册 `check_project_rules` 工具供 AI 主动查询。")
    st.caption("规则来源：`conf/project_rules.yml` 的 `projects.<项目>`、`conf/project_rules/<项目>.yml`、"
               "`conf/project_rules/<项目>.xlsx/.csv`（术语表）；多个来源自动合并。")

    try:
        summary = rules_summary()
        summary_projects = summary.get("projects") or {}
    except Exception as e:
        summary_projects = {}
        st.warning(f"⚠️ 读取项目规则概况失败: {e}")

    rows = []
    for name in project_names:
        info = summary_projects.get(name) or {}
        rows.append({
            "项目": name,
            "状态": "✅ 已启用" if info.get("enabled") else "⚪ 未启用 / 无有效规则",
            "术语规则": info.get("term_rules", 0),
            "错误叫法数": info.get("term_wrong_names", 0),
            "中文合规": "✅ 开启" if info.get("chinese_compliance") else "—",
            "附加提示": "有" if info.get("extra_prompt") else "—",
            "规则来源": "、".join(os.path.basename(s) for s in (info.get("sources") or [])) or "—",
        })
    if rows:
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    else:
        st.info("尚未配置任何项目规则。可在下方新建项目，或在 `conf/project_rules/` 放置 `<项目>.yml` / `<项目>.xlsx`。")

    st.markdown("---")
    select_options = project_names + ["（新建项目）"]
    selected = st.selectbox("选择要编辑的项目", select_options, key="project_rules_select")
    if selected == "（新建项目）":
        project_name = st.text_input(
            "新项目名称（需与 webhook 的 project_name 或 SVN 仓库 name 一致）",
            key="project_rules_new_name",
        ).strip()
    else:
        project_name = selected

    if not project_name:
        st.info("请选择或输入项目名称后再编辑规则。")
        return

    safe_name = _safe_project_filename(project_name)
    if safe_name != project_name:
        st.warning(f"⚠️ 项目名包含特殊字符，文件/术语表会使用安全文件名 `{safe_name}`（规则配置 key 仍为 `{project_name}`）。")

    project_file = _find_project_rule_file(project_name) if safe_name == project_name else None
    if project_file:
        try:
            raw_cfg = _read_rule_file(project_file)
        except Exception as e:
            st.error(f"❌ 读取项目规则文件失败: {e}")
            return
        target_desc = f"独立规则文件 {project_file}"
    else:
        raw_cfg = projects_map.get(project_name) if isinstance(projects_map.get(project_name), dict) else {}
        target_desc = f"全局配置 {PROJECT_RULES_FILE} → projects.{project_name}"

    try:
        effective = load_project_rules(project_name)
    except Exception as e:
        effective = None
        st.warning(f"⚠️ 加载项目「{project_name}」当前规则失败: {e}")

    with st.expander(f"当前生效规则（{project_name}）", expanded=bool(effective and not effective.is_empty)):
        if effective is None or effective.is_empty:
            st.caption("该项目暂无生效的术语 / 中文合规 / 附加提示规则。")
        else:
            st.caption(
                f"状态: {'启用' if effective.enabled and not effective.is_empty else '未启用'} | "
                f"术语规则 {len(effective.terms)} 条 | "
                f"中文合规 {'开启' if effective.has_chinese_compliance else '关闭'} | "
                f"来源: {'、'.join(os.path.basename(s) for s in effective.sources) or '—'}"
            )
            if effective.terms:
                term_rows = [
                    {
                        "正确叫法": r.correct_display,
                        "错误 / 旧叫法": r.wrong_display or "—",
                        "含义 / 备注": r.meaning or "—",
                        "来源": r.source or "—",
                    }
                    for r in effective.terms
                ]
                st.dataframe(pd.DataFrame(term_rows), use_container_width=True, hide_index=True, height=260)

    st.caption(f"保存目标：{target_desc}（保存前自动备份为 .backup）")

    def _ui_bool(value, default=True):
        if value is None:
            return default
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return bool(value)
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on", "enabled", "enable")
        return default

    def _canonical_checks(raw_val):
        if isinstance(raw_val, str):
            raw_items = [x.strip() for x in raw_val.replace(",", " ").split() if x.strip()]
        elif isinstance(raw_val, (list, tuple, set)):
            raw_items = [str(x).strip() for x in raw_val if str(x).strip()]
        elif raw_val is None:
            raw_items = []
        else:
            raw_items = [str(raw_val)]
        selected = []
        for item in raw_items:
            for key, label in COMPLIANCE_CHECK_OPTIONS:
                if item in (key, label, label.split("（")[0]) and key not in selected:
                    selected.append(key)
                    break
        return selected

    cc_check_keys = [c[0] for c in COMPLIANCE_CHECK_OPTIONS]
    compliance_cfg = raw_cfg.get("chinese_compliance")
    if isinstance(compliance_cfg, dict):
        cc_enabled = _ui_bool(compliance_cfg.get("enabled"), True)
        if "checks" in compliance_cfg:
            raw_checks = compliance_cfg.get("checks")
            cc_checks = (_canonical_checks(raw_checks)
                         if raw_checks is not None else list(cc_check_keys))
        elif effective is not None and effective.has_chinese_compliance:
            cc_checks = [k for k in (effective.chinese_compliance.get("checks") or [])
                         if k in cc_check_keys]
        else:
            cc_checks = list(cc_check_keys)
    elif compliance_cfg is None:
        if effective is not None and effective.has_chinese_compliance:
            cc_enabled = True
            cc_checks = [k for k in (effective.chinese_compliance.get("checks") or [])
                         if k in cc_check_keys]
        else:
            cc_enabled = False
            cc_checks = list(cc_check_keys)
    else:
        cc_enabled = _ui_bool(compliance_cfg, False)
        cc_checks = list(cc_check_keys)

    # 以合并后的生效值初始化：项目未显式配置的字段继承 defaults，保存时不会意外覆盖掉
    enabled_default = (_ui_bool(raw_cfg.get("enabled"), True)
                       if "enabled" in raw_cfg
                       else (bool(effective.enabled) if effective is not None else True))

    col_rule1, col_rule2 = st.columns(2)
    with col_rule1:
        enabled = st.checkbox("启用该项目规则", value=enabled_default,
                              key=f"project_rules_enabled_{project_name}")
        cc_enabled = st.checkbox("启用中文合规检查（错别字 / 繁体字 / 脏字符）", value=cc_enabled,
                                 key=f"project_rules_cc_{project_name}")
    with col_rule2:
        cc_checks = st.multiselect(
            "中文合规检查项",
            [c[0] for c in COMPLIANCE_CHECK_OPTIONS],
            default=cc_checks,
            format_func=lambda k: dict(COMPLIANCE_CHECK_OPTIONS).get(k, k),
            key=f"project_rules_checks_{project_name}",
            disabled=not cc_enabled,
        )

    term_rules_text = st.text_area(
        "概念包装 / 术语用词规则（每行 `错误叫法 => 正确叫法`，支持 /、->、→、=，正确叫法可用 / 分隔多个；`|` 后可写备注）",
        value="\n".join(_format_term_rules_lines(raw_cfg.get("term_rules"))),
        height=180,
        key=f"project_rules_terms_{project_name}",
        placeholder="计策点 => 文化值\n文明树/文明特征 => 文明天赋 | 旧称",
    )
    ignore_raw = raw_cfg.get("ignore_wrong_names",
                             raw_cfg.get("term_ignore", raw_cfg.get("ignore_terms")))
    if isinstance(ignore_raw, str):
        ignore_names = [x.strip() for x in ignore_raw.replace(",", "\n").splitlines() if x.strip()]
    elif isinstance(ignore_raw, (list, tuple, set)):
        ignore_names = [str(x).strip() for x in ignore_raw if str(x).strip()]
    elif effective is not None:
        ignore_names = list(effective.ignore_wrong_names)
    else:
        ignore_names = []
    ignore_text = st.text_area(
        "自动扫描忽略的错误叫法（可选，每行一个：如「单位」「贸易」这类容易误报的常用词；"
        "忽略后自动扫描与 AI 提示词都不再要求纠正这些词）",
        value="\n".join(ignore_names),
        height=90,
        key=f"project_rules_ignore_{project_name}",
    )
    extra_prompt_value = (str(raw_cfg.get("extra_prompt", "") or "")
                          if "extra_prompt" in raw_cfg
                          else (effective.extra_prompt if effective is not None else ""))
    extra_prompt = st.text_area(
        "附加审查提示（可选，拼进 system prompt）",
        value=extra_prompt_value,
        height=100,
        key=f"project_rules_extra_{project_name}",
    )

    if st.button("💾 保存项目规则", type="primary", key="project_rules_save_btn"):
        if not safe_name:
            st.error("❌ 项目名称无效，无法保存")
        else:
            term_lines = [line.strip() for line in (term_rules_text or "").splitlines()
                          if line.strip() and not line.strip().startswith("#")]
            new_cfg = dict(raw_cfg or {})
            new_cfg["enabled"] = bool(enabled)
            new_cfg["chinese_compliance"] = {
                "enabled": bool(cc_enabled),
                "checks": list(cc_checks),
            }
            if term_lines:
                new_cfg["term_rules"] = term_lines
            elif "term_rules" in raw_cfg:
                new_cfg["term_rules"] = []
            else:
                new_cfg.pop("term_rules", None)
            ignore_lines = [line.strip() for line in (ignore_text or "").splitlines() if line.strip()]
            new_cfg["ignore_wrong_names"] = ignore_lines
            new_cfg.pop("term_ignore", None)
            new_cfg.pop("ignore_terms", None)
            new_cfg["extra_prompt"] = (extra_prompt or "").strip()
            try:
                if project_file:
                    _write_rule_file(project_file, new_cfg)
                    saved_path = project_file
                else:
                    latest_config = _load_project_rules_config()
                    latest_projects = latest_config.get("projects")
                    if not isinstance(latest_projects, dict):
                        latest_projects = {}
                    latest_projects[project_name] = new_cfg
                    latest_config["projects"] = latest_projects
                    _save_project_rules_config(latest_config)
                    saved_path = PROJECT_RULES_FILE
                st.success(f"✅ 已保存项目「{project_name}」规则到 {saved_path}")
            except Exception as e:
                st.error(f"❌ 保存项目规则失败: {e}")

    st.markdown("---")
    st.markdown("**📚 术语表上传（Excel / CSV）**")
    st.caption("Excel：A 列为正确概念（可用 / 分隔多个正确叫法），B 列为含义/备注，备注中的「旧称呼 / 错误称呼 / 已统一为」"
               "等表述会自动识别为错误叫法；CSV：支持单列 `错误叫法 => 正确叫法 | 备注`，或两列 A=错误叫法、B=正确叫法。"
               "上传后保存为 `conf/project_rules/<项目>.xlsx/.csv`，审查时自动加载。")
    uploaded = st.file_uploader(
        "上传术语表文件（.xlsx / .xls / .csv）",
        type=["xlsx", "xls", "csv"],
        key=f"project_rules_glossary_{project_name}",
    )
    if uploaded is not None and st.button("📤 保存术语表", key="project_rules_glossary_save_btn"):
        ext = os.path.splitext(uploaded.name)[1].lower()
        if ext not in (".xlsx", ".xls", ".csv"):
            st.error("❌ 仅支持 .xlsx / .xls / .csv 术语表")
        else:
            try:
                os.makedirs(PROJECT_RULES_DIR, exist_ok=True)
                target_path = os.path.join(PROJECT_RULES_DIR, f"{safe_name}{ext}")
                with open(target_path, "wb") as f:
                    f.write(uploaded.getvalue())
                st.success(f"✅ 已保存术语表到 {target_path}，下次审查自动生效")
            except Exception as e:
                st.error(f"❌ 保存术语表失败: {e}")

    template_files = _list_template_glossary_files()
    if template_files:
        with st.expander("📥 下载示例术语表（A 列概念 / B 列含义备注）", expanded=False):
            for path in template_files:
                try:
                    with open(path, "rb") as f:
                        st.download_button(
                            f"下载 {os.path.basename(path)}",
                            data=f.read(),
                            file_name=os.path.basename(path),
                            key=f"project_rules_tpl_dl_{name_safe_key(os.path.basename(path))}",
                        )
                except Exception as e:
                    st.caption(f"读取示例术语表 {os.path.basename(path)} 失败: {e}")


def name_safe_key(text):
    """把任意名称转为 Streamlit widget key 可用的安全字符串"""
    import re
    return re.sub(r"[^0-9A-Za-z_]+", "_", str(text or ""))


def env_management_page():
    """配置管理页面"""
    import pandas as pd

    st.markdown("""
    <div class="config-card">
        <h2 style="margin: 0; text-align: center;">⚙️ 系统配置管理</h2>
        <p style="margin: 0.5rem 0 0 0; text-align: center; font-size: 1.05rem;">按模块分组管理系统配置，保存后自动重载生效</p>
    </div>
    """, unsafe_allow_html=True)

    try:
        config_manager = ConfigManager()
        env_config = config_manager.get_env_config() or {}
    except Exception as e:
        st.error(f"❌ 初始化配置管理器失败: {e}")
        st.caption("请确认 conf/ 目录存在，且 conf/.env、conf_templates/.env.dist 可读写。")
        return

    _render_config_summary(env_config)
    st.markdown("---")

    tab1, tab2, tab3, tab4 = st.tabs(["🎛️ 系统配置", "📋 配置总览", "🔧 配置模板", "📐 项目规则"])

    with tab1:
        st.caption("配置按模块分组，在下方标签页中填写，完成后点击底部「💾 保存系统配置」统一保存并生效。")

        # 配置编辑表单 - 按模块分组，避免单页长滚动
        # 注意：下方各 with 块的书写顺序与标签展示顺序不一致（Streamlit 按 tab 对象归属渲染，不按代码顺序）
        t_basic, t_review, t_ai, t_repo, t_notify, t_system, t_prompt = st.tabs([
            "🚀 基础", "🎯 审查设置", "🤖 AI模型", "🏛️ 代码平台",
            "🔔 通知推送", "🖥️ 系统运行", "📝 Prompt管理",
        ])
        with st.form("env_config_form"):

            # ------------------------------ 基础 ------------------------------
            with t_basic:
                with st.container(border=True):
                    st.markdown("**🧠 AI 供应商**")
                    col_basic1, col_basic2 = st.columns(2)
                    with col_basic1:
                        current_provider = env_config.get("LLM_PROVIDER", "deepseek")
                        llm_provider = st.selectbox(
                            "使用的AI供应商",
                            LLM_PROVIDERS,
                            index=LLM_PROVIDERS.index(current_provider) if current_provider in LLM_PROVIDERS else 0,
                            help="所选供应商的 API Key / 地址 / 模型在「🤖 AI模型」标签页中填写"
                        )
                    with col_basic2:
                        timezone = st.text_input("时区", value=env_config.get("TZ", "Asia/Shanghai"))

                with st.container(border=True):
                    st.markdown("**🔀 平台开关**")
                    st.caption("关闭的平台不参与代码审查，其数据也不会出现在数据分析页面；详细参数在「🏛️ 代码平台」标签页配置。")
                    col_platform1, col_platform2, col_platform3 = st.columns(3)
                    with col_platform1:
                        svn_enabled = st.checkbox("启用 SVN", value=env_config.get("SVN_CHECK_ENABLED", "0") == "1")
                    with col_platform2:
                        gitlab_enabled = st.checkbox("启用 GitLab", value=env_config.get("GITLAB_ENABLED", "1") == "1")
                    with col_platform3:
                        github_enabled = st.checkbox("启用 GitHub", value=env_config.get("GITHUB_ENABLED", "1") == "1")

                with st.container(border=True):
                    st.markdown("**🌐 服务地址**")
                    col_addr1, col_addr2 = st.columns(2)
                    with col_addr1:
                        api_port = st.text_input("API 端口", value=env_config.get("API_PORT", "5001"),
                                                 help="容器部署时可通过端口映射修改")
                        api_url = st.text_input("API 外部地址", value=env_config.get("API_URL", "http://localhost:5001"),
                                                help="用于内部API调用，如: http://yourserver.com:5001")
                    with col_addr2:
                        ui_port = st.text_input("UI 端口", value=env_config.get("UI_PORT", "5002"),
                                                help="容器部署时可通过端口映射修改")
                        ui_url = st.text_input("UI 外部地址", value=env_config.get("UI_URL", "http://localhost:5002"),
                                               help="用于推送消息中的详情页链接，如: http://yourserver.com:5002")

                with st.container(border=True):
                    st.markdown("**👤 管理员账号**")
                    col_user1, col_user2 = st.columns(2)
                    with col_user1:
                        dashboard_user = st.text_input("Dashboard 用户名", value=env_config.get("DASHBOARD_USER", "admin"))
                    with col_user2:
                        dashboard_password = st.text_input("Dashboard 密码", value=env_config.get("DASHBOARD_PASSWORD", "admin"),
                                                           type="password")

            # ---------------------------- 审查设置 ----------------------------
            with t_review:
                with st.container(border=True):
                    st.markdown("**🎯 审查范围与限制**")
                    col_scope1, col_scope2 = st.columns(2)
                    with col_scope1:
                        supported_extensions = st.text_input(
                            "参与审查的文件扩展名",
                            value=env_config.get("SUPPORTED_EXTENSIONS", ".py,.js,.java,.cpp,.c,.h"),
                            help="逗号分隔，例如：.py,.java,.ts"
                        )
                    with col_scope2:
                        exclude_patterns = st.text_input(
                            "排除的文件路径模式",
                            value=env_config.get("EXCLUDE_PATTERNS", ""),
                            help="逗号分隔，支持通配符 *。例如：*.pb.go,vendor/*,node_modules/*,*.min.js"
                        )

                with st.container(border=True):
                    st.markdown("**🤖 Agentic 审查（工具调用式审查）**")
                    st.caption("开启后AI可在审查过程中主动读取完整文件、检索代码库，补足只看 diff 缺失的上下文。"
                               "openai/deepseek/qwen/zhipuai 走原生 function calling，ollama/jedi 自动降级为文本协议模拟。目前仅 SVN 审查链路接入。")
                    col_agentic1, col_agentic2 = st.columns(2)
                    with col_agentic1:
                        agentic_review_enabled = st.checkbox(
                            "启用 Agentic 审查",
                            value=env_config.get("AGENTIC_REVIEW_ENABLED", "0") == "1"
                        )
                    with col_agentic2:
                        agentic_max_tool_rounds = st.number_input(
                            "最大工具调用轮数",
                            min_value=1, max_value=20,
                            value=_env_int(env_config, "AGENTIC_REVIEW_MAX_TOOL_ROUNDS", 5),
                            help="防止工具调用失控导致费用与耗时飙升，达到上限后强制要求AI直接给出结论"
                        )

                with st.container(border=True):
                    st.markdown("**📊 Excel 配置表审查**")
                    st.caption("策划通过 SVN 上传的 Excel 配置表（.xlsx/.xls/.csv）自动执行：格式合规检查、异常数值检查、"
                               "AI 语义检查（枚举值合法性 / 跨表引用一致性 / 逻辑矛盾）。启用 Agentic 审查时，"
                               "AI 可跨表读取同仓库其他配置表验证引用。")
                    col_excel1, col_excel2 = st.columns(2)
                    with col_excel1:
                        excel_review_enabled = st.checkbox(
                            "启用 Excel 配置表审查",
                            value=env_config.get("EXCEL_REVIEW_ENABLED", "1") == "1"
                        )
                        excel_supported_extensions = st.text_input(
                            "Excel 文件扩展名",
                            value=env_config.get("EXCEL_SUPPORTED_EXTENSIONS", ".xlsx,.xls,.csv"),
                            help="逗号分隔，例如：.xlsx,.xls,.csv"
                        )
                    with col_excel2:
                        excel_review_max_files = st.number_input(
                            "单次提交最多审查文件数",
                            min_value=0, max_value=50,
                            value=_env_int(env_config, "EXCEL_REVIEW_MAX_FILES", 5),
                            help="0 表示不限制"
                        )
                        excel_review_max_rows = st.number_input(
                            "单文件最多展示数据行数",
                            min_value=1, max_value=10000, step=100,
                            value=_env_int(env_config, "EXCEL_REVIEW_MAX_ROWS", 500),
                            help="超出的行截断，避免超出模型上下文"
                        )
                        excel_review_max_sheets = st.number_input(
                            "单文件最多展示 Sheet 数",
                            min_value=1, max_value=100,
                            value=_env_int(env_config, "EXCEL_REVIEW_MAX_SHEETS", 20)
                        )

                with st.container(border=True):
                    st.markdown("**♻️ 结果复用与版本追踪**")
                    col_version1, col_version2, col_version3 = st.columns(3)
                    with col_version1:
                        version_tracking_enabled = st.checkbox(
                            "启用版本追踪",
                            value=env_config.get("VERSION_TRACKING_ENABLED", "1") == "1"
                        )
                    with col_version2:
                        reuse_previous_review = st.checkbox(
                            "复用历史审查结果",
                            value=env_config.get("REUSE_PREVIOUS_REVIEW_RESULT", "1") == "1",
                            help="内容未变化时直接复用上次审查结果，避免重复调用AI"
                        )
                    with col_version3:
                        retention_days = st.number_input(
                            "版本记录保留天数",
                            min_value=1, max_value=365,
                            value=_env_int(env_config, "VERSION_TRACKING_RETENTION_DAYS", 30)
                        )

            # ----------------------------- AI模型 -----------------------------
            with t_ai:
                st.caption(f"各供应商的配置互相独立且都会保留，切换供应商无需重填。当前生效：**{env_config.get('LLM_PROVIDER', '未配置')}**")

                col_ai1, col_ai2, col_ai3 = st.columns(3)

                with col_ai1:
                    with st.container(border=True):
                        st.markdown("**DeepSeek**")
                        deepseek_key = st.text_input("DeepSeek API Key", value=env_config.get("DEEPSEEK_API_KEY", ""), type="password")
                        deepseek_base = st.text_input("DeepSeek API Base", value=env_config.get("DEEPSEEK_API_BASE_URL", "https://api.deepseek.com"))
                        deepseek_model = st.text_input("DeepSeek 模型", value=env_config.get("DEEPSEEK_API_MODEL", "deepseek-v4-pro"))
                        deepseek_thinking, deepseek_context = _render_thinking_controls(
                            env_config, "deepseek", DEFAULT_CONTEXT_WINDOWS["deepseek"])

                with col_ai2:
                    with st.container(border=True):
                        st.markdown("**OpenAI（兼容网关 OAI）**")
                        st.caption("通用 OpenAI 兼容接口：官方 OpenAI，或走 new-api/one-api 等转换型中转站接入的"
                                   "DeepSeek/Qwen/Kimi 等模型均在此配置；reasoning_effort 由中转站翻译为下游原生思考参数")
                        openai_key = st.text_input("OpenAI API Key", value=env_config.get("OPENAI_API_KEY", ""), type="password")
                        openai_base = st.text_input("OpenAI API Base", value=env_config.get("OPENAI_API_BASE_URL", "https://api.openai.com/v1"))
                        openai_model = st.text_input("OpenAI 模型", value=env_config.get("OPENAI_API_MODEL", "gpt-5.6"))
                        openai_thinking, openai_context = _render_thinking_controls(
                            env_config, "openai", DEFAULT_CONTEXT_WINDOWS["openai"])

                with col_ai3:
                    with st.container(border=True):
                        st.markdown("**智谱AI**")
                        zhipuai_key = st.text_input("智谱AI API Key", value=env_config.get("ZHIPUAI_API_KEY", ""), type="password")
                        st.caption("使用官方默认地址，无需配置 API Base")
                        zhipuai_model = st.text_input("智谱AI 模型", value=env_config.get("ZHIPUAI_API_MODEL", "GLM-5.2"))
                        zhipuai_thinking, zhipuai_context = _render_thinking_controls(
                            env_config, "zhipuai", DEFAULT_CONTEXT_WINDOWS["zhipuai"])

                col_ai4, col_ai5, col_ai6 = st.columns(3)

                with col_ai4:
                    with st.container(border=True):
                        st.markdown("**通义千问 Qwen**")
                        qwen_key = st.text_input("Qwen API Key", value=env_config.get("QWEN_API_KEY", ""), type="password")
                        qwen_base = st.text_input("Qwen API Base", value=env_config.get("QWEN_API_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"))
                        qwen_model = st.text_input("Qwen 模型", value=env_config.get("QWEN_API_MODEL", "qwen3.7-plus"))
                        qwen_thinking, qwen_context = _render_thinking_controls(
                            env_config, "qwen", DEFAULT_CONTEXT_WINDOWS["qwen"])

                with col_ai5:
                    with st.container(border=True):
                        st.markdown("**Jedi**")
                        jedi_key = st.text_input("Jedi API Key", value=env_config.get("JEDI_API_KEY", ""), type="password")
                        jedi_base = st.text_input("Jedi API Base", value=env_config.get("JEDI_API_BASE_URL", "https://jedi-jp-prd-ai-tools.bekko.com:30001/chat_completion_api"))
                        jedi_model = st.text_input("Jedi 模型", value=env_config.get("JEDI_API_MODEL", "official-deepseek-r1"))
                        jedi_thinking, jedi_context = _render_thinking_controls(
                            env_config, "jedi", DEFAULT_CONTEXT_WINDOWS["jedi"])

                with col_ai6:
                    with st.container(border=True):
                        st.markdown("**Ollama（本地）**")
                        st.caption("本地部署，无需 API Key")
                        ollama_base = st.text_input("Ollama API Base", value=env_config.get("OLLAMA_API_BASE_URL", "http://host.docker.internal:11434"))
                        ollama_model = st.text_input("Ollama 模型", value=env_config.get("OLLAMA_API_MODEL", "deepseek-r1:latest"))
                        ollama_thinking, ollama_context = _render_thinking_controls(
                            env_config, "ollama", DEFAULT_CONTEXT_WINDOWS["ollama"])
            
            # ---------------------------- 系统运行 ----------------------------
            with t_system:
                with st.container(border=True):
                    st.markdown("**📜 日志**")
                    col_log1, col_log2 = st.columns(2)
                    with col_log1:
                        log_levels = ["DEBUG", "INFO", "WARNING", "ERROR"]
                        current_log_level = env_config.get("LOG_LEVEL", "DEBUG")
                        log_level = st.selectbox(
                            "日志级别", log_levels,
                            index=log_levels.index(current_log_level) if current_log_level in log_levels else 0
                        )
                        log_file = st.text_input("日志文件路径", value=env_config.get("LOG_FILE", "log/app.log"))
                    with col_log2:
                        log_max_bytes = st.number_input(
                            "单个日志文件最大字节数",
                            min_value=1024, max_value=104857600,
                            value=_env_int(env_config, "LOG_MAX_BYTES", 10485760)
                        )
                        log_backup_count = st.number_input(
                            "日志备份文件数量",
                            min_value=1, max_value=10,
                            value=_env_int(env_config, "LOG_BACKUP_COUNT", 3)
                        )

                with st.container(border=True):
                    st.markdown("**🧵 队列与 Redis**")
                    st.caption("Redis 仅在队列驱动为 rq 时使用；async / memory 模式下无需 Redis 服务。")
                    col_queue1, col_queue2, col_queue3 = st.columns(3)
                    with col_queue1:
                        queue_options = ["async", "memory", "rq"]
                        current_queue = env_config.get("QUEUE_DRIVER", "async")
                        queue_driver = st.selectbox(
                            "队列驱动", queue_options,
                            index=queue_options.index(current_queue) if current_queue in queue_options else 0
                        )
                    with col_queue2:
                        redis_host = st.text_input("Redis 主机", value=env_config.get("REDIS_HOST", "127.0.0.1"))
                    with col_queue3:
                        redis_port = st.number_input(
                            "Redis 端口",
                            min_value=1, max_value=65535,
                            value=_env_int(env_config, "REDIS_PORT", 6379)
                        )

                with st.container(border=True):
                    st.markdown("**⏰ 定时任务**")
                    report_cron = st.text_input(
                        "工作日报发送时间 (Cron)",
                        value=env_config.get("REPORT_CRONTAB_EXPRESSION", "0 18 * * 1-5"),
                        help="标准 5 段 cron 表达式，例如 0 18 * * 1-5 表示工作日 18:00 发送"
                    )
            
            # ---------------------------- 通知推送 ----------------------------
            with t_notify:
                with st.container(border=True):
                    st.markdown("**📮 推送模式**")
                    col_mode1, col_mode2 = st.columns([1, 2])
                    with col_mode1:
                        notification_modes = ["detailed", "simplified"]
                        current_mode = env_config.get("NOTIFICATION_MODE", "detailed")
                        notification_mode = st.selectbox(
                            "消息推送模式",
                            options=notification_modes,
                            index=notification_modes.index(current_mode) if current_mode in notification_modes else 0
                        )
                    with col_mode2:
                        st.caption("📄 **detailed 详细模式**：包含完整的AI审查结果、提交列表等详细信息")
                        st.caption("📋 **simplified 简化模式**：仅显示关键信息和简要评论，消息更简洁")

                st.markdown("**📢 通知渠道**")
                col9, col10, col11 = st.columns(3)

                with col9:
                    with st.container(border=True):
                        st.markdown("**钉钉**")
                        dingtalk_enabled = st.checkbox("启用钉钉通知", value=env_config.get("DINGTALK_ENABLED", "0") == "1")
                        dingtalk_webhook = st.text_input("钉钉 Webhook URL", value=env_config.get("DINGTALK_WEBHOOK_URL", ""), type="password")

                with col10:
                    with st.container(border=True):
                        st.markdown("**企业微信**")
                        wecom_enabled = st.checkbox("启用企业微信通知", value=env_config.get("WECOM_ENABLED", "0") == "1")
                        wecom_webhook = st.text_input("企业微信 Webhook URL", value=env_config.get("WECOM_WEBHOOK_URL", ""), type="password")

                with col11:
                    with st.container(border=True):
                        st.markdown("**飞书**")
                        feishu_enabled = st.checkbox("启用飞书通知", value=env_config.get("FEISHU_ENABLED", "0") == "1")
                        feishu_webhook = st.text_input("飞书 Webhook URL", value=env_config.get("FEISHU_WEBHOOK_URL", ""), type="password")

                with st.container(border=True):
                    st.markdown("**🪝 自定义 Webhook**")
                    st.caption("审查完成后额外向该地址推送一份结果，便于对接自建系统。")
                    col_webhook1, col_webhook2 = st.columns([1, 2])
                    with col_webhook1:
                        extra_webhook_enabled = st.checkbox("启用自定义 Webhook", value=env_config.get("EXTRA_WEBHOOK_ENABLED", "0") == "1")
                    with col_webhook2:
                        extra_webhook_url = st.text_input("自定义 Webhook URL", value=env_config.get("EXTRA_WEBHOOK_URL", ""), type="password")

                # 按项目 / SVN 线定制推送地址（补充默认地址，每行 KEY=VALUE）
                with st.container(border=True):
                    st.markdown("**🔀 按项目 / SVN 线定制推送地址**")
                    st.caption("为不同 SVN 线或项目配置独立推送地址，每行一个 `KEY=VALUE`（`#` 开头为注释），保存时随配置一并写入。")
                    st.caption("SVN 线示例：`DINGTALK_WEBHOOK_URL_TRUNK=...`、`DINGTALK_WEBHOOK_URL_BRANCHES_DEV=...`、`DINGTALK_WEBHOOK_URL_TAGS_V1_0=...`；"
                               "企微/飞书把前缀换成 `WECOM_`/`FEISHU_` 即可；按项目定制（GitLab/GitHub）：`DINGTALK_WEBHOOK_URL_<项目名大写>`。"
                               "匹配优先级：项目名 > SVN线 > 默认地址。")
                    extra_webhook_text = st.text_area(
                        "定制推送地址 (KEY=VALUE，每行一个)",
                        value=_format_extra_webhook_config(env_config),
                        height=130,
                        help="格式：KEY=VALUE，每行一个；删除某行并保存即移除该定制地址（回退到默认地址）。"
                             "SVN 线命名规则：在提交路径中定位 trunk / branches_分支名 / tags_标签名（可在任意深度），非字母数字字符替换为下划线。"
                    )

                    # 编辑框为空但 .env 已有定制键时，展示确认框：勾选 = 真正删除全部；不勾选 = 视为未编辑（防 Streamlit 未激活标签页取不到值导致误删）
                    existing_extra_keys_for_confirm = [
                        key for key in env_config if _is_extra_webhook_key(key)
                    ]
                    confirm_clear_extra_webhook = False
                    if existing_extra_keys_for_confirm and not (extra_webhook_text or "").strip():
                        confirm_clear_extra_webhook = st.checkbox(
                            "✅ 我已确认：清空上方编辑框 = 删除全部定制推送地址",
                            key="confirm_clear_extra_webhook",
                        )
            
            submitted = st.form_submit_button("💾 保存系统配置", use_container_width=True, type="primary")

        # --------------------------- 代码平台（GitLab / GitHub / SVN 参数 + SVN 仓库管理，独立于 env form 便于仓库列表即时交互） ---------------------------
        with t_repo:
            st.caption("平台的启用/停用开关在「🚀 基础」标签页设置，这里配置各平台的访问凭证与审查参数。")

            col_repo1, col_repo2 = st.columns(2)
            with col_repo1:
                with st.container(border=True):
                    st.markdown("**🔗 GitLab**")
                    gitlab_url = st.text_input("GitLab URL", value=env_config.get("GITLAB_URL", ""), placeholder="https://gitlab.example.com")
                    gitlab_token = st.text_input("GitLab Access Token", value=env_config.get("GITLAB_ACCESS_TOKEN", ""), type="password", placeholder="glpat-xxxxxxxxxxxxxxxxxxxx")
                    push_review_enabled = st.checkbox("启用 Push 审查", value=env_config.get("PUSH_REVIEW_ENABLED", "1") == "1")
                    merge_protected_only = st.checkbox("仅审查受保护分支的 MR", value=env_config.get("MERGE_REVIEW_ONLY_PROTECTED_BRANCHES_ENABLED", "1") == "1")

            with col_repo2:
                with st.container(border=True):
                    st.markdown("**🐙 GitHub**")
                    github_url = st.text_input("GitHub URL", value=env_config.get("GITHUB_URL", "https://github.com"),
                                               help="GitHub Enterprise 用户请填写自建地址")
                    github_token = st.text_input("GitHub Access Token", value=env_config.get("GITHUB_ACCESS_TOKEN", ""), type="password", placeholder="ghp_xxxxxxxxxxxxxxxxxxxx")

            with st.container(border=True):
                st.markdown("**📂 SVN**")
                col_svn1, col_svn2, col_svn3 = st.columns(3)
                with col_svn1:
                    svn_review_enabled = st.checkbox(
                        "启用 SVN 代码审查",
                        value=env_config.get("SVN_REVIEW_ENABLED", "1") == "1",
                        help="关闭后仅记录提交信息，不调用AI审查"
                    )
                with col_svn2:
                    svn_check_crontab = st.text_input(
                        "默认检查周期 (Cron)",
                        value=env_config.get("SVN_CHECK_CRONTAB", "*/30 * * * *"),
                        help="仓库未单独配置 check_crontab 时使用该默认值"
                    )
                with col_svn3:
                    svn_check_limit = st.number_input(
                        "单次检查最大提交数",
                        min_value=1, max_value=1000,
                        value=_env_int(env_config, "SVN_CHECK_LIMIT", 100)
                    )

                # SVN diff 上下文行数（SVN 相关，随代码平台配置一起管理）
                svn_diff_context_lines = st.number_input(
                    "SVN diff 上下文行数",
                    min_value=0, max_value=100,
                    value=_env_int(env_config, "SVN_DIFF_CONTEXT_LINES", 10),
                    help="对应 svn diff -U 参数，调大可让AI看到更完整的函数体"
                )

                st.markdown("**🔍 Merge 检测**")
                merge_threshold = st.slider(
                    "检测置信度阈值",
                    min_value=0.1, max_value=1.0,
                    value=_env_float(env_config, "MERGE_DETECTION_THRESHOLD", 0.45),
                    step=0.05,
                    help="≤0.4 宽松 / 0.4~0.6 平衡 / >0.6 严格，推荐 0.4~0.5。"
                         "检测仅在仓库「审查 Merge 提交」关闭时执行"
                         "（默认所有 merge 都审查，无需检测）"
                )

                # 解析已保存的SVN仓库配置（供下方「SVN 仓库管理」区块初始化使用）
                current_svn_config = env_config.get("SVN_REPOSITORIES", "[]")
                try:
                    parsed_repos = json.loads(current_svn_config) if current_svn_config and current_svn_config.strip() else []
                    svn_repos = [repo for repo in parsed_repos if isinstance(repo, dict)] if isinstance(parsed_repos, list) else []
                except json.JSONDecodeError:
                    svn_repos = []

                st.markdown("---")
                st.caption("📋 **仓库列表**支持逐条添加/编辑/删除（密码脱敏），也支持 JSON 高级模式批量导入，随「💾 保存系统配置」一并保存。")

            # --------------------------- SVN 仓库管理（位于「🏛️ 代码平台」标签页，独立于 env form，通过 session_state 与保存逻辑联动） ---------------------------
            with st.container(border=True):
                st.markdown("**📂 SVN 仓库管理**")
                st.caption("仓库列表独立管理，点击「💾 保存系统配置」时一并保存；密码脱敏显示，编辑时留空保持不变。")

                # 首次进入页面时，从已保存配置初始化仓库列表
                if "svn_repos" not in st.session_state:
                    st.session_state["svn_repos"] = svn_repos

                # 表单/导入校验错误提示（popover 关闭后仍可见）
                if st.session_state.get("svn_form_error"):
                    st.error("❌ " + st.session_state["svn_form_error"])
                    if st.button("清除错误提示", key="svn_clear_err"):
                        st.session_state.pop("svn_form_error", None)
                        st.rerun()

                repos = st.session_state["svn_repos"]
                # 删除确认状态越界时清理
                if st.session_state.get("svn_confirm_del") is not None and st.session_state["svn_confirm_del"] >= len(repos):
                    st.session_state.pop("svn_confirm_del", None)

                # 统计信息
                col_sstat1, col_sstat2, col_sstat3 = st.columns(3)
                with col_sstat1:
                    st.metric("已配置仓库", len(repos))
                with col_sstat2:
                    enabled_cnt = sum(1 for r in repos if r.get('enable_merge_review', True))
                    st.metric("启用Merge审查", f"{enabled_cnt}/{len(repos)}")
                with col_sstat3:
                    if repos:
                        avg_hours = sum(_env_int(r, "check_hours", 24) for r in repos) / len(repos)
                        st.metric("平均检查间隔", f"{avg_hours:.1f}h")
                    else:
                        st.metric("平均检查间隔", "N/A")

                # 仓库卡片列表
                if repos:
                    for idx, repo in enumerate(repos):
                        with st.container(border=True):
                            col_head1, col_head2 = st.columns([4, 2])
                            with col_head1:
                                st.markdown(f"**{repo.get('name', '未命名')}**")
                                st.caption(f"🔗 {repo.get('remote_url', '-')}")
                                st.caption(f"📁 {repo.get('local_path', '-')}")
                                info_parts = [f"⏱ 检查范围 {_env_int(repo, 'check_hours', 24)}h",
                                              f"📦 上限 {_env_int(repo, 'check_limit', 100)}"]
                                if repo.get('check_crontab'):
                                    info_parts.append(f"🕐 {repo['check_crontab']}")
                                st.caption(" | ".join(info_parts))
                            with col_head2:
                                merge_ok = repo.get('enable_merge_review', True)
                                if isinstance(merge_ok, str):
                                    merge_ok = merge_ok.lower() in ("1", "true", "yes")
                                st.caption(f"Merge审查: {'✅' if merge_ok else '⏸️ 停用'}")
                                st.caption(f"👤 {repo.get('username', '密码已设置' if repo.get('password') else '匿名')}")
                                col_act1, col_act2 = st.columns(2)
                                with col_act1:
                                    with st.popover("✏️ 编辑", use_container_width=True):
                                        _render_svn_repo_form(idx, repo, is_new=False)
                                with col_act2:
                                    is_confirm = st.session_state.get("svn_confirm_del") == idx
                                    if st.button("⚠️ 确认删除" if is_confirm else "🗑️ 删除",
                                                 key=f"svn_del_{idx}", use_container_width=True):
                                        if is_confirm:
                                            del st.session_state["svn_repos"][idx]
                                            st.session_state.pop("svn_confirm_del", None)
                                            st.session_state.pop("svn_form_error", None)
                                            st.rerun()
                                        else:
                                            st.session_state["svn_confirm_del"] = idx
                                            st.rerun()
                else:
                    st.info("暂未配置任何 SVN 仓库。点击下方「➕ 添加仓库」逐条配置，或展开「🛠 JSON 高级模式」导入已有配置。")

                # 添加仓库 + JSON 高级模式
                col_add1, col_add2 = st.columns([1, 1])
                with col_add1:
                    with st.popover("➕ 添加仓库", use_container_width=True):
                        _render_svn_repo_form("new", {}, is_new=True)
                with col_add2:
                    with st.expander("🛠 JSON 高级模式", expanded=False):
                        st.caption("适合批量配置。导入会覆盖上方列表并做必填/唯一性校验；生成可复制当前列表为 JSON。")
                        default_json = json.dumps(repos, ensure_ascii=False, indent=2)
                        # 首次渲染时初始化；「从列表生成」通过 svn_json_pending 在控件实例化前更新
                        if "svn_json_editor" not in st.session_state:
                            st.session_state["svn_json_editor"] = default_json
                        if st.session_state.get("svn_json_pending"):
                            st.session_state["svn_json_editor"] = json.dumps(st.session_state["svn_repos"],
                                                                             ensure_ascii=False, indent=2)
                            st.session_state.pop("svn_json_pending", None)
                        json_text = st.text_area(
                            "SVN_REPOSITORIES (JSON 数组)",
                            key="svn_json_editor",
                            height=220,
                            help="每个元素支持 name / remote_url / local_path / username / password / check_hours / check_limit / check_crontab / enable_merge_review"
                        )
                        col_jb1, col_jb2 = st.columns(2)
                        with col_jb1:
                            if st.button("⬇️ 导入 JSON 到列表", key="svn_json_import", use_container_width=True):
                                try:
                                    parsed_json = json.loads(json_text)
                                    if not isinstance(parsed_json, list):
                                        raise ValueError("内容必须是 JSON 数组")
                                    cleaned = [r for r in parsed_json if isinstance(r, dict)]
                                    if len(cleaned) != len(parsed_json):
                                        raise ValueError("数组中存在非对象元素")
                                    import_errors = []
                                    for r in cleaned:
                                        import_errors.extend(_validate_svn_repo(r, cleaned))
                                    if import_errors:
                                        st.session_state["svn_form_error"] = "JSON 导入校验失败：" + "；".join(dict.fromkeys(import_errors))
                                    else:
                                        st.session_state["svn_repos"] = cleaned
                                        st.session_state.pop("svn_form_error", None)
                                except (json.JSONDecodeError, ValueError) as e:
                                    st.session_state["svn_form_error"] = f"JSON 导入失败: {e}"
                                st.rerun()
                        with col_jb2:
                            if st.button("⬆️ 从列表生成 JSON", key="svn_json_export", use_container_width=True):
                                st.session_state["svn_json_pending"] = True
                                st.rerun()

        # 保存系统配置（form 提交后统一保存；代码平台相关变量已在上方定义）
        if submitted:
            # 处理SVN仓库配置（来自「🏛️ 代码平台」标签页的「SVN 仓库管理」区块，存于 session_state）
            repos_to_save = st.session_state.get("svn_repos")
            if repos_to_save is None:
                # 首次进入直接保存时，回退到 env 中已解析的仓库列表
                repos_to_save = svn_repos
            # 校验：必填字段 + name 唯一性（svn_worker 中重名会中断全部仓库检查）
            svn_errors = []
            seen_names = set()
            for repo_item in repos_to_save:
                rname = str(repo_item.get("name", "")).strip()
                if not rname:
                    svn_errors.append("存在未填写名称 (name) 的仓库")
                elif rname in seen_names:
                    svn_errors.append(f"仓库名称 '{rname}' 重复，请确保唯一")
                seen_names.add(rname)
                if not str(repo_item.get("remote_url", "")).strip():
                    svn_errors.append(f"仓库 {rname or '?'} 缺少 remote_url")
                if not str(repo_item.get("local_path", "")).strip():
                    svn_errors.append(f"仓库 {rname or '?'} 缺少 local_path")
            if svn_errors:
                st.error("❌ SVN 仓库配置校验失败：" + "；".join(dict.fromkeys(svn_errors)))
                st.stop()
            # 压缩为单行格式，避免换行导致的 .env 文件解析问题
            svn_config_final = json.dumps(repos_to_save, ensure_ascii=False, separators=(',', ':'))

            new_config = {
                # AI模型
                "LLM_PROVIDER": llm_provider,
                "DEEPSEEK_API_KEY": deepseek_key,
                "DEEPSEEK_API_BASE_URL": deepseek_base,
                "DEEPSEEK_API_MODEL": deepseek_model,
                "DEEPSEEK_THINKING_LEVEL": deepseek_thinking,
                "DEEPSEEK_CONTEXT_WINDOW": str(deepseek_context),
                "OPENAI_API_KEY": openai_key,
                "OPENAI_API_BASE_URL": openai_base,
                "OPENAI_API_MODEL": openai_model,
                "OPENAI_THINKING_LEVEL": openai_thinking,
                "OPENAI_CONTEXT_WINDOW": str(openai_context),
                "ZHIPUAI_API_KEY": zhipuai_key,
                "ZHIPUAI_API_MODEL": zhipuai_model,
                "ZHIPUAI_THINKING_LEVEL": zhipuai_thinking,
                "ZHIPUAI_CONTEXT_WINDOW": str(zhipuai_context),
                "QWEN_API_KEY": qwen_key,
                "QWEN_API_BASE_URL": qwen_base,
                "QWEN_API_MODEL": qwen_model,
                "QWEN_THINKING_LEVEL": qwen_thinking,
                "QWEN_CONTEXT_WINDOW": str(qwen_context),
                "JEDI_API_KEY": jedi_key,
                "JEDI_API_BASE_URL": jedi_base,
                "JEDI_API_MODEL": jedi_model,
                "JEDI_THINKING_LEVEL": jedi_thinking,
                "JEDI_CONTEXT_WINDOW": str(jedi_context),
                "OLLAMA_API_BASE_URL": ollama_base,
                "OLLAMA_API_MODEL": ollama_model,
                "OLLAMA_THINKING_LEVEL": ollama_thinking,
                "OLLAMA_CONTEXT_WINDOW": str(ollama_context),

                # 审查设置
                "SUPPORTED_EXTENSIONS": supported_extensions,
                "EXCLUDE_PATTERNS": exclude_patterns,
                "SVN_DIFF_CONTEXT_LINES": str(svn_diff_context_lines),
                "AGENTIC_REVIEW_ENABLED": "1" if agentic_review_enabled else "0",
                "AGENTIC_REVIEW_MAX_TOOL_ROUNDS": str(agentic_max_tool_rounds),
                "EXCEL_REVIEW_ENABLED": "1" if excel_review_enabled else "0",
                "EXCEL_SUPPORTED_EXTENSIONS": excel_supported_extensions,
                "EXCEL_REVIEW_MAX_ROWS": str(excel_review_max_rows),
                "EXCEL_REVIEW_MAX_SHEETS": str(excel_review_max_sheets),
                "EXCEL_REVIEW_MAX_FILES": str(excel_review_max_files),
                "VERSION_TRACKING_ENABLED": "1" if version_tracking_enabled else "0",
                "REUSE_PREVIOUS_REVIEW_RESULT": "1" if reuse_previous_review else "0",
                "VERSION_TRACKING_RETENTION_DAYS": str(retention_days),

                # 平台开关
                "SVN_CHECK_ENABLED": "1" if svn_enabled else "0",
                "GITLAB_ENABLED": "1" if gitlab_enabled else "0",
                "GITHUB_ENABLED": "1" if github_enabled else "0",

                # GitLab
                "GITLAB_URL": gitlab_url,
                "GITLAB_ACCESS_TOKEN": gitlab_token,
                "PUSH_REVIEW_ENABLED": "1" if push_review_enabled else "0",
                "MERGE_REVIEW_ONLY_PROTECTED_BRANCHES_ENABLED": "1" if merge_protected_only else "0",

                # GitHub
                "GITHUB_URL": github_url,
                "GITHUB_ACCESS_TOKEN": github_token,

                # SVN
                "SVN_REVIEW_ENABLED": "1" if svn_review_enabled else "0",
                "SVN_CHECK_CRONTAB": svn_check_crontab,
                "SVN_CHECK_LIMIT": str(svn_check_limit),
                "SVN_REPOSITORIES": svn_config_final,
                "MERGE_DETECTION_THRESHOLD": str(round(merge_threshold, 2)),

                # 通知推送
                "NOTIFICATION_MODE": notification_mode,
                "DINGTALK_ENABLED": "1" if dingtalk_enabled else "0",
                "DINGTALK_WEBHOOK_URL": dingtalk_webhook,
                "WECOM_ENABLED": "1" if wecom_enabled else "0",
                "WECOM_WEBHOOK_URL": wecom_webhook,
                "FEISHU_ENABLED": "1" if feishu_enabled else "0",
                "FEISHU_WEBHOOK_URL": feishu_webhook,
                "EXTRA_WEBHOOK_ENABLED": "1" if extra_webhook_enabled else "0",
                "EXTRA_WEBHOOK_URL": extra_webhook_url,

                # 系统运行
                "API_PORT": api_port,
                "API_URL": api_url,
                "UI_PORT": ui_port,
                "UI_URL": ui_url,
                "TZ": timezone,
                "LOG_LEVEL": log_level,
                "LOG_FILE": log_file,
                "LOG_MAX_BYTES": str(log_max_bytes),
                "LOG_BACKUP_COUNT": str(log_backup_count),
                "QUEUE_DRIVER": queue_driver,
                "REDIS_HOST": redis_host,
                "REDIS_PORT": str(redis_port),
                "REPORT_CRONTAB_EXPRESSION": report_cron,

                # Dashboard
                "DASHBOARD_USER": dashboard_user,
                "DASHBOARD_PASSWORD": dashboard_password,
            }

            # 解析并合并按项目 / SVN 线定制的推送地址；用户删掉的行需从 .env 真正移除
            extra_webhook_updates, extra_webhook_errors = _parse_extra_webhook_config(extra_webhook_text)
            if extra_webhook_errors:
                st.error("❌ 定制推送地址格式错误：" + "；".join(extra_webhook_errors))
                st.stop()
            existing_extra_webhook_keys = [
                key for key in env_config if _is_extra_webhook_key(key)
            ]
            if existing_extra_webhook_keys and not (extra_webhook_text or "").strip():
                if confirm_clear_extra_webhook:
                    # 用户已勾选确认框：清空编辑框 = 删除全部定制地址
                    removed_extra_webhook_keys = list(existing_extra_webhook_keys)
                else:
                    # 保护：.env 中已存在定制推送地址，但编辑框内容为空（未激活标签页等场景下
                    # Streamlit 可能取不到 textarea 值）。此时视为"未编辑"，保留现有定制地址，
                    # 避免误删后推送回退到总通知渠道。
                    st.warning("⚠️ 检测到已配置的定制推送地址，但编辑框内容为空，已保留现有定制地址（如需全部删除，请勾选上方确认框后再次保存）")
                    removed_extra_webhook_keys = []
            else:
                removed_extra_webhook_keys = [
                    key for key in existing_extra_webhook_keys
                    if key not in extra_webhook_updates
                ]
            new_config.update(extra_webhook_updates)

            # 保存环境配置（Prompt 模板在「📝 Prompt管理」标签页独立保存）
            try:
                env_save_success = _save_env_config(config_manager, new_config,
                                                    removed_keys=removed_extra_webhook_keys)
                if env_save_success:
                    st.success("✅ 系统配置已保存")
                    try:
                        if apply_config_changes():
                            st.success("✅ 配置已重载生效")
                        else:
                            st.warning("⚠️ 配置已保存，但重载未完全成功，可点击下方「🔄 立即重载配置」重试")
                    except Exception as e:
                        st.warning(f"⚠️ 配置已保存，但自动重载失败: {e}")
                else:
                    st.error("❌ 环境配置保存失败，请检查 conf/.env 的写入权限")
            except Exception as e:
                st.error(f"❌ 保存配置时出现错误: {str(e)}")

        # --------------------------- Prompt 模板管理（「📝 Prompt管理」标签页，独立于 env form，单独保存） ---------------------------
        with t_prompt:
            st.caption("独立编辑每个 Prompt 模板并单独保存：只更新当前模板，其余模板原样保留。保存前自动备份到 prompt_templates.yml.backup。")

            with st.container(border=True):
                st.markdown("**📝 Prompt 模板管理**")
                st.caption("每个模板独立编辑、独立保存：只更新当前模板，其余模板原样保留。保存前自动备份到 prompt_templates.yml.backup。")

                prompt_config = _load_prompt_templates()
                prompt_keys = _scan_prompt_keys(prompt_config)

                # 状态总览（动态扫描所有 *_prompt key，不硬编码模板数量）
                status_rows = []
                for pkey in prompt_keys:
                    cfg = prompt_config.get(pkey) or {}
                    sys_len = len(cfg.get("system_prompt", "") or "")
                    usr_len = len(cfg.get("user_prompt", "") or "")
                    status, _ = _check_prompt_template(pkey, cfg)
                    status_rows.append({
                        "模板": PROMPT_LABELS.get(pkey, pkey),
                        "Key": pkey,
                        "系统Prompt": f"{sys_len} 字符" if sys_len else "未设置",
                        "用户Prompt": f"{usr_len} 字符" if usr_len else "未设置",
                        "状态": status,
                    })
                st.dataframe(pd.DataFrame(status_rows), use_container_width=True, hide_index=True)

                if not prompt_keys:
                    st.warning("⚠️ 未找到任何 Prompt 模板，请检查 conf/prompt_templates.yml 文件是否存在且格式正确。")
                else:
                    selected_key = st.selectbox(
                        "选择要编辑的模板",
                        prompt_keys,
                        format_func=lambda k: PROMPT_LABELS.get(k, k),
                        key="prompt_editor_select",
                        on_change=_clear_prompt_editor_state,
                        help="切换模板后编辑区自动加载该模板内容（未保存的修改会丢弃）"
                    )
                    cfg = prompt_config.get(selected_key) or {}

                    # 当前模板必填占位符提示
                    required = PROMPT_REQUIRED_PLACEHOLDERS.get(selected_key, ())
                    if required:
                        st.caption(
                            "必填占位符（user_prompt 运行时 str.format() 替换，缺失会导致审查失败）："
                            + "、".join(f"`{{{p}}}`" for p in required)
                        )

                    col_edit1, col_edit2 = st.columns(2)
                    with col_edit1:
                        editor_sys = st.text_area(
                            "系统 Prompt（Jinja2 模板）",
                            value=cfg.get("system_prompt", "") or "",
                            height=320,
                            key=f"prompt_editor_{selected_key}_system",
                            help="支持 Jinja2 变量如 {{ style }}"
                        )
                    with col_edit2:
                        editor_usr = st.text_area(
                            "用户 Prompt（str.format 模板）",
                            value=cfg.get("user_prompt", "") or "",
                            height=320,
                            key=f"prompt_editor_{selected_key}_user",
                            help="运行时用 str.format() 填充占位符：花括号必须配对，且需包含上方列出的必填占位符；"
                                 "不要使用 {{ }} 双花括号（会被 Jinja2 渲染处理，不是 str.format() 占位符）"
                        )

                    col_save1, col_save2, col_save3 = st.columns([2, 2, 3])
                    with col_save1:
                        if st.button("💾 保存当前模板", type="primary", use_container_width=True, key="prompt_editor_save_btn"):
                            # 保存前校验
                            issues = []
                            if not (editor_sys or "").strip():
                                issues.append("system_prompt 不能为空")
                            if not (editor_usr or "").strip():
                                issues.append("user_prompt 不能为空")
                            for ph in required:
                                if "{" + ph + "}" not in (editor_usr or ""):
                                    issues.append(f"user_prompt 缺少占位符 {{{ph}}}")
                            if (editor_usr or "").count("{") != (editor_usr or "").count("}"):
                                issues.append("user_prompt 花括号不配对（str.format() 会解析失败）")
                            if issues:
                                st.error("❌ 校验未通过：\n- " + "\n- ".join(issues))
                            else:
                                try:
                                    _save_prompt_template(selected_key, editor_sys or "", editor_usr or "")
                                    st.success(f"✅ 已保存模板「{PROMPT_LABELS.get(selected_key, selected_key)}」，旧文件已备份")
                                    _clear_prompt_editor_state()
                                except Exception as e:
                                    st.error(f"❌ 模板保存失败: {e}")
                    with col_save2:
                        if st.button("🔄 恢复默认模板", use_container_width=True, key="prompt_editor_restore_btn",
                                     help="从 conf_templates/prompt_templates.yml 恢复该模板的默认内容"):
                            ok, msg = _restore_prompt_template(selected_key)
                            if ok:
                                st.success(f"✅ 已恢复「{PROMPT_LABELS.get(selected_key, selected_key)}」为默认内容")
                                _clear_prompt_editor_state()
                            else:
                                st.error(f"❌ 恢复失败: {msg}")
                    with col_save3:
                        st.caption("保存只写当前模板，不影响其他模板；恢复默认从 conf_templates/prompt_templates.yml 读取。")

        # 配置操作按钮 - 移出form范围
        st.markdown("---")
        col1, col2, col3 = st.columns(3)
        
        with col1:
            if st.button("🧪 测试当前配置", key="env_mgmt_test_config_btn", help="测试当前配置的有效性"):
                with st.spinner("正在测试配置..."):
                    try:
                        test_results = test_current_configuration()
                        display_test_results(test_results)
                    except Exception as e:
                        st.error(f"配置测试失败: {e}")
        
        with col2:
            if st.button("🔄 立即重载配置", key="env_mgmt_reload_config_btn", help="立即重载当前配置到系统"):
                with st.spinner("正在重载配置..."):
                    try:
                        reload_success = apply_config_changes()
                        if reload_success:
                            st.success("✅ 配置重载成功！")
                        else:
                            st.warning("⚠️ 配置重载部分成功，建议检查服务状态")
                    except Exception as e:
                        st.error(f"配置重载失败: {e}")
        
        with col3:
            if st.button("📊 检查服务状态", key="env_mgmt_check_status_btn", help="检查API和后台服务的运行状态"):
                with st.spinner("正在检查服务状态..."):
                    try:
                        service_status = check_service_status()
                        display_service_status(service_status)
                    except Exception as e:
                        st.error(f"状态检查失败: {e}")
    
    with tab2:
        st.caption("查看所有配置项及其当前状态，敏感信息（密钥 / Token / Webhook）已自动打码。")

        try:
            current_config = config_manager.get_env_config() or {}
        except Exception as e:
            st.error(f"❌ 读取配置失败: {e}")
            current_config = {}

        if not current_config:
            st.warning("⚠️ 无法读取环境变量配置")
        else:
            key_to_category = {
                key: category
                for category, keys in CONFIG_CATEGORIES.items()
                for key in keys
            }

            overview_rows = []
            for key, value in current_config.items():
                raw_value = str(value) if value else ""
                overview_rows.append({
                    "分类": key_to_category.get(key, "🧩 其他"),
                    "配置项": key,
                    "当前值": _mask_value(raw_value) if _is_sensitive_key(key) else (raw_value or "未设置"),
                    "状态": "✅ 已配置" if raw_value.strip() else "⚠️ 未配置",
                })
            overview_df = pd.DataFrame(overview_rows).sort_values(["分类", "配置项"])

            total_items = len(overview_df)
            configured_items = int((overview_df["状态"] == "✅ 已配置").sum())
            col_stat1, col_stat2, col_stat3 = st.columns(3)
            col_stat1.metric("总配置项", total_items)
            col_stat2.metric("已配置项", configured_items)
            col_stat3.metric("配置完成度", f"{(configured_items / total_items * 100) if total_items else 0:.1f}%")

            col_filter1, col_filter2, col_filter3 = st.columns([2, 2, 1])
            with col_filter1:
                category_options = ["全部"] + sorted(overview_df["分类"].unique().tolist())
                selected_category = st.selectbox("按分类筛选", category_options, key="overview_category")
            with col_filter2:
                keyword = st.text_input("搜索配置项", placeholder="输入配置项名称关键字", key="overview_keyword")
            with col_filter3:
                only_unconfigured = st.checkbox("仅看未配置", key="overview_only_unconfigured")

            filtered_df = overview_df
            if selected_category != "全部":
                filtered_df = filtered_df[filtered_df["分类"] == selected_category]
            if keyword.strip():
                filtered_df = filtered_df[filtered_df["配置项"].str.contains(keyword.strip(), case=False, na=False, regex=False)]
            if only_unconfigured:
                filtered_df = filtered_df[filtered_df["状态"] == "⚠️ 未配置"]

            if filtered_df.empty:
                st.info("没有符合筛选条件的配置项")
            else:
                st.dataframe(filtered_df, use_container_width=True, hide_index=True, height=460)

            with st.expander("📝 Prompt 模板文件状态", expanded=False):
                try:
                    prompt_config = _load_prompt_templates()
                    prompt_keys = _scan_prompt_keys(prompt_config)
                    if not prompt_keys:
                        st.warning("⚠️ 未找到任何 Prompt 模板，请检查 conf/prompt_templates.yml 文件是否存在且格式正确。")
                    else:
                        prompt_rows = []
                        for pkey in prompt_keys:
                            cfg = prompt_config.get(pkey) or {}
                            sys_len = len(cfg.get("system_prompt", "") or "")
                            usr_len = len(cfg.get("user_prompt", "") or "")
                            status, issues = _check_prompt_template(pkey, cfg)
                            prompt_rows.append({
                                "模板": PROMPT_LABELS.get(pkey, pkey),
                                "系统Prompt": f"{sys_len} 字符" if sys_len else "未设置",
                                "用户Prompt": f"{usr_len} 字符" if usr_len else "未设置",
                                "状态": status,
                            })
                        st.dataframe(pd.DataFrame(prompt_rows), use_container_width=True, hide_index=True)
                        # 列出问题模板的具体原因
                        for pkey in prompt_keys:
                            status, issues = _check_prompt_template(pkey, prompt_config.get(pkey) or {})
                            if issues:
                                st.warning(f"⚠️ {PROMPT_LABELS.get(pkey, pkey)}: " + "; ".join(issues))
                except Exception as e:
                    st.error(f"❌ 读取Prompt模板失败: {e}")
    
    with tab3:
        st.caption("快速套用常见环境的配置组合，或对当前配置做导出、重置等维护操作。")

        col_template1, col_template2 = st.columns(2)

        with col_template1:
            with st.container(border=True):
                st.markdown("**🔧 环境模板**")
                st.caption("模板只覆盖下表列出的配置项，其余配置保持不变。")

                selected_template = st.selectbox("选择模板", list(ENV_TEMPLATES.keys()), key="env_template_select")
                template_config = ENV_TEMPLATES[selected_template]

                st.dataframe(
                    pd.DataFrame([
                        {"配置项": key, "模板值": value, "当前值": env_config.get(key, "未设置")}
                        for key, value in template_config.items()
                    ]),
                    use_container_width=True, hide_index=True
                )

                if st.button(f"应用「{selected_template}」模板", key="apply_template", use_container_width=True):
                    try:
                        if _save_env_config(config_manager, template_config):
                            st.success(f"✅ 已应用「{selected_template}」模板")
                            if apply_config_changes():
                                st.success("✅ 配置已重载生效")
                            else:
                                st.warning("⚠️ 配置已保存，但重载未完全成功，建议检查服务状态")
                        else:
                            st.error("❌ 应用模板失败")
                    except Exception as e:
                        st.error(f"❌ 应用模板失败: {e}")

        with col_template2:
            with st.container(border=True):
                st.markdown("**📥 导出配置**")
                st.caption("⚠️ 导出内容包含 API Key、Webhook 等明文敏感信息，勾选后才会生成下载数据。")
                export_confirmed = st.checkbox("我确认要导出含明文密钥的配置", key="export_config_confirm")
                if export_confirmed:
                    try:
                        export_lines = ["# AI代码审查系统配置文件",
                                        f"# 导出时间: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", ""]
                        for key, value in (config_manager.get_env_config() or {}).items():
                            export_lines.append(f"{key}={ConfigManager._escape_env_value(value)}")
                        st.download_button(
                            label="下载 .env 配置文件",
                            data="\n".join(export_lines) + "\n",
                            file_name=f"env_config_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.env",
                            mime="text/plain",
                            use_container_width=True,
                            key="export_config"
                        )
                    except Exception as e:
                        st.error(f"❌ 导出配置失败: {e}")

            with st.container(border=True):
                st.markdown("**🔄 重置配置**")
                st.caption("⚠️ 会把 conf/.env 恢复为默认模板，已填写的密钥、仓库配置都将丢失。")
                reset_confirmed = st.checkbox("我确认要重置全部配置", key="reset_config_confirm")
                if st.button("重置为默认配置", key="reset_config",
                             disabled=not reset_confirmed, use_container_width=True):
                    try:
                        if config_manager.reset_env_config():
                            st.success("✅ 配置已重置为默认值，请重启应用使配置完全生效")
                        else:
                            st.error("❌ 重置配置失败")
                    except Exception as e:
                        st.error(f"❌ 重置配置失败: {e}")

    with tab4:
        _render_project_rules_tab()

def check_service_status():
    """检查各个服务的运行状态（单服务架构）"""
    status = {
        "api": {"running": False, "message": ""},
        "ui": {"running": True, "message": "当前UI服务正在运行"},
        "database": {"running": False, "message": ""},
        "config": {"running": False, "message": ""}
    }
    
    try:
        # 检查API服务
        api_port = os.environ.get('API_PORT', '5001')
        try:
            response = requests.get(f"http://localhost:{api_port}/health", timeout=3)
            if response.status_code == 200:
                status["api"] = {"running": True, "message": f"API服务运行正常 (端口{api_port})"}
            else:
                status["api"] = {"running": False, "message": f"API服务响应异常 (状态码: {response.status_code})"}
        except requests.exceptions.ConnectionError:
            status["api"] = {"running": False, "message": f"API服务连接失败 (端口{api_port})"}
        except Exception as e:
            status["api"] = {"running": False, "message": f"API服务检查异常: {str(e)[:50]}"}
        
        # 检查数据库连接
        try:
            from biz.service.review_service import ReviewService
            review_service = ReviewService()
            # 简单的数据库连接测试
            review_service.get_mr_review_logs()
            status["database"] = {"running": True, "message": "数据库连接正常"}
        except Exception as e:
            status["database"] = {"running": False, "message": f"数据库连接失败: {str(e)[:50]}"}
        
        # 检查配置管理
        try:
            from biz.utils.config_manager import ConfigManager
            config_manager = ConfigManager()
            config = config_manager.get_env_config()
            if config:
                status["config"] = {"running": True, "message": f"配置加载正常 ({len(config)}项)"}
            else:
                status["config"] = {"running": False, "message": "配置为空"}
        except Exception as e:
            status["config"] = {"running": False, "message": f"配置检查异常: {str(e)[:50]}"}
    
    except Exception as e:
        # 如果整个检查过程出现异常，记录错误
        for key in status:
            if key != "ui":  # UI肯定是运行的，因为代码在执行
                status[key] = {"running": False, "message": f"检查异常: {str(e)[:30]}"}
    
    return status


def display_service_status(status):
    """显示服务状态"""
    st.markdown("#### 📊 服务运行状态")
    
    for service, info in status.items():
        if service == "error":
            st.error(f"❌ {info['message']}")
            continue
            
        is_running = info["running"]
        message = info["message"]
        
        if is_running:
            st.success(f"🟢 {service.upper()}: {message}")
        else:
            st.error(f"🔴 {service.upper()}: {message}")
    
    # 添加服务管理提示
    st.markdown("---")
    st.markdown("##### 💡 服务管理提示")
    st.info("""
    - **API服务**: 处理webhook请求和代码审查，集成后台任务处理
    - **UI服务**: 当前仪表板界面 (正在运行)
    - **数据库**: SQLite数据库连接状态
    - **配置**: 系统配置文件加载状态
      **单服务架构**: API、UI和后台任务已合并在一个服务中运行
    """)
