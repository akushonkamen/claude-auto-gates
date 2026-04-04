"""
PR 创建器 - 使用 gh CLI 创建 Pull Request
"""

import json
import os
import subprocess
import tempfile
from typing import Optional


class PRCreator:
    """使用 GitHub CLI 创建和管理 PR"""

    def __init__(self, config: dict):
        self.config = config
        self.repo = config.get("repository", "")

    def create_branch(self, repo_path: str, branch_name: str, base_branch: str = None) -> bool:
        """
        创建并切换到新分支

        Args:
            repo_path: 本地仓库路径
            branch_name: 新分支名
            base_branch: 基础分支

        Returns:
            是否成功
        """
        base_branch = base_branch or self.config.get("pr", {}).get("base_branch", "main")

        # 先 fetch 最新代码并切到 base 分支
        cmds = [
            ["git", "fetch", "origin", base_branch],
            ["git", "checkout", base_branch],
            ["git", "pull", "origin", base_branch],
            ["git", "checkout", "-b", branch_name],
        ]

        for cmd in cmds:
            result = subprocess.run(
                cmd, cwd=repo_path, capture_output=True, text=True
            )
            if result.returncode != 0:
                # 分支可能已存在，尝试直接切换
                if "already exists" in result.stderr:
                    result = subprocess.run(
                        ["git", "checkout", branch_name],
                        cwd=repo_path, capture_output=True, text=True,
                    )
                    if result.returncode == 0:
                        print(f"  [pr] Switched to existing branch: {branch_name}")
                        return True

                print(f"  [pr] Git error: {result.stderr}")
                return False

        print(f"  [pr] Created branch: {branch_name} (based on {base_branch})")
        return True

    def has_changes(self, repo_path: str) -> bool:
        """检查工作目录是否有未提交的变更"""
        result = subprocess.run(
            ["git", "diff", "--stat"],
            cwd=repo_path, capture_output=True, text=True,
        )
        if result.stdout.strip():
            return True

        result = subprocess.run(
            ["git", "diff", "--cached", "--stat"],
            cwd=repo_path, capture_output=True, text=True,
        )
        if result.stdout.strip():
            return True

        # 检查未追踪文件
        result = subprocess.run(
            ["git", "ls-files", "--others", "--exclude-standard"],
            cwd=repo_path, capture_output=True, text=True,
        )
        return bool(result.stdout.strip())

    def commit_changes(self, repo_path: str, message: str) -> bool:
        """提交所有变更"""
        cmds = [
            ["git", "add", "-A"],
            ["git", "commit", "-m", message],
        ]

        for cmd in cmds:
            result = subprocess.run(
                cmd, cwd=repo_path, capture_output=True, text=True,
            )
            if result.returncode != 0:
                if "nothing to commit" in result.stdout:
                    print("  [pr] No changes to commit")
                    return False
                print(f"  [pr] Git error: {result.stderr}")
                return False

        print(f"  [pr] Changes committed: {message}")
        return True

    def push_branch(self, repo_path: str, branch_name: str) -> bool:
        """推送分支到远程"""
        # 检查远程分支是否存在
        result = subprocess.run(
            ["git", "ls-remote", "--heads", "origin", branch_name],
            cwd=repo_path, capture_output=True, text=True,
        )
        remote_exists = result.returncode == 0 and branch_name in result.stdout

        # 如果远程分支存在，使用 --force
        cmd = ["git", "push", "-u", "origin", branch_name]
        if remote_exists:
            cmd.append("--force")
            print(f"  [pr] Remote branch exists, using --force")

        result = subprocess.run(
            cmd, cwd=repo_path, capture_output=True, text=True,
        )

        if result.returncode != 0:
            print(f"  [pr] Push error: {result.stderr}")
            return False

        print(f"  [pr] Pushed branch: {branch_name}")
        return True

    def create_pr(
        self,
        branch_name: str,
        title: str,
        body: str,
        draft: bool = None,
        base_branch: str = None,
    ) -> Optional[dict]:
        """
        创建 Pull Request

        Returns:
            PR 信息 dict 或 None
        """
        draft = draft if draft is not None else self.config.get("pr", {}).get("draft_mode", True)
        base_branch = base_branch or self.config.get("pr", {}).get("base_branch", "main")

        # 将 body 写入临时文件避免 shell 转义问题
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".md", delete=False
        ) as f:
            f.write(body)
            body_file = f.name

        try:
            cmd = [
                "gh", "pr", "create",
                "--repo", self.repo,
                "--head", branch_name,
                "--base", base_branch,
                "--title", title,
                "--body-file", body_file,
            ]

            if draft:
                cmd.append("--draft")

            print(f"  [pr] Creating PR: {title}")

            result = subprocess.run(cmd, capture_output=True, text=True)

            if result.returncode != 0:
                print(f"  [pr] Error creating PR: {result.stderr}")
                return None

            # 解析 PR URL 获取编号
            pr_url = result.stdout.strip()
            print(f"  [pr] PR created: {pr_url}")

            # 获取 PR 详情
            pr_number = pr_url.split("/")[-1]
            return {
                "url": pr_url,
                "number": int(pr_number) if pr_number.isdigit() else None,
                "draft": draft,
            }

        finally:
            os.unlink(body_file)

    def generate_pr_body(self, issue: dict, analysis: str = "") -> str:
        """生成 PR 描述"""
        issue_num = issue["number"]
        issue_title = issue.get("title", "")

        body_parts = [
            f"## Summary",
            f"",
            f"Implements #{issue_num}: {issue_title}",
            f"",
        ]

        if analysis:
            body_parts.extend([
                f"## Implementation Plan",
                f"",
                analysis,
                f"",
            ])

        body_parts.extend([
            f"## Test Plan",
            f"",
            f"- [ ] Verify the implementation matches the Issue requirements",
            f"- [ ] Run existing tests to ensure no regressions",
            f"- [ ] Manual testing of new functionality",
            f"",
            f"---",
            f"*This PR was automatically generated by [claude-auto-dev](https://github.com)*",
        ])

        return "\n".join(body_parts)
