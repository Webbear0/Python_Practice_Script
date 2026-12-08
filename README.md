#  Python_Practice_Script

本项目收录了学习 Python 全栈与运维开发期间编写的实战脚本与完整项目，涵盖数据库应用、网络爬虫、多媒体处理、桌面 GUI（Tkinter / PyQt6）、数据可视化、自动化运维、Web 应用（Flask + Nginx + Gunicorn）以及前后端分离移动端（uni-app）等多个领域。

所有 Python 代码均已在 **Python 3.12+** 环境下测试通过。

---

##  目录结构

```
Python_Practice_Script/
├── BiliBili_tool/              # B站数据工具集（7）
├── SQL/                        # 数据库应用（6）
│   ├── MySQL/                  #   pymysql
│   ├── SQLlite/                #   sqlite3
│   └── SQL Server/             #   pyodbc
├── Tool/                       # 实用工具箱（6）
│   ├── train_ticket_query.py
│   ├── weather_line_chart.py
│   ├── qrcode_generator.py
│   ├── word_cloud.py
│   ├── mc_server_query.py      #   Minecraft 服务器查询
│   └── extract_assets.py       #   Minecraft 跨版本素材提取
├── Server_Tool/                # 服务器运维工具与三端监控平台
│   ├── remote_command.py
│   ├── Process_and_System_Utilities.py
│   ├── remote_monitor.py
│   ├── ops_monitor/            #   自动化运维监控平台后端与 Web 门户
│   │   ├── db_helper.py        #     数据库模块（SQLite + MariaDB + SSH 工具）
│   │   ├── mail_alert.py       #     邮件告警模块
│   │   ├── collector.py        #     后台定时采集与告警总控
│   │   ├── app.py              #     Flask Web 看板 + RESTful API
│   │   ├── ops_monitor.conf    #     Nginx 反向代理与动静分离配置
│   │   ├── ops-collector.service
│   │   ├── ops-web.service
│   │   ├── static/echarts.min.js
│   │   └── templates/          #     portal.html（门户）与 index.html（看板）
│   ├── ops_uni-app/            #   掌上运维移动端 App（uni-app / Vue 3）
│   │   ├── pages/              #     login / index / detail / mine 四页
│   │   ├── utils/request.js    #     统一请求封装（Bearer Token / 401 拦截）
│   │   ├── pages.json          #     多页面路由与 tabBar 配置
│   │   └── manifest.json       #     应用打包配置
│   └── ops_desktop/            #   PyQt6 桌面运维控制台
│       ├── main.py             #     程序入口与暗黑 QSS / 页面切换
│       ├── api_client.py       #     QThread 异步请求与本地网关配置
│       ├── ui_login.py         #     登录与网关配置页面
│       ├── ui_dashboard.py     #     集群监控、QPainter 趋势图与安全重启
│       └── requirements.txt    #     桌面端独立精简依赖（PyQt6 + requests）
├── Web_Spider/                 # 网络爬虫（6）
├── music_tool/                 # 音乐处理工具（2）
├── Flask/                      # Web 应用（2）
│   ├── demo/                   #   Flask 入门示例
│   └── PythonMyAdmin/          #   迷你版 phpMyAdmin
├── requirements.txt            # 主仓库与服务端项目依赖
└── README.md
```

---

##  BiliBili_tool — B站数据工具集

| 脚本 | 功能说明 | 核心技术 |
|------|---------|---------|
| [`bilibili_cleaner.py`](BiliBili_tool/bilibili_cleaner.py) | B站历史评论 / 弹幕 / 通知批量清理工具，支持二维码扫码登录、第三方 API 深层检索、交互式撤回与 JSON 导出 | `requests` · `qrcode` · `curl_cffi` · `dataclasses` |
| [`bilibili_tools.py`](BiliBili_tool/bilibili_tools.py) | B站综合查询工具 —— BV 号查视频数据、UID 查用户资料并导出历史评论 | `requests` · B站 API · aicu.cc API |
| [`bilibili_user_range_search.py`](BiliBili_tool/bilibili_user_range_search.py) | UID 区间批量扫描有效用户并导出 Excel 表格 | `requests` · `xlwt` |
| [`bilibili_duration_chart.py`](BiliBili_tool/bilibili_duration_chart.py) | 抓取热门视频，统计时长区间分布并生成饼图 | `requests` · `matplotlib` |
| [`bilibili_publish_hours.py`](BiliBili_tool/bilibili_publish_hours.py) | 分析热门视频发布时段，生成 24h 柱状图 + 时段饼图双图表 | `requests` · `matplotlib` |
| [`bilibili_ranking_chart.py`](BiliBili_tool/bilibili_ranking_chart.py) | 查询 12 个分区排行榜，生成播放量水平柱状图 + 占比饼图 | `requests` · `matplotlib` |
| [`bilibili_hot_wordcloud.py`](BiliBili_tool/bilibili_hot_wordcloud.py) | 获取实时热搜词并生成热度权重词云图 | `requests` · `wordcloud` |

---

##  SQL — 数据库应用

### MySQL

| 脚本 | 功能说明 | 核心技术 |
|------|---------|---------|
| [`bank_os_mysql.py`](SQL/MySQL/bank_os_mysql.py) | 基于 MySQL 的控制台银行系统 —— 开户、销户、存取款、余额查询，自动建库建表，参数化防注入 | `pymysql` · MySQL |
| [`campus_network_mysql.py`](SQL/MySQL/campus_network_mysql.py) | 数字校园网络身份认证系统 —— 用户注册 / 登录校验，输入合法性前置判断 | `pymysql` · MySQL |

### SQL Server

| 脚本 | 功能说明 | 核心技术 |
|------|---------|---------|
| [`bank_os_sqlserver.py`](SQL/SQL%20Server/bank_os_sqlserver.py) | 基于 SQL Server 的高级银行系统 —— 引入事务回滚、T-SQL 存储过程，保障资金原子性 | `pyodbc` · SQL Server |
| [`campus_network_sqlserver.py`](SQL/SQL%20Server/campus_network_sqlserver.py) | 数字校园网络身份认证系统（SQL Server 版）—— 注册 / 登录校验，自动建库建表 | `pyodbc` · SQL Server |

### SQLite

| 脚本 | 功能说明 | 核心技术 |
|------|---------|---------|
| [`todo_list.py`](SQL/SQLlite/todo_list.py) | 本地待办事项清单 —— 增删改查、标记完成、清理已完成，零配置单文件数据库 | `sqlite3` · SQLite |
| [`sqlite3_demo.py`](SQL/SQLlite/sqlite3_demo.py) | SQLite 基础操作示例 —— 自动创建 `hosts.db` 与主机资产表，完成插入 / 查询 / 更新 / 按 ID 删除的完整 CRUD 流程，使用 `?` 占位符参数化 | `sqlite3` · SQL |

---

##  Tool — 实用工具箱

| 脚本 | 功能说明 | 核心技术 |
|------|---------|---------|
| [`train_ticket_query.py`](Tool/train_ticket_query.py) | 12306 火车票余票查询 —— 站名编码双向转换，PrettyTable 表格展示全席别余票 | `requests` · `prettytable` · `re` |
| [`weather_line_chart.py`](Tool/weather_line_chart.py) | 7 日气温趋势图 —— 调用 Open-Meteo API，绘制双色折线 + 温差区间填充 | `requests` · `matplotlib` |
| [`qrcode_generator.py`](Tool/qrcode_generator.py) | Tkinter 图形化二维码生成器 —— 即时预览与自动保存 PNG | `tkinter` · `qrcode` · `Pillow` |
| [`word_cloud.py`](Tool/word_cloud.py) | 中文人名词云图生成 —— jieba 词性标注提取人名，Tkinter 弹窗展示 | `jieba` · `wordcloud` · `tkinter` |
| [`mc_server_query.py`](Tool/mc_server_query.py) | Minecraft 服务器状态查询 + IP 地理位置追踪 —— 查询在线人数、版本、MOTD 与归属地 | `requests` |
| [`extract_assets.py`](Tool/extract_assets.py) | Minecraft 跨版本素材提取工具 —— 兼容 MC 1.7.x ~ 26.x+，自动扫描 `.jar` 与 `assets` 索引，支持 `--search` 免解压检索、`--pick`/`--pick-sound` 通配符直提与裁剪/着色/精灵表后处理、`--manifest` 清单批处理（实体拼合、UI 兼容、音效导出与 WAV 兜底）及 `--json` 自动化输出 | `Pillow` · `zipfile` · `wave` · `argparse` |

---

##  Server_Tool — 服务器运维工具

| 脚本 | 功能说明 | 核心技术 |
|------|---------|---------|
| [`remote_command.py`](Server_Tool/remote_command.py) | SSH 远程运维工具 —— 交互式命令执行 + SFTP 文件上传 / 下载 / 改名 | `paramiko` |
| [`Process_and_System_Utilities.py`](Server_Tool/Process_and_System_Utilities.py) | 进程和系统实用程序 —— 系统概览、进程排行（CPU / 内存）、模糊搜索进程、结束进程、实时资源监控 | `psutil` |
| [`remote_monitor.py`](Server_Tool/remote_monitor.py) | 多主机自动化巡检与服务自愈工具 —— 交互式维护主机清单（SQLite 持久化），SSH 远程采集 CPU / 内存 / 磁盘占用率，超过 90% 阈值时输出告警提示（仅终端打印，不发送邮件），检查 Web / 数据库等 systemd 服务并在停止时自动重启，输出巡检汇总报告 | `paramiko` · `psutil`（远端）· `sqlite3` |

---

##  Web_Spider — 网络爬虫

| 脚本 | 功能说明 | 核心技术 |
|------|---------|---------|
| [`Bing_wallpaper.py`](Web_Spider/Bing_wallpaper.py) | Bing 每日壁纸自动下载 —— 调用官方接口获取中国区高清壁纸 | `requests` |
| [`meituan.py`](Web_Spider/meituan.py) | 美团商户信息采集 —— 搜索结果 + 店铺详情穿透，导出 CSV | `requests` · `re` · `csv` |
| [`qianchengwuyou.py`](Web_Spider/qianchengwuyou.py) | 前程无忧招聘数据采集 —— 职位关键词检索，结构化 CSV 导出 | `requests` · `re` · `csv` |
| [`qidian_text.py`](Web_Spider/qidian_text.py) | 起点中文网小说章节下载 —— 目录解析 + 正文清洗 + 按章保存 | `requests` · `re` |
| [`qingtingfm.py`](Web_Spider/qingtingfm.py) | 蜻蜓 FM 音频下载 —— 逆向 HMAC-MD5 签名鉴权，批量下载 MP3 | `hmac` · `requests` |
| [`ximalaya.py`](Web_Spider/ximalaya.py) | 喜马拉雅专辑音频下载 —— 解析播放 API 获取真实音频流 | `requests` · `re` |

---

##  music_tool — 音乐处理工具

| 脚本 | 功能说明 | 核心技术 |
|------|---------|---------|
| [`lrc_editor.py`](music_tool/lrc_editor.py) | 多功能 LRC 歌词编辑器 —— 双语拆分、行顺序智能重排、时间轴偏移微调、音频元数据同步到 LRC 标签，支持交互式菜单与 CLI 子命令 | `mutagen` · `re` · `argparse` |
| [`music_manager.py`](music_tool/music_manager.py) | 音乐库自动化管理 —— 元数据归档整理、FLAC→MP3 批量转码（FFmpeg）、封面重命名、文件规范化 | `mutagen` · `subprocess` · `pathlib` |

---

##  Flask — Web 应用

| 项目 | 功能说明 | 核心技术 |
|------|---------|---------|
| [`demo`](Flask/demo/app.py) | Flask 最小可运行示例 —— 单路由渲染模板，配合 `static/` 与 `templates/` 目录结构演示静态资源与 Jinja2 模板加载 | `flask` · `Jinja2` |
| [`PythonMyAdmin`](Flask/PythonMyAdmin/app.py) | 迷你版 phpMyAdmin —— 网页登录 MySQL / MariaDB，新建数据库和数据表（逐行定义字段，必须有主键），分页浏览表数据，按主键增删改（支持联合主键），无主键表给出警告并禁止编辑和删除 | `flask` · `pymysql` · `Jinja2` |

**PythonMyAdmin 的内网安全措施**：值参数化 + 库名/表名白名单校验防 SQL 注入；数据库密码只存服务端内存；CSRF 令牌；CSP 禁止内联脚本；空闲 30 分钟自动退出；登录失败 5 次锁定 5 分钟；关闭 debug，默认只监听本机。

> 仅建议在本机或内网使用。需要让内网其他机器访问时，启动前设置环境变量 `PMA_HOST=0.0.0.0`。

---

##  ops_monitor — 自动化运维监控平台

轻量级多主机定时巡检、服务自愈与三端统一监控后端。通过 SSH 远程采集被监控主机的 CPU / 内存 / 磁盘占用率，自动检测并重启异常服务，监控数据持久化至 MariaDB；配置邮箱后可推送告警邮件；Flask 提供门户主页、pyecharts 可视化看板以及带 Token 鉴权的 RESTful API，并支持 Nginx + Gunicorn + Systemd 生产级部署。

| 文件 | 功能说明 | 核心技术 |
|------|---------|---------:|
| [`db_helper.py`](Server_Tool/ops_monitor/db_helper.py) | 数据库与远程操作模块 —— SQLite 本地配置管理（主机/数据库增删查）+ PyMySQL 远程 MariaDB 入库（建库建表、写入状态、按主机/全局查询历史、定期清理）+ Paramiko SSH 命令封装 | `sqlite3` · `pymysql` · `paramiko` |
| [`mail_alert.py`](Server_Tool/ops_monitor/mail_alert.py) | 邮件告警模块 —— SMTP SSL（465 端口）发送告警邮件，未配置或发送失败时仅打印提示，不中断采集循环 | `smtplib` |
| [`collector.py`](Server_Tool/ops_monitor/collector.py) | 后台定时采集与告警总控 —— 首次运行引导配置，30 秒间隔遍历所有主机，SSH 远程调用 psutil 采集指标，服务异常自动重启，超阈值（80%）触发带冷却期的邮件告警 | `paramiko` · `psutil`（远端） |
| [`app.py`](Server_Tool/ops_monitor/app.py) | Flask Web 服务与 API 接口（0.0.0.0:8000）—— `/` 统一导航门户、`/ops` pyecharts 监控看板、`flask-cors` 跨域、`itsdangerous` 24h Token 鉴权、`/api/login`、`/api/status`、`/api/history/<ip>`、`/api/restart` | `flask` · `flask-cors` · `pyecharts` · `itsdangerous` |
| [`ops_monitor.conf`](Server_Tool/ops_monitor/ops_monitor.conf) | Nginx 虚拟主机配置 —— 主域名动静分离与反向代理（`www.test.com`），以及博客（`blog.test.com`）、论坛（`bbs.test.com`）跨节点反向代理 | `Nginx` |
| [`ops-collector.service`](Server_Tool/ops_monitor/ops-collector.service) / [`ops-web.service`](Server_Tool/ops_monitor/ops-web.service) | Systemd 进程守护单元文件 —— 分别管理 `collector.py` 后台巡检与 `gunicorn -w 4 -b 127.0.0.1:8000 app:app` 服务进程 | `Systemd` · `gunicorn` |

**运行前提**：被监控主机均为 Ubuntu，已安装 `python3-psutil`；其中一台作为 MariaDB 数据库服务端存储监控数据。

---

##  ops_uni-app — 掌上运维移动端 App

基于 **uni-app (Vue 3)** 构建的前后端分离移动应用，通过 `ops_monitor` 网关提供集群实时监控、单机近 20 次历史趋势与远程服务安全重启功能（使用 HBuilderX 运行调试与云打包）。

| 文件 | 功能说明 | 核心技术 |
|------|---------|---------|
| [`pages/login/login.vue`](Server_Tool/ops_uni-app/pages/login/login.vue) | 管理员登录与网关配置页 —— 自动补全协议头并持久化网关地址、Token 与用户名 | `Vue 3` · `uni.request` |
| [`pages/index/index.vue`](Server_Tool/ops_uni-app/pages/index/index.vue) | 集群监控首页（Tab 1）—— 登录态守卫、节点摘要统计、进度条（>80% 标红）、下拉刷新、跳转单机详情 | `uni-app` |
| [`pages/detail/detail.vue`](Server_Tool/ops_uni-app/pages/detail/detail.vue) | 单机详情页 —— 纯 CSS 柱状图展示近 20 次 CPU / 内存 / 磁盘趋势（含 80% 警戒线）及服务安全重启 | `uni-app` · CSS 柱状图 |
| [`pages/mine/mine.vue`](Server_Tool/ops_uni-app/pages/mine/mine.vue) | 个人与设置页（Tab 2）—— 展示当前登录账号与网关，支持修改网关、清除本地缓存与安全退出 | `uni-app` |
| [`utils/request.js`](Server_Tool/ops_uni-app/utils/request.js) | 统一网络请求封装 —— 自动注入网关与 `Authorization: Bearer <token>` 请求头，统一拦截 401 跳转登录页 | `Promise` · `uni.request` |
| [`pages.json`](Server_Tool/ops_uni-app/pages.json) / [`manifest.json`](Server_Tool/ops_uni-app/manifest.json) | 路由与打包配置 —— 注册四页路由及底部 `tabBar`，开启 Android 明文 HTTP 请求配置（`usesCleartextTraffic`） | `uni-app` |

---

##  ops_desktop — PyQt6 桌面运维控制台

基于 **PyQt6 + Requests** 开发的跨平台 PC 桌面运维客户端，完全复用 `ops_monitor` 后端 API（不修改服务端代码），支持通过 PyInstaller 打包为独立桌面可执行程序。

| 文件 | 功能说明 | 核心技术 |
|------|---------|---------|
| [`main.py`](Server_Tool/ops_desktop/main.py) | 程序主入口 —— 初始化 `QApplication` 与暗黑 QSS 主题，通过 `QStackedWidget` 切换登录页与控制台，管理 30 秒 `QTimer` 自动轮询 | `PyQt6` · `QSS` |
| [`api_client.py`](Server_Tool/ops_desktop/api_client.py) | 异步网络与本地配置 —— `ApiWorker(QThread)` 信号回调防界面阻塞，自动注入 `Bearer Token`，将网关地址持久化至 `~/.ops_desktop.json` | `QThread` · `requests` |
| [`ui_login.py`](Server_Tool/ops_desktop/ui_login.py) | 管理员登录视图 —— 自动回填与规范化网关地址、密码掩码输入、请求中防连点、登录后发射凭据信号 | `PyQt6` |
| [`ui_dashboard.py`](Server_Tool/ops_desktop/ui_dashboard.py) | 监控主面板 —— 节点汇总统计与卡片列表（>80% 进度条变红）、`QPainter` 自绘近 20 次趋势柱状图（含 80% 警戒线）、401 防重拦截与二次确认重启 | `PyQt6` · `QPainter` |
| [`requirements.txt`](Server_Tool/ops_desktop/requirements.txt) | 桌面端独立精简依赖清单 —— 仅包含 `PyQt6` 与 `requests`，避免打包引入主仓库重型库 | `pip` |

---

##  快速开始

### 环境要求

- Python **3.12+**
- 部分脚本需要额外服务：MySQL（`bank_os_mysql.py` / `campus_network_mysql.py`）、SQL Server（`bank_os_sqlserver.py` / `campus_network_sqlserver.py`）、MySQL 或 MariaDB（`PythonMyAdmin`）、FFmpeg（`music_manager.py`）
- `Server_Tool/remote_monitor.py` 要求远端 Linux 主机安装 `python3-psutil`，并允许通过 `sudo systemctl` 重启被监控服务
- `ops_monitor` 项目要求：远端 Ubuntu 主机安装 `python3-psutil`，一台 MariaDB 服务端（3306 端口），控制端安装根 `requirements.txt` 中的 `paramiko` / `pymysql` / `flask` / `flask-cors` / `pyecharts` / `gunicorn`
- `ops_uni-app` 需使用 **HBuilderX** 打开项目运行调试或云打包
- `ops_desktop` 建议在独立纯净虚拟环境中安装 `Server_Tool/ops_desktop/requirements.txt` 运行及打包
- `Tool/extract_assets.py` 需本地存在 Minecraft 客户端 `.jar` 与 `assets` 资源目录（默认扫描工作区与 `%APPDATA%/.minecraft`，也可用 `--jar` / `--scan-dir` / `--assets-dir` 指定）；当前仓库未随附 `Tool/manifests/` 预设清单，建议配合 `--search`、`--pick` / `--pick-sound` 或通过 `--manifest <JSON路径>` 使用
- `SQL/SQLlite/todo_list.py` 与 `SQL/SQLlite/sqlite3_demo.py` 使用内置 `sqlite3`，无需安装任何数据库服务

### 安装依赖

```bash
# 1. 主仓库及服务端 / 爬虫 / 练习脚本依赖
pip install -r requirements.txt

# 2. 桌面端 ops_desktop 独立虚拟环境（推荐与大仓库隔离，便于 PyInstaller 瘦身打包）
cd Server_Tool/ops_desktop
python -m venv .venv_pack
pip install -r requirements.txt
```

### 运行示例

```bash
# 下载 Bing 每日壁纸
python Web_Spider/Bing_wallpaper.py

# 查询火车票余票
python Tool/train_ticket_query.py

# 扫描本地 Minecraft 版本并按需检索 / 提取素材
python Tool/extract_assets.py --list
python Tool/extract_assets.py --version 1.21.11 --search "item:*sword*" --json

# 生成 7 日气温趋势图
python Tool/weather_line_chart.py

# 启动 LRC 歌词编辑器
python music_tool/lrc_editor.py

# 运行 SQLite 待办清单
python SQL/SQLlite/todo_list.py

# 启动多主机巡检工具
python Server_Tool/remote_monitor.py

# 启动 Flask 入门示例（访问 http://127.0.0.1:5000）
python Flask/demo/app.py

# 启动 PythonMyAdmin（访问 http://127.0.0.1:5000，在网页上填写数据库连接信息）
python Flask/PythonMyAdmin/app.py

# 启动运维监控平台 (首次运行会引导配置, 之后每 30 秒自动巡检)
python Server_Tool/ops_monitor/collector.py

# 启动监控看板与 API（开发环境访问 http://127.0.0.1:8000/ops，生产环境推荐使用 Gunicorn + Nginx）
python Server_Tool/ops_monitor/app.py

# 启动 PyQt6 桌面运维控制台（需在已安装 PyQt6 与 requests 的环境中运行）
python Server_Tool/ops_desktop/main.py
```

> `Flask/demo`、`Flask/PythonMyAdmin` 都使用 5000 端口，不能同时运行；`Server_Tool/ops_monitor/app.py` 使用 8000 端口，可与前两者并行。

---

##  依赖一览

| 类别 | 依赖包 |
|------|--------|
| 数据库 | `pymysql` · `pyodbc` · `sqlite3`（Python 内置，无需安装） |
| 网络请求 | `requests` |
| 数据展示 | `prettytable` · `xlwt` |
| 多媒体 | `mutagen` |
| 桌面 GUI / 图像 | `qrcode` · `Pillow`（亦用于 MC 素材后处理） · `PyQt6`（独立列于 `Server_Tool/ops_desktop/requirements.txt`） |
| 数据可视化 | `matplotlib` · `jieba` · `wordcloud` · `pyecharts` |
| 系统运维 | `paramiko` · `psutil` |
| Web 框架与部署 | `flask` · `flask-cors` · `itsdangerous`（随 Flask 安装） · `gunicorn` |
| 可选 | `curl_cffi`（B站反爬降级备选） |

---

##  License

本项目仅供学习交流使用。
