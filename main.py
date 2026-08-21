from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register
from astrbot.core.utils.astrbot_path import get_astrbot_data_path

_LOG_HEADER_PATTERN = re.compile(
    r"^\[(?:\d{4}-\d{2}-\d{2}\s+)?\d{2}:\d{2}:\d{2}(?:\.\d+)?\]"
)
_LOG_LEVEL_PATTERN = re.compile(
    r"\[(DEBUG|DBUG|INFO|WARN|WARNING|ERROR|ERRO|CRITICAL|CRIT)\]",
    re.IGNORECASE,
)
_LEVEL_ALIASES = {
    "DBUG": "DEBUG",
    "DEBUG": "DEBUG",
    "INFO": "INFO",
    "WARN": "WARN",
    "WARNING": "WARN",
    "ERRO": "ERROR",
    "ERROR": "ERROR",
    "CRIT": "CRITICAL",
    "CRITICAL": "CRITICAL",
}


@register(
    "astrbot_plugin_seelog",
    "Soulter",
    "为大模型提供 AstrBot 系统的运行日志查询与检索工具",
    "1.1.0",
)
class SeeLogPlugin(Star):
    """Plugin providing LLM tools to inspect and query system logs."""

    def __init__(self, context: Context, config: dict[str, Any] | None = None) -> None:
        """Initialize SeeLog plugin.

        Args:
            context: AstrBot plugin context.
            config: Optional plugin configuration.
        """
        super().__init__(context)
        self.config = config or {}

    def _normalize_level(self, level: str) -> str:
        """Normalize log level string to standard level name.

        Args:
            level: Raw log level name.

        Returns:
            Normalized uppercase log level string or empty string.
        """
        cleaned = level.strip().upper()
        return _LEVEL_ALIASES.get(cleaned, cleaned)

    def _get_log_file_path(self) -> Path:
        """Resolve the system log file path.

        Returns:
            Path object pointing to the astrbot.log file.
        """
        return Path(get_astrbot_data_path()) / "logs" / "astrbot.log"

    def _count_total_lines(self, file_path: Path) -> int:
        """Count the total number of lines in the file.

        Args:
            file_path: Path to the target file.

        Returns:
            Total line count.
        """
        try:
            with file_path.open("r", encoding="utf-8", errors="ignore") as f:
                return sum(1 for _ in f)
        except Exception:
            return 0

    def _read_line_range(
        self,
        file_path: Path,
        start_line: int,
        end_line: int,
        admin_only_levels: set[str],
        is_admin: bool,
    ) -> list[str]:
        """Read a specific line range from the log file.

        Args:
            file_path: Target log file path.
            start_line: 1-indexed starting line number.
            end_line: 1-indexed ending line number (inclusive).
            admin_only_levels: Set of log levels requiring admin permissions.
            is_admin: Whether the current requester is an administrator.

        Returns:
            List of formatted lines with line numbers.
        """
        result: list[str] = []
        current_record_level = "INFO"

        try:
            with file_path.open("r", encoding="utf-8", errors="ignore") as f:
                for line_no, raw_line in enumerate(f, 1):
                    if line_no < start_line:
                        continue
                    if line_no > end_line:
                        break

                    line = raw_line.rstrip("\r\n")
                    if _LOG_HEADER_PATTERN.match(line):
                        level_match = _LOG_LEVEL_PATTERN.search(line)
                        current_record_level = (
                            self._normalize_level(level_match.group(1))
                            if level_match
                            else "INFO"
                        )

                    # Check permission for this record
                    if not is_admin and current_record_level in admin_only_levels:
                        result.append(
                            f"{line_no:4d} | [权限受限：该行日志需要管理员权限]"
                        )
                    else:
                        result.append(f"{line_no:4d} | {line}")

        except Exception as e:
            logger.error(f"Error reading line range from {file_path}: {e}")
            return [f"[Error reading log file: {e}]"]

        return result

    def _read_logs_reverse(
        self,
        file_path: Path,
        keyword: str = "",
        target_level: str = "",
        max_lines: int = 50,
        admin_only_levels: set[str] | None = None,
        is_admin: bool = False,
    ) -> list[str]:
        """Read log file backwards and return matched lines with line numbers in chronological order.

        Args:
            file_path: Target log file path.
            keyword: Optional search keyword.
            target_level: Optional target log level.
            max_lines: Maximum number of output lines.
            admin_only_levels: Set of log levels requiring admin permissions.
            is_admin: Whether the current requester is an administrator.

        Returns:
            List of formatted log lines with line numbers in chronological order.
        """
        if not file_path.exists() or not file_path.is_file():
            return []

        admin_levels = admin_only_levels or set()
        norm_target_level = self._normalize_level(target_level) if target_level else ""
        norm_keyword = keyword.strip().lower()

        total_lines = self._count_total_lines(file_path)
        if total_lines == 0:
            return []

        matched_records: list[list[tuple[int, str]]] = []
        pending_continuation_lines: list[tuple[int, str]] = []
        collected_line_count = 0
        chunk_size = 16384

        try:
            with file_path.open("rb") as f:
                f.seek(0, 2)
                position = f.tell()
                remainder = b""
                curr_line_no = total_lines

                # If file ends with newline delimiter, adjust position to avoid trailing empty split
                if position > 0:
                    f.seek(position - 1)
                    if f.read(1) == b"\n":
                        position -= 1
                        if position > 0:
                            f.seek(position - 1)
                            if f.read(1) == b"\r":
                                position -= 1

                while position > 0 or remainder:
                    if position > 0:
                        read_size = min(chunk_size, position)
                        position -= read_size
                        f.seek(position)
                        chunk = f.read(read_size)
                        raw_data = chunk + remainder
                    else:
                        raw_data = remainder
                        remainder = b""

                    lines = raw_data.split(b"\n")
                    if position > 0:
                        remainder = lines[0]
                        lines = lines[1:]
                    else:
                        remainder = b""

                    # Process lines in reverse order (from bottom of chunk to top)
                    for raw_line in reversed(lines):
                        line = raw_line.decode("utf-8", errors="ignore").rstrip("\r\n")
                        line_no = curr_line_no
                        curr_line_no -= 1

                        if not line and not pending_continuation_lines:
                            continue

                        if _LOG_HEADER_PATTERN.match(line):
                            # Completed a full log record
                            record_items = [
                                (line_no, line),
                                *pending_continuation_lines,
                            ]
                            pending_continuation_lines = []

                            # Extract and normalize level
                            level_match = _LOG_LEVEL_PATTERN.search(line)
                            record_level = (
                                self._normalize_level(level_match.group(1))
                                if level_match
                                else "INFO"
                            )

                            # Permission check: skip admin-only level if user is not admin
                            if not is_admin and record_level in admin_levels:
                                continue

                            # Target level filter check
                            if (
                                norm_target_level
                                and norm_target_level != "ALL"
                                and record_level != norm_target_level
                            ):
                                continue

                            # Keyword search check
                            if norm_keyword:
                                full_record_text = "\n".join(
                                    t[1] for t in record_items
                                ).lower()
                                if norm_keyword not in full_record_text:
                                    continue

                            matched_records.append(record_items)
                            collected_line_count += len(record_items)
                            if collected_line_count >= max_lines:
                                break
                        else:
                            # Continuation line (traceback or wrapped message)
                            pending_continuation_lines.insert(0, (line_no, line))

                    if collected_line_count >= max_lines:
                        break

            # Handle remaining continuation lines at the start of file if any
            if pending_continuation_lines and collected_line_count < max_lines:
                matched_records.append(pending_continuation_lines)

        except Exception as e:
            logger.error(f"Error reading log file {file_path}: {e}")
            return [f"[Error reading log file: {e}]"]

        # Reverse records to restore chronological order (oldest to newest)
        matched_records.reverse()
        flattened_items: list[tuple[int, str]] = []
        for record in matched_records:
            flattened_items.extend(record)

        # Slice to max_lines if over limit
        if len(flattened_items) > max_lines:
            flattened_items = flattened_items[-max_lines:]

        return [f"{line_no:4d} | {line}" for line_no, line in flattened_items]

    @filter.llm_tool(name="query_system_logs")
    async def query_system_logs(
        self,
        event: AstrMessageEvent,
        keyword: str = "",
        level: str = "",
        lines: int = 50,
        target_line: int = 0,
        before_lines: int = 0,
        after_lines: int = 0,
    ) -> str:
        """查询 Bot 系统的运行日志。所有日志输出均附带行号（如 '105 | [INFO] ...'）。
        支持三种查询模式：
        1. 最新日志查询：默认模式，从末尾向前查询最新的若干行（正序返回）。
        2. 关键词与级别过滤：指定 keyword 或 level，检索相关日志。
        3. 行号精确定位：指定 target_line（大于0），直接查看该行号前后的上下文日志（通过 before_lines 和 after_lines 调整范围）。

        Args:
            keyword(string): 可选，日志检索关键词。
            level(string): 可选，日志级别筛选（DEBUG, INFO, WARNING, ERROR, CRITICAL）。
            lines(number): 可选，返回的日志行数上限，默认 50。
            target_line(number): 可选，目标行号。指定后进入精确定位模式，查询该行附近的上下文。
            before_lines(number): 可选，获取目标行之前的行数（target_line 模式下默认 10）。
            after_lines(number): 可选，获取目标行之后的行数（target_line 模式下默认 10）。
        """
        # Determine admin permissions
        is_admin = False
        if event is not None:
            if hasattr(event, "is_admin"):
                is_admin = bool(event.is_admin())
            elif getattr(event, "role", None) == "admin":
                is_admin = True

        # Parse admin-only levels from config
        raw_admin_levels = self.config.get("admin_only_levels", [])
        admin_only_levels = {
            self._normalize_level(str(lvl)) for lvl in raw_admin_levels if lvl
        }

        # Check permission if user explicitly queries a restricted level
        if level:
            norm_requested_level = self._normalize_level(level)
            if not is_admin and norm_requested_level in admin_only_levels:
                return f"权限不足：查看 {level.upper()} 级别日志需要管理员权限。"

        log_path = self._get_log_file_path()
        if not log_path.exists():
            return f"日志文件不存在：{log_path}"

        max_lines_limit = int(self.config.get("max_lines_limit", 100))

        # Mode A: Precise line range query by target_line
        if target_line > 0:
            total_lines = self._count_total_lines(log_path)
            if target_line > total_lines:
                return f"目标行号 {target_line} 超出日志总行数（当前文件总行数：{total_lines}）。"

            b_lines = int(before_lines) if before_lines > 0 else 10
            a_lines = int(after_lines) if after_lines > 0 else 10

            # Restrict total span to max_lines_limit
            if (b_lines + 1 + a_lines) > max_lines_limit:
                a_lines = max_lines_limit - b_lines - 1
                if a_lines < 0:
                    b_lines = max_lines_limit - 1
                    a_lines = 0

            start_line = max(1, target_line - b_lines)
            end_line = min(total_lines, target_line + a_lines)

            logs = self._read_line_range(
                file_path=log_path,
                start_line=start_line,
                end_line=end_line,
                admin_only_levels=admin_only_levels,
                is_admin=is_admin,
            )
            return "\n".join(logs) if logs else "指定行范围内无日志内容。"

        # Mode B: Reverse scan by latest / keyword / level
        effective_lines = min(max(int(lines or 50), 1), max_lines_limit)
        logs = self._read_logs_reverse(
            file_path=log_path,
            keyword=keyword,
            target_level=level,
            max_lines=effective_lines,
            admin_only_levels=admin_only_levels,
            is_admin=is_admin,
        )

        if not logs:
            return "未找到匹配的系统运行日志。"

        return "\n".join(logs)
