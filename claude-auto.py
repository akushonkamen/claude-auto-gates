#!/usr/bin/env python3
"""
Claude Auto Dev - 本地 Issue → PR 自动化工具

使用 Claude Code (OAuth) + GitHub CLI (gh) 实现无需 API Key 的自动化开发流程。

Usage:
    python claude-auto.py poll                    # 轮询模式：持续监控新 Issue
    python claude-auto.py single --issue 123      # 单 Issue 模式：处理指定 Issue
    python claude-auto.py review --pr 456         # 审查模式：审查指定 PR
    python claude-auto.py setup                   # 初始化设置
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time

# 添加当前目录到 path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from executor import ClaudeExecutor
from poller import IssuePoller
from pr_creator import PRCreator
from reviewer import CodeReviewer
from gates import GateRunner, PRGate

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(SCRIPT_DIR, "config.yaml")
STATE_PATH = os.path.join(SCRIPT_DIR, "state.json")
TEMPLATES_DIR = os.path.join(SCRIPT_DIR, "templates")


def load_config() -> dict:
    """加载配置文件"""
    try:
        import yaml
    except ImportError:
        print("[!] PyYAML not installed. Install with: pip3 install pyyaml")
        print("[*] Using default config...")
        return default_config()

    if not os.path.exists(CONFIG_PATH):
        print(f"[!] Config not found: {CONFIG_PATH}")
        print("[*] Using default config...")
        return default_config()

    with open(CONFIG_PATH, "r") as f:
        config = yaml.safe_load(f)

    return config or default_config()


def default_config() -> dict:
    """默认配置"""
    return {
        "repository": "",
        "labels": {"implement": "claude:implement", "review": "claude:review"},
        "polling": {"interval": 300},
        "pr": {"auto_create": True, "draft_mode": True, "base_branch": "main"},
        "claude": {"max_turns": 20, "model": "auto"},
        "work_dir": "",
        "testing": {"enabled": False, "command": ""},
    }


def load_template(name: str) -> str:
    """加载提示词模板"""
    path = os.path.join(TEMPLATES_DIR, name)
    if not os.path.exists(path):
        print(f"[!] Template not found: {path}")
        return ""
    with open(path, "r") as f:
        return f.read()


def check_prerequisites():
    """检查前置依赖"""
    errors = []

    # 检查 claude CLI
    result = subprocess.run(["which", "claude"], capture_output=True, text=True)
    if result.returncode != 0:
        errors.append("Claude Code CLI not found. Install: https://docs.anthropic.com/en/docs/claude-code")

    # 检查 gh CLI
    result = subprocess.run(["which", "gh"], capture_output=True, text=True)
    if result.returncode != 0:
        errors.append("GitHub CLI not found. Install: https://cli.github.com")

    # 检查 gh 认证状态
    result = subprocess.run(["gh", "auth", "status"], capture_output=True, text=True)
    if result.returncode != 0:
        errors.append("GitHub CLI not authenticated. Run: gh auth login")

    # 检查 git
    result = subprocess.run(["which", "git"], capture_output=True, text=True)
    if result.returncode != 0:
        errors.append("Git not found.")

    return errors


def clone_or_find_repo(config: dict) -> str:
    """
    克隆或查找本地仓库

    Returns:
        本地仓库路径
    """
    repo = config.get("repository", "")
    work_dir = config.get("work_dir", "")

    # 如果配置了工作目录，直接使用
    if work_dir and os.path.isdir(os.path.join(work_dir, ".git")):
        print(f"[*] Using work_dir: {work_dir}")
        return work_dir

    # 否则 clone 到临时目录
    repo_name = repo.split("/")[-1] if repo else "repo"
    repo_path = os.path.join(SCRIPT_DIR, "repos", repo_name)

    if os.path.isdir(os.path.join(repo_path, ".git")):
        print(f"[*] Found existing clone: {repo_path}")
        # 拉取最新
        subprocess.run(["git", "fetch", "--all"], cwd=repo_path, capture_output=True)
        return repo_path

    # Clone
    if not repo:
        print("[!] Repository not configured. Set 'repository' in config.yaml")
        sys.exit(1)

    os.makedirs(os.path.join(SCRIPT_DIR, "repos"), exist_ok=True)

    print(f"[*] Cloning {repo}...")
    result = subprocess.run(
        ["gh", "repo", "clone", repo, repo_path],
        capture_output=True, text=True,
    )

    if result.returncode != 0:
        print(f"[!] Clone failed: {result.stderr}")
        sys.exit(1)

    print(f"[*] Cloned to: {repo_path}")
    return repo_path


def process_issue(issue: dict, config: dict) -> bool:
    """
    处理单个 Issue 的完整流程

    Returns:
        是否成功
    """
    issue_num = issue["number"]
    issue_title = issue.get("title", "Untitled")

    print(f"\n{'='*60}")
    print(f"  Processing Issue #{issue_num}: {issue_title}")
    print(f"{'='*60}\n")

    # 初始化组件
    executor = ClaudeExecutor(config)
    pr_creator = PRCreator(config)
    branch_name = f"claude/issue-{issue_num}"

    # Step 1: 克隆/查找仓库
    try:
        repo_path = clone_or_find_repo(config)
    except Exception as e:
        print(f"  [!] Repo setup failed: {e}")
        return False

    # Step 2: 创建功能分支
    if not pr_creator.create_branch(repo_path, branch_name):
        print(f"  [!] Failed to create branch: {branch_name}")
        return False

    # Step 3: 分析 Issue
    print(f"\n  Step 1/4: Analyzing issue #{issue_num}...")
    analyze_template = load_template("issue-analyze.md")
    if not analyze_template:
        return False

    analyze_prompt = executor.analyze_issue(issue, analyze_template)
    analyze_result = executor.run_prompt(
        prompt=analyze_prompt,
        work_dir=repo_path,
        max_turns=5,
    )

    if not analyze_result["success"]:
        print(f"  [!] Analysis failed: {analyze_result.get('error')}")
        return False

    analysis = analyze_result["output"]
    print(f"  [*] Analysis complete ({len(analysis)} chars)")

    # Step 4: 实现代码
    print(f"\n  Step 2/4: Implementing changes...")
    implement_template = load_template("code-implement.md")
    if not implement_template:
        return False

    impl_result = executor.implement_issue(
        issue=issue,
        repo_path=repo_path,
        analysis=analysis,
        template=implement_template,
    )

    if not impl_result["success"]:
        # Claude CLI 可能返回非零退出码但实际已完成工作
        # 检查是否有实际文件变更来判断是否成功
        if impl_result.get("output") and len(impl_result["output"]) > 10:
            print(f"  [~] Claude returned non-zero but produced output, checking for changes...")
        else:
            print(f"  [!] Implementation failed: {impl_result.get('error')}")
            return False

    print(f"  [*] Implementation complete")

    # Step 5: 提交变更
    print(f"\n  Step 3/4: Committing changes...")
    has_changes = pr_creator.has_changes(repo_path)

    if not has_changes:
        print(f"  [!] No changes detected after implementation")
        return False

    # 确定提交消息前缀
    commit_prefix = "feat" if "feature" in issue_title.lower() or "add" in issue_title.lower() else "fix"
    commit_msg = f"{commit_prefix}: {issue_title} (#{issue_num})"

    if not pr_creator.commit_changes(repo_path, commit_msg):
        print(f"  [!] Failed to commit changes")
        return False

    # Step 5.5: 门禁检查（第一阶段：不需要 PR 信息）
    print(f"\n  Step 3.5/4: Running pre-PR gate checks...")
    gate_runner = GateRunner(config)

    # 只运行不需要 PR 信息的门禁
    pre_pr_results = []
    for gate in gate_runner.gates:
        if not isinstance(gate, PRGate):  # 跳过 PR 门禁
            result = gate.run(repo_path, commit_message=commit_msg)
            pre_pr_results.append(result)
            if result.status.value == "pass":
                print(f"  ✅ {result.name}: passed ({result.duration_ms}ms)")
            elif result.status.value == "fail":
                action = result.fail_action.upper()
                print(f"  ❌ {result.name}: failed ({action})")
            elif result.status.value == "skipped":
                print(f"  ⏭️  {result.name}: skipped")

    # 检查第一阶段门禁
    if gate_runner.should_block_pr(pre_pr_results):
        print(f"\n  [!] Pre-PR gate checks FAILED — blocking PR creation")
        pr_creator.push_branch(repo_path, branch_name)
        poller = IssuePoller(config, STATE_PATH)
        poller.add_comment(
            issue_num,
            gate_runner.generate_report(pre_pr_results, branch_name)
        )
        return False

    # Step 6: 准备并检查 PR
    print(f"\n  Step 4/4: Creating PR...")

    if not pr_creator.push_branch(repo_path, branch_name):
        return False

    if config.get("pr", {}).get("auto_create", True):
        pr_body = pr_creator.generate_pr_body(issue, analysis)
        pr_title = f"[Auto] {issue_title} (#{issue_num})"

        # 第二阶段：PR 门禁检查
        print(f"\n  [*] Running PR gate checks...")
        pr_gate = None
        for gate in gate_runner.gates:
            if isinstance(gate, PRGate):
                pr_gate = gate
                break

        if pr_gate:
            pr_result = pr_gate.run(repo_path, pr_title=pr_title, pr_body=pr_body)
            pre_pr_results.append(pr_result)
            if pr_result.status.value == "pass":
                print(f"  ✅ {pr_gate.name}: passed")
            elif pr_result.status.value == "fail":
                action = pr_gate.fail_action.upper()
                print(f"  ❌ {pr_gate.name}: failed ({action})")

            if pr_result.status.value == "fail" and pr_gate.fail_action == "block":
                print(f"\n  [!] PR gate check FAILED — blocking PR creation")
                poller = IssuePoller(config, STATE_PATH)
                poller.add_comment(
                    issue_num,
                    gate_runner.generate_report(pre_pr_results, branch_name)
                )
                return False

        # 所有门禁通过，创建 PR
        pr_info = pr_creator.create_pr(
            branch_name=branch_name,
            title=pr_title,
            body=pr_body,
        )

        if pr_info:
            print(f"\n  ✓ PR created: {pr_info['url']}")

            # 可选：自动审查
            if pr_info.get("number"):
                print(f"\n  [*] Running automated review...")
                reviewer = CodeReviewer(config, executor)
                review_template = load_template("pr-review.md")
                if review_template:
                    reviewer.review_and_comment(
                        pr_number=pr_info["number"],
                        repo_path=repo_path,
                        template=review_template,
                    )
            return True
        else:
            print(f"  [!] PR creation failed")
            return False
    else:
        print(f"\n  ✓ Changes committed and pushed to: {branch_name}")
        print(f"  [*] Auto-create PR is disabled. Create manually with gh pr create.")
        return True


def cmd_poll(args, config):
    """轮询模式"""
    poller = IssuePoller(config, STATE_PATH)

    if not config.get("repository"):
        print("[!] Repository not configured. Run: python claude-auto.py setup")
        sys.exit(1)

    poller.poll_loop(
        callback=lambda issue: process_issue(issue, config),
        interval=args.interval,
    )


def cmd_single(args, config):
    """处理单个 Issue"""
    if not args.issue:
        print("[!] Please specify an issue number: --issue <number>")
        sys.exit(1)

    poller = IssuePoller(config, STATE_PATH)
    issue = poller.get_issue(args.issue)

    if not issue:
        print(f"[!] Issue #{args.issue} not found")
        sys.exit(1)

    success = process_issue(issue, config)
    poller.mark_processed(args.issue, "completed" if success else "failed")

    sys.exit(0 if success else 1)


def cmd_review(args, config):
    """审查指定 PR"""
    if not args.pr:
        print("[!] Please specify a PR number: --pr <number>")
        sys.exit(1)

    repo_path = clone_or_find_repo(config)
    executor = ClaudeExecutor(config)
    reviewer = CodeReviewer(config, executor)
    review_template = load_template("pr-review.md")

    if not review_template:
        print("[!] Review template not found")
        sys.exit(1)

    success = reviewer.review_and_comment(
        pr_number=args.pr,
        repo_path=repo_path,
        template=review_template,
    )

    sys.exit(0 if success else 1)


def cmd_setup(args, config):
    """初始化设置"""
    print("=" * 50)
    print("  Claude Auto Dev - Setup")
    print("=" * 50)
    print()

    # 检查依赖
    print("[1/4] Checking prerequisites...")
    errors = check_prerequisites()
    if errors:
        for e in errors:
            print(f"  ✗ {e}")
        print("\nPlease fix the above issues and run setup again.")
        sys.exit(1)
    else:
        print("  ✓ All prerequisites met")
    print()

    # 配置仓库
    print("[2/4] Configure repository")
    current_repo = config.get("repository", "")
    if current_repo:
        print(f"  Current: {current_repo}")

    repo = input("  Enter repository (owner/repo): ").strip()
    if repo:
        config["repository"] = repo
        print(f"  ✓ Repository set to: {repo}")
    print()

    # 配置标签
    print("[3/4] Configure labels")
    print(f"  Implementation label: {config['labels']['implement']}")
    print(f"  Review label: {config['labels']['review']}")
    print("  (Press Enter to keep defaults)")
    print()

    # 配置 PR
    print("[4/4] Configure PR settings")
    print(f"  Draft mode: {config['pr']['draft_mode']}")
    print(f"  Base branch: {config['pr']['base_branch']}")
    print("  (Press Enter to keep defaults)")
    print()

    # 保存配置
    try:
        import yaml
        with open(CONFIG_PATH, "w") as f:
            yaml.dump(config, f, default_flow_style=False, allow_unicode=True)
        print(f"✓ Config saved to {CONFIG_PATH}")
    except ImportError:
        print("[!] PyYAML not installed. Install with: pip3 install pyyaml")
        print(f"[*] Please manually edit {CONFIG_PATH}")

    print()
    print("=" * 50)
    print("  Setup complete!")
    print()
    print("  Next steps:")
    print(f"  1. Create a label '{config['labels']['implement']}' in your GitHub repo")
    print("  2. Create an Issue and apply the label")
    print("  3. Run: python claude-auto.py single --issue <number>")
    print("=" * 50)


def cmd_check(args, config):
    """检查环境和配置状态"""
    print("=" * 50)
    print("  Claude Auto Dev - Status Check")
    print("=" * 50)
    print()

    # 前置依赖
    print("[Prerequisites]")
    errors = check_prerequisites()
    if errors:
        for e in errors:
            print(f"  ✗ {e}")
    else:
        print("  ✓ All prerequisites met")
    print()

    # 配置
    print("[Configuration]")
    print(f"  Repository: {config.get('repository', '(not set)')}")
    print(f"  Implement label: {config.get('labels', {}).get('implement', '(not set)')}")
    print(f"  Review label: {config.get('labels', {}).get('review', '(not set)')}")
    print(f"  PR draft mode: {config.get('pr', {}).get('draft_mode', True)}")
    print(f"  Base branch: {config.get('pr', {}).get('base_branch', 'main')}")
    print()

    # 状态
    print("[State]")
    if os.path.exists(STATE_PATH):
        with open(STATE_PATH, "r") as f:
            state = json.load(f)
        processed = len(state.get("processed_issues", {}))
        last_poll = state.get("last_poll", "never")
        print(f"  Processed issues: {processed}")
        print(f"  Last poll: {last_poll}")
    else:
        print("  No state file yet")
    print()

    # 模板
    print("[Templates]")
    for t in ["issue-analyze.md", "code-implement.md", "pr-review.md"]:
        path = os.path.join(TEMPLATES_DIR, t)
        status = "✓" if os.path.exists(path) else "✗"
        print(f"  {status} {t}")


def main():
    parser = argparse.ArgumentParser(
        description="Claude Auto Dev - Issue → PR automation",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python claude-auto.py setup                    # Initial setup
  python claude-auto.py check                    # Check status
  python claude-auto.py single --issue 123       # Process one issue
  python claude-auto.py poll                     # Continuous polling
  python claude-auto.py poll --interval 120      # Poll every 2 minutes
  python claude-auto.py review --pr 456          # Review a PR
        """,
    )

    subparsers = parser.add_subparsers(dest="command", help="Command to run")

    # poll
    poll_parser = subparsers.add_parser("poll", help="Continuously poll for new issues")
    poll_parser.add_argument(
        "--interval", type=int, default=None,
        help="Polling interval in seconds (default: from config)"
    )

    # single
    single_parser = subparsers.add_parser("single", help="Process a single issue")
    single_parser.add_argument("--issue", type=int, required=True, help="Issue number")

    # review
    review_parser = subparsers.add_parser("review", help="Review a pull request")
    review_parser.add_argument("--pr", type=int, required=True, help="PR number")

    # setup
    subparsers.add_parser("setup", help="Initial setup wizard")

    # check
    subparsers.add_parser("check", help="Check environment and config status")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(0)

    # 加载配置
    config = load_config()

    # 路由到对应命令
    commands = {
        "poll": cmd_poll,
        "single": cmd_single,
        "review": cmd_review,
        "setup": cmd_setup,
        "check": cmd_check,
    }

    handler = commands.get(args.command)
    if handler:
        handler(args, config)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
