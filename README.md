# astrbot_plugin_seelog

AstrBot 的系统日志查询与分析 LLM 工具插件。

## 功能特性

* **单聚合 LLM 工具 (`query_system_logs`)**：专为大模型设计，支持系统状态自检、报错排查与历史追踪。
* **绝对行号前缀输出**：所有日志输出均带绝对行号（如 `1024 | [INFO] ...`），为大模型提供精准的定位锚点。
* **双模式无缝切换**：
  * **流式检索模式**（默认）：高效逆序分块扫描最新日志，支持关键词（`keyword`）与日志级别（`level`）过滤，并保持时间正序返回。
  * **行号精准定位模式**（`target_line > 0`）：直接跳转到目标行号，结合 `before_lines` 与 `after_lines` 调取前后上下文。
* **Traceback 智能关联**：自动识别多行 Python 异常堆栈，将其与关联的 `ERROR` 日志完整归并。
* **分级权限规划**：可在插件配置中指定需要管理员权限的日志级别（如仅管理员可查 `ERROR` / `CRITICAL`）。

## LLM 工具使用说明

工具注册名称为 `query_system_logs`，参数全部可选：

| 参数名 | 类型 | 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `keyword` | string | `""` | 可选，检索关键词（例如插件名、异常名称、特定请求 ID 等） |
| `level` | string | `""` | 可选，筛选日志级别（`DEBUG`, `INFO`, `WARN`, `ERROR`, `CRITICAL`，留空不限制） |
| `lines` | number | `50` | 可选，最新日志返回的行数上限 |
| `target_line` | number | `0` | 可选，目标行号。指定后进入精确定位模式，查询该行附近的上下文 |
| `before_lines` | number | `0` | 可选，获取目标行之前的行数（`target_line` 模式下默认 10） |
| `after_lines` | number | `0` | 可选，获取目标行之后的行数（`target_line` 模式下默认 10） |

## 插件配置项 (`_conf_schema.json`)

在 AstrBot 管理面板的插件配置中可进行如下设置：

* **需管理员权限的日志级别 (`admin_only_levels`)**：默认为空 `[]`（对所有人开放）。提供 `DEBUG`、`INFO`、`WARNING`、`ERROR`、`CRITICAL` 等可选枚举项。
* **单次返回最大行数上限 (`max_lines_limit`)**：默认 `100`，防止大模型单次获取过多行日志消耗过多 Token。
