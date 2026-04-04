"""
GitHub Issue 轮询器 - 使用 gh CLI 获取和追踪 Issues
"""

import json
import os
import subprocess
import time
from typing import Optional


class IssuePoller:
    """轮询 GitHub Issues 并追踪处理状态"""

    def __init__(self, config: dict, state_file: str):
        self.config = config
        self.repo = config.get("repository", "")
        self.label = config.get("labels", {}).get("implement", "claude:implement")
        self.state_file = state_file
        self.state = self._load_state()

    def _load_state(self) -> dict:
        """加载状态文件"""
        if os.path.exists(self.state_file):
            with open(self.state_file, "r") as f:
                return json.load(f)
        return {"processed_issues": {}, "last_poll": None}

    def save_state(self):
        """保存状态文件"""
        with open(self.state_file, "w") as f:
            json.dump(self.state, f, indent=2, ensure_ascii=False)

    def fetch_issues(self) -> list:
        """
        获取带有目标标签的未处理 Issues

        Returns:
            Issue 列表
        """
        if not self.repo:
            print("  [poller] Error: repository not configured in config.yaml")
            return []

        cmd = [
            "gh", "issue", "list",
            "--repo", self.repo,
            "--label", self.label,
            "--state", "open",
            "--json", "number,title,body,labels,createdAt,updatedAt",
            "--limit", "50",
        ]

        print(f"  [poller] Fetching issues with label '{self.label}' from {self.repo}")

        result = subprocess.run(cmd, capture_output=True, text=True)

        if result.returncode != 0:
            print(f"  [poller] Error fetching issues: {result.stderr}")
            return []

        try:
            issues = json.loads(result.stdout)
        except json.JSONDecodeError:
            print(f"  [poller] Error parsing issues JSON")
            return []

        # 过滤已处理的 Issues
        new_issues = []
        for issue in issues:
            issue_num = str(issue["number"])
            if issue_num not in self.state["processed_issues"]:
                new_issues.append(issue)

        print(f"  [poller] Found {len(issues)} issues, {len(new_issues)} new")
        return new_issues

    def get_issue(self, issue_number: int) -> Optional[dict]:
        """获取单个 Issue 的详细信息"""
        cmd = [
            "gh", "issue", "view", str(issue_number),
            "--repo", self.repo,
            "--json", "number,title,body,labels,createdAt,updatedAt,assignees",
        ]

        result = subprocess.run(cmd, capture_output=True, text=True)

        if result.returncode != 0:
            print(f"  [poller] Error fetching issue #{issue_number}: {result.stderr}")
            return None

        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError:
            return None

    def mark_processed(self, issue_number: int, status: str, pr_number: int = None):
        """标记 Issue 为已处理"""
        self.state["processed_issues"][str(issue_number)] = {
            "status": status,
            "pr_number": pr_number,
            "processed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }
        self.state["last_poll"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        self.save_state()

    def add_comment(self, issue_number: int, comment: str):
        """在 Issue 上添加评论"""
        cmd = [
            "gh", "issue", "comment", str(issue_number),
            "--repo", self.repo,
            "--body", comment,
        ]

        result = subprocess.run(cmd, capture_output=True, text=True)

        if result.returncode != 0:
            print(f"  [poller] Error commenting on issue #{issue_number}: {result.stderr}")
        else:
            print(f"  [poller] Comment added to issue #{issue_number}")

    def poll_loop(self, callback, interval: int = None):
        """
        持续轮询并处理新 Issues

        Args:
            callback: 处理 Issue 的回调函数 callback(issue) -> bool
            interval: 轮询间隔（秒）
        """
        interval = interval or self.config.get("polling", {}).get("interval", 300)

        print(f"  [poller] Starting poll loop (interval: {interval}s)")
        print(f"  [poller] Watching {self.repo} for issues labeled '{self.label}'")
        print(f"  [poller] Press Ctrl+C to stop\n")

        while True:
            try:
                issues = self.fetch_issues()

                for issue in issues:
                    issue_num = issue["number"]
                    print(f"\n{'='*60}")
                    print(f"  [poller] Processing issue #{issue_num}: {issue['title']}")
                    print(f"{'='*60}")

                    # 在 Issue 上添加处理中评论
                    self.add_comment(
                        issue_num,
                        f"🤖 Claude Code is analyzing this issue and working on implementation...\n\n"
                        f"_This is an automated message from [claude-auto-dev](https://github.com)_"
                    )

                    try:
                        success = callback(issue)
                        status = "completed" if success else "failed"
                    except Exception as e:
                        print(f"  [poller] Error processing issue #{issue_num}: {e}")
                        status = "error"

                    self.mark_processed(issue_num, status)

                    if status == "completed":
                        self.add_comment(
                            issue_num,
                            f"✅ Implementation complete. Please review the linked PR."
                        )
                    else:
                        self.add_comment(
                            issue_num,
                            f"❌ Implementation failed. Please check the logs or try again."
                        )

                self.state["last_poll"] = time.strftime("%Y-%m-%dT%H:%M:%S")
                self.save_state()

                print(f"\n  [poller] Next poll in {interval}s...")
                time.sleep(interval)

            except KeyboardInterrupt:
                print("\n  [poller] Polling stopped by user")
                break
