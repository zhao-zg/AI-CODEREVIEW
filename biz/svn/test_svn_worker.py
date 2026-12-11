#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
针对 biz/svn/svn_worker.py 中定时增量检查（handle_svn_changes）检查点推进逻辑的单元测试。

覆盖"一次定时检查周期内有多次提交时丢提交"的几个场景：
1. 游标按 revision 推进（查询 游标+1 ~ HEAD），而不是按"检查结束时间"推进
2. 提交数达到 check_limit 被截断时，游标只推进到已取回的最大 revision，剩余提交下次继续
3. svn log / HEAD 查询失败时不推进检查点，不能当成"没有提交"

不依赖真实 SVN 环境：SVNHandler 用 MagicMock 替代，检查点数据库指向临时文件。
"""
import os
import shutil
import tempfile
from unittest import TestCase, main
from unittest.mock import patch, MagicMock

from biz.svn import svn_worker
from biz.utils.svn_checkpoint import SVNCheckpointManager

REPO = 'test-repo'


def _commits(*revisions):
    return [{'revision': str(r), 'author': 'dev', 'date': '', 'message': f'r{r}', 'paths': []} for r in revisions]


class TestScheduledIncrementalCheck(TestCase):
    def setUp(self):
        tmp_dir = tempfile.mkdtemp(prefix='svn_ckpt_test_')
        self.addCleanup(shutil.rmtree, tmp_dir, ignore_errors=True)
        db_patch = patch.object(SVNCheckpointManager, 'DB_FILE', os.path.join(tmp_dir, 'data.db'))
        db_patch.start()
        self.addCleanup(db_patch.stop)
        SVNCheckpointManager.init_db()
        svn_worker._processed_revisions_cache.clear()

        self.handler = MagicMock()
        self.handler.update_working_copy.return_value = True
        handler_patch = patch.object(svn_worker, 'SVNHandler', return_value=self.handler)
        handler_patch.start()
        self.addCleanup(handler_patch.stop)

        process_patch = patch.object(svn_worker, 'process_svn_commit')
        self.process = process_patch.start()
        self.addCleanup(process_patch.stop)

    def _check(self, limit=100):
        svn_worker.handle_svn_changes('svn://host/repo/trunk', 'wc', check_limit=limit,
                                      repo_name=REPO, trigger_type='scheduled')

    def _processed(self):
        return [c.args[1]['revision'] for c in self.process.call_args_list]

    def test_queries_from_cursor_to_head_and_advances_to_head(self):
        SVNCheckpointManager.update_checkpoint(REPO, '100')
        self.handler.get_head_revision.return_value = 105
        self.handler.get_commits_by_range.return_value = _commits(101, 103, 105)

        self._check()

        self.handler.get_commits_by_range.assert_called_once_with('101:105', 100)
        self.assertEqual(self._processed(), ['101', '103', '105'])
        self.assertEqual(SVNCheckpointManager.get_last_revision(REPO), 105)

    def test_no_new_revision_skips_log_query(self):
        SVNCheckpointManager.update_checkpoint(REPO, '100')
        self.handler.get_head_revision.return_value = 100

        self._check()

        self.handler.get_commits_by_range.assert_not_called()
        self.process.assert_not_called()
        self.assertEqual(SVNCheckpointManager.get_last_revision(REPO), 100)

    def test_truncated_by_limit_leaves_rest_for_next_check(self):
        SVNCheckpointManager.update_checkpoint(REPO, '100')
        self.handler.get_head_revision.return_value = 105
        self.handler.get_commits_by_range.side_effect = [_commits(101, 102), _commits(103, 104), _commits(105)]

        self._check(limit=2)
        self.assertEqual(SVNCheckpointManager.get_last_revision(REPO), 102)
        self._check(limit=2)
        self._check(limit=2)

        self.assertEqual([c.args[0] for c in self.handler.get_commits_by_range.call_args_list],
                         ['101:105', '103:105', '105:105'])
        self.assertEqual(self._processed(), ['101', '102', '103', '104', '105'])
        self.assertEqual(SVNCheckpointManager.get_last_revision(REPO), 105)

    def test_query_failure_does_not_advance_checkpoint(self):
        SVNCheckpointManager.update_checkpoint(REPO, '100')

        self.handler.get_head_revision.return_value = 105
        self.handler.get_commits_by_range.return_value = None
        self._check()
        self.assertEqual(SVNCheckpointManager.get_last_revision(REPO), 100)

        self.handler.get_head_revision.return_value = None
        self._check()
        self.assertEqual(SVNCheckpointManager.get_last_revision(REPO), 100)

        self.process.assert_not_called()

    def test_without_revision_cursor_falls_back_to_time_then_uses_cursor(self):
        # 旧版本遗留的检查点：只有检查时间，没有 revision 游标
        SVNCheckpointManager.update_checkpoint(REPO)
        self.handler.get_head_revision.return_value = 50
        self.handler.get_commits_by_range.return_value = _commits(49, 50)

        self._check()

        range_arg = self.handler.get_commits_by_range.call_args.args[0]
        self.assertRegex(range_arg, r'^\{\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z\}:50$')
        self.assertEqual(self._processed(), ['49', '50'])
        self.assertEqual(SVNCheckpointManager.get_last_revision(REPO), 50)

    def test_cursor_beyond_head_is_reset(self):
        # 同名仓库被换成另一个 revision 更小的仓库：旧游标失效，不能永远判定为"没有新提交"
        SVNCheckpointManager.update_checkpoint(REPO, '9000')
        self.handler.get_head_revision.return_value = 20
        self.handler.get_commits_by_range.return_value = _commits(20)

        self._check()

        self.assertEqual(self._processed(), ['20'])
        self.assertEqual(SVNCheckpointManager.get_last_revision(REPO), 20)

    def test_checkpoint_does_not_move_backwards(self):
        # 并发检查任务中先开始、后结束的那个不应把游标写回旧值
        SVNCheckpointManager.update_checkpoint(REPO, '108')
        SVNCheckpointManager.update_checkpoint(REPO, '105')
        self.assertEqual(SVNCheckpointManager.get_last_revision(REPO), 108)


class TestDetectMerge(TestCase):
    """merge 检测：弱信号（文件数/路径/占比）不能单独判定为 merge。

    实际误判：某仓库标准布局是 /d4/trunk/...，此前「路径包含 /trunk/」恒加分，
    加上文件数 >20、修改占比 >80%，普通提交就能拿到 0.50 而被当成 merge。
    """

    def _paths(self, count, line='/d4/trunk', action='M', kind='file', prop_mods=False):
        return [{'path': f'{line}/src/f{i}.py', 'action': action, 'kind': kind, 'prop_mods': prop_mods}
                for i in range(count)]

    def _commit(self, message='', paths=None, author='dev', revision='100'):
        return {'revision': revision, 'author': author, 'date': '', 'message': message,
                'paths': paths if paths is not None else []}

    @patch.dict(os.environ, {'MERGE_DETECTION_THRESHOLD': '0.45'})
    def test_large_commit_inside_trunk_is_not_merge(self):
        commit = self._commit(
            '1.好像只能看到真实房间rid，不用看到观战rid\n'
            '2.文明战可以取消报名\n'
            '3.文明战2小时内拒绝报名（预约会自动取消）',
            self._paths(24),
        )

        result = svn_worker.detect_merge(commit)

        self.assertFalse(result['is_merge'])
        self.assertLess(result['confidence'], 0.45)

    @patch.dict(os.environ, {'MERGE_DETECTION_THRESHOLD': '0.45'})
    def test_automated_author_alone_does_not_reach_threshold(self):
        commit = self._commit('nightly sync', self._paths(30), author='jenkins')

        result = svn_worker.detect_merge(commit)

        self.assertFalse(result['is_merge'])

    @patch.dict(os.environ, {'MERGE_DETECTION_THRESHOLD': '0.45'})
    def test_cross_line_paths_are_reported_but_not_decisive(self):
        paths = self._paths(3, line='/d4/trunk') + self._paths(3, line='/d4/branches/dev')

        result = svn_worker.detect_merge(self._commit('sync', paths))

        self.assertIn('paths', result['detection_methods'])
        self.assertTrue(any('cross_line' in i for i in result['evidence']['paths']))
        self.assertFalse(result['is_merge'])

    @patch.dict(os.environ, {'MERGE_DETECTION_THRESHOLD': '0.45'})
    def test_merge_keyword_message_is_merge_without_svn_calls(self):
        handler = MagicMock()

        result = svn_worker.detect_merge(
            self._commit('Merge branch feature/login into trunk'), handler)

        self.assertTrue(result['is_merge'])
        self.assertIn('message', result['detection_methods'])
        handler.has_mergeinfo_change.assert_not_called()

    @patch.dict(os.environ, {'MERGE_DETECTION_THRESHOLD': '0.45'})
    def test_mergeinfo_change_is_merge_even_without_keywords(self):
        handler = MagicMock()
        handler.has_mergeinfo_change.return_value = True
        paths = [{'path': '/d4/trunk', 'action': 'M', 'kind': 'dir', 'prop_mods': True}]

        result = svn_worker.detect_merge(
            self._commit('r100-104 integration', paths), handler)

        self.assertTrue(result['is_merge'])
        self.assertIn('svn', result['detection_methods'])
        handler.has_mergeinfo_change.assert_called_once_with('/d4/trunk', '100')

    @patch.dict(os.environ, {'MERGE_DETECTION_THRESHOLD': '0.45'})
    def test_plain_directory_property_change_is_not_merge(self):
        # svn:ignore 之类的属性变更同样带 prop-mods，但 mergeinfo 没变
        handler = MagicMock()
        handler.has_mergeinfo_change.return_value = False
        paths = [{'path': '/d4/trunk', 'action': 'M', 'kind': 'dir', 'prop_mods': True}]

        result = svn_worker.detect_merge(
            self._commit('add ignore rule', paths), handler)

        self.assertFalse(result['is_merge'])

    def test_automated_author_matches_tokens_not_substrings(self):
        # 'ci' 子串会误伤 cindy/garcia 等真人账号，必须按词元匹配
        self.assertEqual(svn_worker._detect_author_evidence('cindy'), ([], 0.0))
        self.assertEqual(svn_worker._detect_author_evidence('garcia'), ([], 0.0))
        indicators, score = svn_worker._detect_author_evidence('gitlab-ci')
        self.assertTrue(indicators)
        self.assertGreater(score, 0)
        indicators, _ = svn_worker._detect_author_evidence('jenkins')
        self.assertTrue(indicators)

    def test_extract_svn_line_still_handles_deep_paths(self):
        # 重构出 _path_svn_line 后，按线推送的既有行为必须保持不变
        commit = {'paths': [{'path': '/d4/devel/trunk/server/x.java', 'action': 'M'}]}
        self.assertEqual(svn_worker._extract_svn_line(commit), 'trunk')

        commit = {'paths': [{'path': '/project/branches/dev-1.0/code.py', 'action': 'M'}]}
        self.assertEqual(svn_worker._extract_svn_line(commit), 'branches_dev_1_0')

        commit = {'paths': [{'path': '/code/x.py', 'action': 'M'}]}
        self.assertEqual(svn_worker._extract_svn_line(commit), '')


class TestShouldSkipMergeCommit(TestCase):
    """should_skip_merge_commit：先查 enable_merge_review 短路，再执行 merge 检测。"""

    def _commit(self, message='Merge branch dev into trunk'):
        return {'revision': '100', 'author': 'dev', 'date': '', 'message': message, 'paths': []}

    @patch.dict(os.environ, {'MERGE_DETECTION_THRESHOLD': '0.45'})
    def test_merge_review_enabled_skips_detection_entirely(self):
        # 默认 enable_merge_review=True：不跳过且完全不执行检测（不花 svn 调用、不打误导日志）
        handler = MagicMock()

        self.assertFalse(svn_worker.should_skip_merge_commit({}, self._commit(), handler))
        self.assertFalse(svn_worker.should_skip_merge_commit(
            {'enable_merge_review': True}, self._commit(), handler))
        handler.has_mergeinfo_change.assert_not_called()

    @patch.dict(os.environ, {'MERGE_DETECTION_THRESHOLD': '0.45'})
    def test_disabled_merge_review_uses_detection_result(self):
        config = {'enable_merge_review': False}
        handler = MagicMock()
        handler.has_mergeinfo_change.return_value = False

        self.assertTrue(svn_worker.should_skip_merge_commit(config, self._commit(), handler))
        self.assertFalse(svn_worker.should_skip_merge_commit(
            config, self._commit('fix payment bug'), handler))

    @patch.dict(os.environ, {'MERGE_DETECTION_THRESHOLD': '0.45'})
    def test_disabled_merge_review_detects_mergeinfo_only_commit(self):
        # 没有 merge 关键词、但 svn:mergeinfo 有变化 -> 仍应跳过
        config = {'enable_merge_review': False}
        handler = MagicMock()
        handler.has_mergeinfo_change.return_value = True
        commit = self._commit('sync branch work')
        commit['paths'] = [{'path': '/d4/trunk', 'action': 'M', 'kind': 'dir', 'prop_mods': True}]

        self.assertTrue(svn_worker.should_skip_merge_commit(config, commit, handler))


if __name__ == '__main__':
    main()
