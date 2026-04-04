"""
Claude Code 执行器 - 调用本地 Claude Code CLI 完成编码任务
"""

import json
import subprocess
from typing import Optional


class ClaudeExecutor:
    """封装 Claude Code CLI 调用"""

    def __init__(self, config: dict):
        self.config = config
        self.claude_cmd = self._find_claude()

    def _find_claude(self) -> str:
        """查找 claude CLI 路径"""
        result = subprocess.run(
            ["which", "claude"], capture_output=True, text=True
        )
        if result.returncode != 0:
            raise RuntimeError(
                "claude CLI not found. Please install Claude Code first."
            )
        return result.stdout.strip()

    def run_prompt(
        self,
        prompt: str,
        work_dir: str,
        max_turns: Optional[int] = None,
        allowed_tools: Optional[list] = None,
    ) -> dict:
        """
        执行 Claude Code 提示词并返回结果

        Args:
            prompt: 提示词内容
            work_dir: 工作目录（通常是仓库路径）
            max_turns: 最大对话轮次
            allowed_tools: 允许的工具列表

        Returns:
            {"success": bool, "output": str, "error": str|None}
        """
        max_turns = max_turns or self.config.get("claude", {}).get("max_turns", 20)

        try:
            cmd = [
                self.claude_cmd,
                "-p",  # 非交互模式
                "--max-turns", str(max_turns),
                "--output-format", "json",
            ]

            if allowed_tools:
                cmd.extend(["--allowedTools", ",".join(allowed_tools)])

            print(f"  [executor] Running Claude Code in {work_dir}")
            print(f"  [executor] Prompt length: {len(prompt)} chars")

            # 通过 stdin 传入 prompt，避免参数解析问题
            result = subprocess.run(
                cmd,
                cwd=work_dir,
                input=prompt,
                capture_output=True,
                text=True,
                timeout=900,  # 15 分钟超时
            )

            output = result.stdout
            error = result.stderr if result.returncode != 0 else None

            if error:
                print(f"  [executor] stderr: {error[:500]}")

            # 尝试解析 JSON 输出
            parsed = self._parse_output(output)

            return {
                "success": result.returncode == 0,
                "output": parsed.get("result", output) if parsed else output,
                "raw_output": output,
                "error": error,
            }

        except subprocess.TimeoutExpired:
            return {
                "success": False,
                "output": "",
                "error": "Claude Code execution timed out (600s)",
            }
        except Exception as e:
            return {
                "success": False,
                "output": "",
                "error": str(e),
            }

    def _parse_output(self, output: str) -> Optional[dict]:
        """尝试解析 Claude Code 的 JSON 输出"""
        try:
            return json.loads(output)
        except (json.JSONDecodeError, TypeError):
            return None

    def analyze_issue(self, issue: dict, template: str) -> str:
        """
        使用模板分析 Issue，返回分析结果文本
        """
        prompt = (
            template
            .replace("{{issue_number}}", str(issue["number"]))
            .replace("{{issue_title}}", issue.get("title", ""))
            .replace("{{issue_body}}", issue.get("body", "") or "No description provided.")
        )
        return prompt

    def implement_issue(
        self,
        issue: dict,
        repo_path: str,
        analysis: str,
        template: str,
    ) -> dict:
        """
        让 Claude Code 实现 Issue 描述的功能

        Args:
            issue: GitHub Issue 数据
            repo_path: 本地仓库路径
            analysis: Issue 分析结果
            template: 实现提示词模板

        Returns:
            执行结果 dict
        """
        prompt = (
            template
            .replace("{{issue_number}}", str(issue["number"]))
            .replace("{{issue_title}}", issue.get("title", ""))
            .replace("{{issue_body}}", issue.get("body", "") or "No description provided.")
            .replace("{{analysis}}", analysis)
        )

        return self.run_prompt(
            prompt=prompt,
            work_dir=repo_path,
            allowed_tools=[
                "Bash", "Read", "Write", "Edit",
                "Glob", "Grep", "mcp__plugin_oh-my-claudecode_t__ast_grep_replace",
            ],
        )
