# astrbot_plugin_seelog

AstrBot 的系统日志查询与分析 LLM 工具插件。

## 功能特性

* **单聚合 LLM 工具 (`query_system_logs`)**：专为大模型设计，让 Bot 具备自检系统运行状态、定位报错与追踪历史日志的能力。
* **高效逆序检索 + 正序返回**：基于文件末尾分块逆向检索，毫秒级读取最新日志，并保持最终输出的时间正序。
* **Traceback 智能关联**：自动识别多行 Python 异常堆栈，将其与关联的 `ERROR` 日志完整归并。
* **分级权限规划**：可在插件配置中指定需要管理员权限的日志级别（如仅管理员可查 `ERROR` / `CRITICAL`）。

## LLM 工具使用说明

工具注册名称为 `query_system_logs`，参数全部可选：

| 参数名 | 类型 | 说明 |
| :--- | :--- | :--- |
| `keyword` | string | 可选，检索关键词（例如插件名、异常名称、特定请求 ID 等） |
| `level` | string | 可选，筛选日志级别（`DEBUG`, `INFO`, `WARN`, `ERROR`, `CRITICAL`，留空不限制） |
| `lines` | number | 可选，最终返回的日志行数上限（默认 50） |

## 插件配置项 (`_conf_schema.json`)

在 AstrBot 管理面板的插件配置中可进行如下设置：

* **需管理员权限的日志级别 (`admin_only_levels`)**：默认为空 `[]`（对所有人开放）。可配置为 `["ERROR", "CRITICAL"]` 等。
* **单次返回最大行数上限 (`max_lines_limit`)**：默认 `100`，防止大模型单次获取过多行日志消耗过多 Token。
