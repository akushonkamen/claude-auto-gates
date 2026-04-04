"""
代码审查器 - 使用 Claude Code 自动审查 PR
"""

import json
import subprocess
from typing import Optional


class CodeReviewer:
    """使用 Claude Code 审查 PR 代码变更"""

    def __init__(self, config: dict, executor):
        self.config = config
        self.repo = config.get("repository", "")
        self.executor = executor

    def get_pr_diff(self, pr_number: int) -> Optional[str]:
        """获取 PR 的 diff"""
        cmd = [
            "gh", "pr", "diff", str(pr_number),
            "--repo", self.repo,
        ]

        result = subprocess.run(cmd, capture_output=True, text=True)

        if result.returncode != 0:
            print(f"  [reviewer] Error fetching PR diff: {result.stderr}")
            return None

        return result.stdout

    def get_pr_info(self, pr_number: int) -> Optional[dict]:
        """获取 PR 基本信息"""
        cmd = [
            "gh", "pr", "view", str(pr_number),
            "--repo", self.repo,
            "--json", "number,title,body,headRefName,baseRefName,url",
        ]

        result = subprocess.run(cmd, capture_output=True, text=True)

        if result.returncode != 0:
            print(f"  [reviewer] Error fetching PR info: {result.stderr}")
            return None

        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError:
            return None

    def review_pr(
        self,
        pr_number: int,
        repo_path: str,
        template: str,
    ) -> Optional[str]:
        """
        审查 PR 并返回审查意见

        Args:
            pr_number: PR 编号
            repo_path: 本地仓库路径
            template: 审查提示词模板

        Returns:
            审查意见文本
        """
        # 获取 PR 信息和 diff
        pr_info = self.get_pr_info(pr_number)
        if not pr_info:
            return None

        pr_diff = self.get_pr_diff(pr_number)
        if not pr_diff:
            return None

        # 截断过长的 diff
        max_diff_length = 50000
        if len(pr_diff) > max_diff_length:
            pr_diff = pr_diff[:max_diff_length] + "\n\n... (diff truncated)"

        # 构建审查提示词
        prompt = (
            template
            .replace("{{pr_title}}", pr_info.get("title", ""))
            .replace("{{pr_diff}}", pr_diff)
        )

        print(f"  [reviewer] Reviewing PR #{pr_number}: {pr_info.get('title', '')}")
        print(f"  [reviewer] Diff size: {len(pr_diff)} chars")

        # 调用 Claude Code 执行审查
        result = self.executor.run_prompt(
            prompt=prompt,
            work_dir=repo_path,
            max_turns=3,  # 审查不需要太多轮次
        )

        if result["success"]:
            return result["output"]
        else:
            print(f"  [reviewer] Review failed: {result.get('error', 'Unknown error')}")
            return None

    def post_review_comment(self, pr_number: int, review: str) -> bool:
        """在 PR 上发布审查评论"""
        cmd = [
            "gh", "pr", "comment", str(pr_number),
            "--repo", self.repo,
            "--body", f"## 🤖 Automated Code Review\n\n{review}",
        ]

        result = subprocess.run(cmd, capture_output=True, text=True)

        if result.returncode != 0:
            print(f"  [reviewer] Error posting review: {result.stderr}")
            return False

        print(f"  [reviewer] Review posted on PR #{pr_number}")
        return True

    def review_and_comment(
        self,
        pr_number: int,
        repo_path: str,
        template: str,
    ) -> bool:
        """审查 PR 并自动发布评论"""
        review = self.review_pr(pr_number, repo_path, template)

        if review:
            return self.post_review_comment(pr_number, review)
        return False
