# arch.config

用同一个仓库维护 RedmiBook 和通用 Arch Linux 桌面。主环境是 Ly、Niri、Waybar、Wofi、WezTerm、Fish、Bennu、Babry、Hyprlock 和 Fcitx5 雾凇拼音。

## 在现有电脑上同步配置

在仓库根目录用普通用户执行。先看计划，再应用，最后检查。

```bash
./install.sh --config-only --dry-run
./install.sh --config-only
./install.sh --config-only --check
```

这条路径只部署桌面和 Neovim 的用户文件，不安装包、不启用系统服务、不自动写入桌面会话偏好。第一次切换到这套主题时，在 Niri 终端运行 `bash scripts/session.sh` 可同步 GTK 偏好、Bennu 默认文件管理器并重新部署 Rime。之后重新打开应用，必要时重新登录。

旧仓库若已跟踪 Fish 通用变量，在仓库根目录执行一次 `bash scripts/cleanup-index.sh`。它只将 `fish_variables` 的取消跟踪放入暂存区，保留原文件，不提交。新装机器跳过这一步。

## 重装后恢复

### 安装准备

先完成 Arch 基础系统安装，确保有网络、可用的普通用户和 sudo。分区、文件系统、引导、内核和固件由基础系统负责。安装器不操作磁盘、EFI、GRUB、Windows 分区或 Btrfs 子卷。

```bash
sudo pacman -Syu --needed git python
mkdir -p ~/codes
git clone --depth=1 https://github.com/Rotaxs/arch.config.git ~/codes/arch-config
cd ~/codes/arch-config
./install.sh
```

要求 Python 3.11 及以上版本。交互菜单回车选择默认桌面，也可按编号选装。保留克隆目录，用户配置会链接到这里。若仓库需要身份验证，请使用已有 Git 凭据或 SSH 地址。

### 按用途安装

下面每一行都是独立用法。建议先运行对应的 `--dry-run`。

```bash
# 桌面安装预览
./install.sh --desktop --setup-repos --dry-run

# 恢复日常桌面和 Ly 配色
./install.sh --desktop --setup-repos --ly-theme

# 桌面、C++、嵌入式、办公
./install.sh --modules desktop,development,embedded,office --setup-repos

# 已装好桌面，单独补充虚拟化和打印
./install.sh --modules virtualization,printing

# 全部 13 个模块，包含 Steam、AI 和办公套件
./install.sh --full --setup-repos --ly-theme
```

- `--setup-repos` 允许按需备份并追加缺少的源。雾凇、霞鹜文楷等来自 [archlinuxcn](https://www.archlinuxcn.org/archlinux-cn-repo-and-mirror/)，Steam 使用 multilib。仅缺少密钥环时单独安装。不会关闭签名检查。交互安装会询问，指定模块而未授权时会提示缺少的源。
- 软件包按软件源分组，用 `sudo pacman -Syu --needed` 安装缺项。已有 paru 或 yay 时直接用它处理 AUR，缺少时从 archlinuxcn 安装 paru。AUR 以普通用户构建，保留审阅和确认提示。Oh My Fish 及主题从 GitHub 获取。
- `--no-services` 跳过系统服务。默认启用选中模块的服务，留到下次开机启动。已有其他登录管理器时安装器会停止，避免抢占登录界面。[Ly](https://github.com/fairyglade/ly#systemd) 使用 tty2，若该终端显式启用了 getty，会一并取消其自启。保留 tty1。
- `--ly-theme` 仅合并 Ly 的背景、前景、边框和错误提示颜色，备份原配置。默认保留系统配色。
- `--dry-run` 只预览。用相同参数换成 `--check` 可检查缺项，已就绪返回 0，有差异或出错返回非零。配置文件检查覆盖链接、主题和 Niri 语法，不替代图形会话实测。

安装完重启，在 Ly 选择 **Niri**。首次正常安装桌面后，下次登录自动运行一次桌面偏好同步。WezTerm 默认启动 Fish，其他终端的登录 Shell 保持不变。Rime 保留原方案选择，新机器可按 F4 选择雾凇。

## 模块清单

| 参数 | 主要内容 | 启用的系统服务 |
| --- | --- | --- |
| `base` | 网络、Git、Python、基础命令和压缩工具 | NetworkManager |
| `desktop` | Niri、Waybar、Wofi、Ly、Mako、Hyprlock、Bennu、Babry、PipeWire、蓝牙 | bluetooth、ly@tty2 |
| `terminal` | WezTerm、Fish、Oh My Fish、Fastfetch、btop、Vim、Yazi | — |
| `fonts` | JetBrainsMono Nerd Font、Noto CJK、霞鹜文楷、图标字体 | — |
| `ime` | Fcitx5、Rime、朙月、雾凇及补丁 | 由桌面 XDG 自启动 |
| `development` | GCC、Clang、GDB、CMake、GLFW、Neovim、VS Code、JDK | — |
| `embedded` | ARM GCC、GDB、Newlib、OpenOCD | — |
| `office` | Chrome、Zen、WPS 中文版、QQ、微信、腾讯会议、LaTeX | — |
| `multimedia` | MPV、OBS、scrcpy 等 | — |
| `virtualization` | QEMU、KVM、libvirt、virt-manager | libvirtd |
| `printing` | CUPS、HPLIP | cups.service、cups.path |
| `ai` | llama.cpp、Vulkan 后端、模型下载工具 | — |
| `gaming` | Steam | — |

选 `desktop` 自动包含 `base`、`terminal`、`fonts`、`ime`。单选 `ime` 或 `terminal` 会带上字体。其他模块可独立选择。完整安装范围由上述清单决定，额外装过的软件见[取舍记录](docs/packages.md)。

## 换设备与修改桌面

- 默认根据 DMI 型号识别 REDMI Book Pro 16 2025，其他设备使用 `generic`。可以指定 `--host redmibook16` 或 `--host generic`。未识别的显卡驱动需按实际硬件准备。
- [hosts](hosts/) 内按设备管理屏幕、Waybar 布局和显卡包。RedmiBook 内屏为 2560×1600、120 Hz、1.5 倍缩放。外屏在左侧，双屏时外屏显示完整状态栏。单独使用外屏时回退到通用栏。
- [Niri 主配置](home/.config/niri/config.kdl) 分别引入输入、显示器、布局、颜色、启动项、窗口规则和[快捷键](home/.config/niri/binds.kdl)。按 Super+Shift+/ 查看快捷键。Super+T 打开终端，Super+E 打开 Bennu，Super+Space 启动应用，Super+Alt+W 选择壁纸。
- 壁纸放在 `~/Pictures/Wallpapers/`。Wofi 同时读取旧的 `~/Pictures/Wallpaper/`，不移动个人图片和视频。
- 颜色改 [colors.toml](themes/colors.toml)，字体、GTK、图标和光标改 [fonts.toml](themes/fonts.toml)。模板在 [themes/templates](themes/templates/)，生成后的配置随仓库保存。修改对应模板，避免直接编辑会被重新生成的文件。

```bash
python3 scripts/theme.py
python3 scripts/theme.py --check
./install.sh --config-only
```

主题覆盖 Niri、Waybar、Wofi、Mako、Hyprlock、WezTerm、GTK、Qt6ct、Fontconfig、Fcitx5 和可选的 Ly。修改 GTK 偏好后可重跑会话脚本，Ly 需再选 `--ly-theme`。Qt6ct 按当前用户目录生成绝对路径。Fcitx5 的候选框使用 Aozu，已有 Catppuccin 资源保留作备选。

## 备份与验证

安装器按 [links.toml](packages/links.toml) 逐个部署文件，保留未管理的文件和已正确指向本仓库的链接。冲突文件和旧链接先备份至 `~/.local/state/arch-config/<本次运行>/backup/`，同目录的 `install.log` 记录操作。失败时查看终端提示，处理问题后重跑同一命令。

详细恢复步骤、旧版迁移和隐私边界见[维护说明](docs/maintenance.md)。离线回归测试使用临时 HOME，不会安装系统包。

```bash
python3 -B tests/test_install.py -v
niri validate -c home/.config/niri/config.kdl
```
