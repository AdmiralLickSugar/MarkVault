# MarkVault

个人软件包收藏馆 —— 自托管的软件包管理系统，可在 NAS / VPS / 本地 Docker 环境中运行。

## 功能

- **软件包上传与管理** — 支持 Windows / macOS / Linux / Android / iOS 全平台软件包
- **自动识别平台与分类** — 根据文件扩展名自动分类平台，根据应用名智能分类（开发工具、设计工具、游戏等）
- **智能信息刮削** — 自动从 Wikipedia / Wikidata 获取应用简介和官方图标
- **图标多级回退** — 网络图标 → 二进制提取（exe/apk/ipa 内嵌图标）→ 字母头像
- **版本管理** — 同一应用支持多平台、多版本上传，按平台标签页展示版本历史
- **版本号比较** — 自动识别最新版本（按语义版本号而非上传时间），Latest 徽章标记
- **批量上传** — 应用分组批量上传，带实时进度条
- **平台筛选** — 多平台应用可被任一平台标签检索到
- **用户系统** — 注册/登录，首位注册用户自动成为管理员
- **权限控制** — 管理员可管理用户下载权限
- **响应式 UI** — 适配桌面和移动端

## 快速开始

### Docker Compose（推荐）

```bash
git clone https://github.com/your-username/markvault.git
cd markvault
```

编辑 `docker-compose.yml`，修改 `SECRET_KEY` 为一个随机字符串：

```yaml
environment:
  - SECRET_KEY=your-random-secret-string
```

启动：

```bash
docker-compose up -d
```

访问 `http://localhost:8000`，注册第一个账号（自动成为管理员）。

### NAS 部署（群晖等）

1. 将项目上传至 NAS
2. 在 Docker 套件中使用 `docker-compose.yml` 启动
3. 将 `./data` 目录映射至 NAS 持久化存储路径

## 技术栈

- **后端:** Python 3.12 + FastAPI
- **数据库:** SQLite (SQLAlchemy ORM)
- **前端:** Jinja2 模板 + 原生 JavaScript
- **容器化:** Docker + Docker Compose
- **图标提取:** icoutils (wrestool) 用于 PE 文件图标解析
- **信息刮削:** Wikipedia API + Wikidata API + DuckDuckGo

## 项目结构

```
markvault/
├── app/
│   ├── main.py              # FastAPI 入口
│   ├── config.py            # 配置
│   ├── models.py            # ORM 模型
│   ├── auth.py              # 密码哈希
│   ├── database.py          # 数据库连接
│   ├── routes/
│   │   ├── app_routes.py    # 主路由（首页/详情/上传/下载/搜索）
│   │   ├── auth_routes.py   # 认证路由（登录/注册）
│   │   └── admin_routes.py  # 管理路由（应用/版本/用户管理）
│   ├── services/
│   │   ├── classifier.py    # 平台/分类识别
│   │   ├── scraper.py       # Wikipedia/Wikidata 刮削
│   │   └── icon_extractor.py # 二进制图标提取
│   ├── static/
│   │   ├── css/style.css    # 样式
│   │   ├── js/main.js       # 前端逻辑
│   │   └── icons/           # 平台 SVG 图标
│   └── templates/           # Jinja2 模板
│       ├── base.html        # 基础布局
│       ├── index.html       # 首页（卡片网格）
│       ├── detail.html      # 应用详情/版本历史
│       ├── upload.html      # 上传（单文件+批量）
│       ├── admin.html       # 应用管理
│       ├── admin_users.html # 用户管理
│       ├── login.html       # 登录
│       ├── register.html    # 注册
│       └── settings.html    # 个人设置
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
└── LICENSE
```

## License

MIT License
