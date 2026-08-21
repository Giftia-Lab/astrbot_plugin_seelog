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
    "1.0.0",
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

    def _read_logs_reverse(
        self,
        file_path: Path,
        keyword: str = "",
        target_level: str = "",
        max_lines: int = 50,
        admin_only_levels: set[str] | None = None,
        is_admin: bool = False,
    ) -> list[str]:
        """Read log file backwards and return matched lines in chronological order.

        Args:
            file_path: Target log file path.
            keyword: Optional search keyword.
            target_level: Optional target log level.
            max_lines: Maximum number of output lines.
            admin_only_levels: Set of log levels requiring admin permissions.
            is_admin: Whether the current requester is an administrator.

        Returns:
            List of log lines in chronological order.
        """
        if not file_path.exists() or not file_path.is_file():
            return []

        admin_levels = admin_only_levels or set()
        norm_target_level = self._normalize_level(target_level) if target_level else ""
        norm_keyword = keyword.strip().lower()

        matched_records: list[list[str]] = []
        pending_continuation_lines: list[str] = []
        collected_line_count = 0
        chunk_size = 16384

        try:
            with file_path.open("rb") as f:
                f.seek(0, 2)
                position = f.tell()
                remainder = b""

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
                        if not line and not pending_continuation_lines:
                            continue

                        if _LOG_HEADER_PATTERN.match(line):
                            # Completed a full log record
                            record_lines = [line, *pending_continuation_lines]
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
                                full_record_text = "\n".join(record_lines).lower()
                                if norm_keyword not in full_record_text:
                                    continue

                            matched_records.append(record_lines)
                            collected_line_count += len(record_lines)
                            if collected_line_count >= max_lines:
                                break
                        else:
                            # Continuation line (traceback or wrapped message)
                            pending_continuation_lines.insert(0, line)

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
        result_lines: list[str] = []
        for record in matched_records:
            result_lines.extend(record)

        # Slice to max_lines if over limit
        if len(result_lines) > max_lines:
            result_lines = result_lines[-max_lines:]

        return result_lines

    @filter.llm_tool(name="query_system_logs")
    async def query_system_logs(
        self,
        event: AstrMessageEvent,
        keyword: str = "",
        level: str = "",
        lines: int = 50,
    ) -> str:
        """查询 Bot 系统的运行日志。从最新日志向前检索，并按时间正序返回。

        Args:
            keyword(string): 可选，日志检索关键词，用于过滤包含特定内容的日志（如插件名、错误提示等）。
            level(string): 可选，日志级别筛选，如 DEBUG, INFO, WARNING, ERROR, CRITICAL。为空表示不筛选。
            lines(number): 可选，最终返回的日志行数上限，默认 50。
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

        # Validate and bound lines parameter
        max_lines_limit = int(self.config.get("max_lines_limit", 100))
        effective_lines = min(max(int(lines or 50), 1), max_lines_limit)

        log_path = self._get_log_file_path()
        if not log_path.exists():
            return f"日志文件不存在：{log_path}"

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
