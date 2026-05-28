import os

PLATFORM_MAP = {
    ".exe": "Windows",
    ".msi": "Windows",
    ".bat": "Windows",
    ".cmd": "Windows",
    ".dmg": "macOS",
    ".pkg": "macOS",
    ".app": "macOS",
    ".apk": "Android",
    ".aab": "Android",
    ".ipa": "iOS",
    ".deb": "Linux",
    ".rpm": "Linux",
    ".appimage": "Linux",
    ".flatpak": "Linux",
    ".snap": "Linux",
}

CATEGORY_KEYWORDS = {
    "开发工具": [
        "ide", "editor", "code", "studio", "开发", "编程", "python", "java",
        "git", "docker", "vscode", "intellij", "pycharm", "visual studio",
        "sublime", "notepad++", "android studio", "xcode", "terminal",
        "postman", "insomnia", "dbeaver", "datagrip",
    ],
    "设计工具": [
        "design", "photoshop", "illustrator", "设计", "画图", "sketch",
        "figma", "blender", "cad", "autocad", "gimp", "inkscape",
        "affinity", "pixelmator", "lightroom", "premiere", "after effects",
    ],
    "系统工具": [
        "cleaner", "system", "系统", "清理", "优化", "驱动", "driver",
        "antivirus", "防火墙", "disk", "磁盘", "partition", "backup",
        "备份", "还原", "registry", "注册表", "task manager", "监控",
        "hardware", "硬件", "cpu", "gpu",
    ],
    "游戏": [
        "game", "游戏", "steam", "epic", "minecraft", "原神", "genshin",
        "league of legends", "lol", "valorant", "csgo", "dota", "pubg",
    ],
    "办公效率": [
        "office", "办公", "word", "excel", "ppt", "pdf", "note", "笔记",
        "notion", "obsidian", "todo", "calendar", "日历", "邮件", "mail",
        "wps", "evernote", "onenote", "outlook", "thunderbird",
        "思维导图", "mindmap", "xmind",
    ],
    "影音播放": [
        "player", "播放器", "music", "video", "vlc", "potplayer", "音频",
        "视频", "mp3", "mp4", "media", "film", "movie", "spotify",
        "foobar", "aimp", "qq音乐", "网易云", "kodi", "plex", "jellyfin",
    ],
    "网络工具": [
        "browser", "浏览器", "download", "下载", "vpn", "proxy", "网络",
        "ftp", "ssh", "chrome", "firefox", "edge", "idm", "aria2",
        "transmission", "qbit", "utorrent", "wireshark", "putty",
        "mobaxterm", "xshell", "nat", "穿透", "frp", "zerotier",
    ],
    "安全工具": [
        "security", "安全", "firewall", "password", "密码", "加密",
        "encrypt", "malware", "病毒", "杀毒", "bitlocker", "veracrypt",
        "keepass", "bitwarden", "1password", "lastpass",
    ],
    "教育学习": [
        "learn", "学习", "教育", "course", "tutorial", "language",
        "翻译", "translate", "dictionary", "词典", "anki", "duolingo",
        "打字", "typing", "math", "数学",
    ],
}


def classify_platform(filename: str) -> str:
    name_lower = filename.lower()
    if name_lower.endswith(".tar.gz"):
        return "跨平台"
    if name_lower.endswith(".tar.xz"):
        return "跨平台"
    if name_lower.endswith(".tgz"):
        return "跨平台"
    ext = os.path.splitext(filename)[1].lower()
    return PLATFORM_MAP.get(ext, "其他")


def classify_category(app_name: str) -> str:
    name_lower = app_name.lower()
    for category, keywords in CATEGORY_KEYWORDS.items():
        for kw in keywords:
            if kw in name_lower:
                return category
    return "其他"
