# arch.config

个人 Arch Linux 配置。日常只维护要保留的文件和软件清单。以下命令在仓库根目录执行。

## 平时改什么

| 我想做什么 | 改哪里 |
| --- | --- |
| 改已有配置 | 普通配置直接改 [home/](home/)，有[主题模板](themes/templates/)的改模板。已链接的普通配置无需重新部署。 |
| 增删重装时需要的软件 | 装卸后运行 `./install.sh --sync`，只选想保留的变动。也可以直接编辑 [packages/](packages/) 下的清单。 |
| 新增配置文件 | 按家目录的相对路径放入 `home/`。仅在 [links.toml](packages/links.toml) 中没有匹配规则时补一条。 |
| 改配色、字体、圆角 | 编辑 [colors.toml](themes/colors.toml)、[fonts.toml](themes/fonts.toml) 或 [appearance.toml](themes/appearance.toml)，运行 `python3 scripts/theme.py`。 |
| 改显示器布局 | 编辑 [hosts/](hosts/) 下对应设备的 `monitors.kdl` 和状态栏配置。 |

**正常用 pacman 或 paru 装卸软件即可。** 清单决定下次要补装什么。删掉清单中的一行不会卸载本机软件，手动卸载后仍在清单里的包会在下次安装对应模块时补回。

```bash
./install.sh --list                 # 查看实际模块、软件、服务及清单位置
./install.sh --diff                 # 比较本机软件和清单，只读
./install.sh --sync                 # 选择差异、指定模块，核对后确认写入
./install.sh --sync --dry-run       # 走一遍选择流程，只预览
./install.sh --config-only --check  # 检查配置和主题，列出待部署项
```

新增链接时，先用 `./install.sh --config-only --dry-run` 预览，再运行 `./install.sh --config-only`。如果软件把软链接改写成普通文件，先把需要的修改合并回仓库。提交前用 `git status --short` 和 `git diff` 检查改动。

## Waybar 快捷启动和音乐站

硬件信息右侧的快捷启动胶囊依次放置终端、默认浏览器、Clash Verge 和文件管理器。音乐站单独显示在快捷启动胶囊右侧。终端使用 `$TERMINAL`，未设置时打开 WezTerm。文件管理器按系统默认设置打开主目录。

左键点击音符打开音乐站，右键播放或暂停，滚轮上下切歌。点击面板中的「打开 Folia」启动或唤起播放器。Folia 播放或暂停时，状态栏和鼠标快捷操作优先控制它。没有可用的 Folia 会话时，自动跟随其他 MPRIS 播放器。多个播放器同时在线时，可在面板内切换控制对象。封面、切歌和拖动进度取决于播放器提供的信息和控制能力。

拖动播放按钮下方的滑块可调节当前音源的播放流音量，点击喇叭可单独静音。切换音源时滑块随之切换，系统总音量保持不变。找不到播放流或无法唯一匹配时，滑块会暂时禁用。

播放时显示默认音频输出的六段频谱，暂停后停止采样。新装桌面默认带 Cava。已有桌面缺少 Cava 时可用 `parec` 和 `python-numpy`，也可运行 `sudo pacman -S --needed cava`。按两次 Mod+B 重启已打开的 Waybar。

## 开机登录界面

在仓库根目录以普通用户运行 `python3 scripts/login.py`。脚本会安装 SDDM 和 Qt 6 主题，先启用 SDDM，再取消 `ly@tty2.service` 的开机自启，保留 Ly 和当前桌面。重启后默认选中 Niri，输入密码按回车登录。底部可切换用户和会话。

| 操作 | 命令 |
| --- | --- |
| 只看切换计划 | `python3 scripts/login.py --dry-run` |
| 已安装 SDDM 时预览仓库主题 | `python3 scripts/login.py --preview` |
| 更新登录界面主题和背景 | `python3 scripts/login.py --theme` |
| 下次启动恢复 Ly | `python3 scripts/login.py --restore-ly` |

登录界面只使用安装时复制的模糊图，所有本机用户都可以看到。更换壁纸后可用 `--theme` 重新同步，未生成锁屏背景时使用深色底。若图形登录异常，按 Ctrl+Alt+F3 进入 TTY，登录后在仓库目录执行恢复命令并重启。

## niri 自动锁屏与省电

已有桌面可运行 `sudo pacman -S --needed swayidle`，再注销并重新登录 niri。新装桌面会自动包含该软件。

| 空闲时间 | 使用电池 | 接通电源 |
| --- | --- | --- |
| 3 分钟 | 调暗背光 | 保持原状 |
| 5 分钟 | 锁屏 | 保持原状 |
| 10 分钟 | 熄屏 | 锁屏 |
| 20 分钟 | 挂起 | 熄屏 |

[空闲脚本](home/.config/niri/scripts/swayidle.sh)在每个时间点检查供电状态，恢复操作后还原亮度。视频播放时会遵守应用的空闲抑制请求。演示、会议或播放器未请求保持亮屏时，点击 Waybar 电源键旁的眼睛图标，睁眼表示暂停自动锁屏和省电。结束后再次点击恢复。关闭或重启 Waybar 会退出演示模式，切换单双屏布局后请确认图标状态。手动锁屏和睡眠前锁屏始终可用。

## 重装后恢复

先装好可联网的 Arch 基础系统，准备有 sudo 权限的普通用户。安装器不处理分区和引导。安装 Git 和 Python 3.11+，将本仓库克隆到准备长期保留的位置，进入仓库后运行交互式安装器。

```bash
./install.sh
```

按菜单选择模块，回车使用默认桌面。可选模块按文件名排序，脚本中请用模块名。下面两行分别预览和安装默认桌面。

```bash
./install.sh --desktop --setup-repos --dry-run
./install.sh --desktop --setup-repos
```

`--setup-repos` 允许备份并按需追加软件源、安装相应密钥环。安装时可能执行系统升级。已有登录管理器想保留时，加 `--no-services` 跳过所有系统服务操作。首次常规桌面部署会在下次登录同步桌面偏好，`--config-only` 不触发该步骤。

更多选项见 `./install.sh --help`。新增模块、模板编辑、备份和恢复见[维护说明](docs/maintenance.md)。
