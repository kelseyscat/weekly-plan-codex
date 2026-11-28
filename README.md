# 八宫格计划 · Weekly Plan for Codex

个人自用的本地 Codex 插件：绿色手帐八宫格、每日时间表、自由贴纸、心情、量化周目标和对话操作。

整套配色（背景、目标卡片、按钮、进度条、胶带及每日页面）按本机当前日期自动换季（北半球月份：3–5 月春、6–8 月夏、9–11 月秋、12–2 月冬）；切换查看其他周不会改变当前季节。跨月时或窗口重新聚焦时会自动更新。

现有网页版迁移而来；本项目不修改原网站，也不包含个人计划记录、凭据或网站发布身份。

## 效果预览

以下截图使用示例数据，展示周计划与每日计划的实际界面。

### 八宫格周计划

一屏查看本周目标、每日安排、心情贴纸与量化进度。

![八宫格周计划：周目标进度、七天安排与心情贴纸](docs/screenshots/weekly-plan.png)

### 每日计划

待办事项与分时段日程联动，集中记录注意事项、今日目标和日志。

![每日计划：待办清单、今日时间表、目标与日志](docs/screenshots/daily-plan.png)

## 使用

需要 Python 3.9+、Codex 桌面端/CLI。运行不需要 npm、第三方 Python 包或额外 OpenAI API Key。

```sh
codex plugin marketplace add /绝对路径/weekly-plan-codex
codex plugin add weekly-plan@weekly-plan-local
```

重新启动 Codex 或打开能加载新插件的新会话，启用“八宫格计划”。可以说：

- “打开我的八宫格计划。”
- “本周读完这本书，总共 10 章。”
- “今天安排读第二章，关联这周的阅读目标。”
- “今天实际读了两章，更新进度。”
- “给这周每天安排八段锦。”（当前周批量添加，不是跨周自动重复）
- “看看本周还有什么没完成，帮我写小结。”

可视界面由本机服务提供，在浏览器中打开，不宣称原生嵌入 Codex 插件面板。

也可手动启动：

```sh
python3 plugins/weekly-plan/server/main.py web
```

打开 <http://127.0.0.1:8768>。关闭这个前台命令会停止服务；插件 `open_plan` 可按需重新启动后台服务。双击根目录 `启动八宫格.command` 也可启动并打开界面。服务不设置开机自启。

## 数据位置与旧数据迁移

默认 macOS 数据库：`~/Library/Application Support/WeeklyPlan/planner.sqlite3`。

网页和 MCP 工具使用同一份 SQLite 数据，网页空闲时约每 2 秒读取对话更新；编辑输入框或对话框时暂缓刷新。数据库不在 Git 仓库内，不会上传 GitHub。修改前保留最近约 100 个文档版本供人工恢复；仍建议定期使用界面的“导出备份”。

可设置 `WEEKLY_PLAN_DB`，或在命令行用 `--db /绝对路径/测试.sqlite3`，隔离测试数据。网页服务与 MCP 必须指向同一数据库才会同步。

迁移已有记录：在原网站点击“导出备份”，再到本地页面点击“导入备份”。导入合并周数据，相同周会由备份替换，操作前请导出本地记录。不会自动读取浏览器的 localStorage。

并发写入使用 revision 检查；发现网页草稿落后于数据库时停止保存并提示导出草稿后刷新，避免覆盖对话修改。网络/服务故障也暂停保存，请勿把未保存草稿当成已写入数据库。

## 对话工具

`read_week`、`storage_info`、`open_plan`、`add_goal`、`add_task`、`complete_task`、`complete_goal`、`record_mood`、`write_summary`、`set_schedule`。

关联目标的每日任务完成时填写本次实际量；重复修改替换旧值，不重复累加。手动完成周目标独立于每日记录，取消手动完成后恢复按实际量计算。取消时间安排只移除时间，不删除任务。任务展示优先未完成，列表超出卡片高度时在框内滚动。

无需模型的调用方式（用于调试）：

```sh
python3 plugins/weekly-plan/server/main.py call --tool read_week --args '{"date":"2026-11-28"}'
```

## 开发验证

```sh
python3 -m unittest discover -s tests -v
node --check plugins/weekly-plan/web/app.js # 只用于 JS 语法检查，运行不需要 Node
```

测试覆盖实际量替换/取消、手动完成恢复、取消时间安排保留任务、无效备份保护、旧版本写入冲突、HTTP 来源校验，以及 MCP 写入到网页 API 的共享数据库工作流。

本地服务只监听 `127.0.0.1`；校验 Host/Origin 和写入专用请求头，不启用跨域访问。不是云端同步或多用户服务。

插件格式依据 [OpenAI 插件文档](https://developers.openai.com/plugins/build/plugins)；本地 MCP 使用 [stdio 配置](https://developers.openai.com/plugins/deploy/desktop-only)。这里只配置个人本地安装，没有向公共插件目录提交。
