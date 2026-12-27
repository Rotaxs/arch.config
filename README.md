# arch.config

## 软件一览

- 窗口管理器: [niri](https://github.com/niri-wm/niri)
- 终端: [alacritty](https://github.com/alacritty/alacritty), [foot](https://codeberg.org/dnkl/foot)
- 应用启动器: [fuzzel](https://codeberg.org/dnkl/fuzzel)
- shell: [zsh](https://www.zsh.org/), [ohmyzsh](https://github.com/ohmyzsh/ohmyzsh)
- 文件编辑器: [neovim](https://github.com/neovim/neovim), [vscode](https://code.visualstudio.com/)
- 文件管理器: [yazi](https://github.com/sxyazi/yazi), [nautilus](https://github.com/GNOME/nautilus)
- 资源监视器: [btop](https://github.com/aristocratos/btop)
- 壁纸: [awww](https://codeberg.org/LGFae/awww), [mpvpaper](https://github.com/GhostNaN/mpvpaper)
- 浏览器: [Zen Browser](https://zen-browser.app/)
- 图片查看器: [imv](https://github.com/exec64/imv)
- 视频播放器: [mpv](https://mpv.io/)
- Markdown: [glow](https://github.com/charmbracelet/glow), [obsidian](https://obsidian.md/)

## 基本软件安装

### 网络管理

这里使用 `networkmanager`（显然这个必须在 live 环境内装好）

```bash
pacstrap -K /mnt networkmanager
```

### 电源管理

```bash
sudo pacman -S tlp swayidle swaylock-effects upower
paru -S wlogout

sudo systemctl enable --now tlp.service
```

- `tlp`: 电源调优，负责 CPU 调频、磁盘/USB 节能、电池充放电阈值管理等
- `swayidle`: 空闲时间监听，监听鼠标/键盘输入，超时自动触发熄屏
- `swaylock`: 提供 Wayland 下的图形锁屏界面
- `upower`: 状态查询接口
- `wlogout`: 提供登出菜单

### 音频管理

```bash
sudo pacman -S alsa-utils sof-firmware pipewire pipewire-alsa pipewire-pulse pipewire-jack wireplumber wiremix

systemctl --user enable --now pipewire pipewire-pulse wireplumber
```

- `alsa-utils`: 提供驱动工具与排查命令
- `sof-firmware`: 加载声卡
- `pipewire` + `wireplumber`: 声音引擎与设备自动路由，分别提供 CLI 工具 `pactl` 和 `wpctl`
- `pipewire-alsa`, `pipewire-pulse`, `pipewire-jack`: 保证应用能够发声
- `wiremix`: TUI 音频管理工具

### 蓝牙管理

```bash
sudo pacman -S bluez bluez-utils bluetui

sudo systemctl enable --now bluetooth
```

- `bluez`: 提供蓝牙功能的底层服务
- `bluez-utils`: 基于 `bluez` 的工具集，提供 CLI 工具 `bluetoothctl`
- `bluetui`: TUI 蓝牙管理工具

### 屏幕亮度管理

```bash
sudo pacman -S brightnessctl
```

`brightnessctl`: 提供调节屏幕亮度的 CLI 工具

### 通知管理

```bash
sudo pacman -S libnotify mako
```

- `libnotify`: 提供 CLI 工具 `notify-send` 负责发送通知
- `mako`: Wayland 环境下的通知程序

### 权限认证代理

```bash
sudo pacman -S polkit-gnome
```

当普通用户需要管理员权限操作时，负责在屏幕上弹出密码输入框进行身份校验

### 桌面门户后端

```bash
sudo pacman -S xdg-desktop-portal-gnome xdg-desktop-portal-gtk
```

`xdg-desktop-portal` 提供应用调用原生桌面资源的接口，而 `xdg-desktop-portal-gnome/gtk` 是具体的图形后端实现

### 快照

```bash
sudo pacman -S timeshift grub-btrfs inotify-tools

sudo systemctl enable --now grub-btrfsd.service
```

- `timeshift`: 快照创建与管理工具
- `grub-btrfs`: 使 Grub 引导界面能够显示快照
- `inotify-tool`: 为 `grub-btrfs` 提供监听能力，只要有快照产生，就刷新 Grub 菜单

### 字体

```bash
sudo pacman -S noto-fonts-cjk noto-fonts-emoji ttf-firacode-nerd
```

- `noto-fonts-cjk`: 提供基本的中文字体和英文字体，如果有其他语言的需求可以装 `noto-fonts` 和 `noto-fonts-extra`
- `ttf-firacode-nerd`: 提供 `nerd` 字体和 `mono` 字体，适合终端显示图标和日常写代码

### 输入法

```bash
sudo pacman -S fcitx5-im fcitx5-chinese-addons fcitx5-rime
```

- `fcitx5-im`: 提供 Fcitx5 本体、配置工具和输入模块
- `fcitx5-chinese-addons`: 提供中文输入法
- `fcitx5-rime`: 使用朙月拼音，可追加[雾凇拼音](https://github.com/iDvel/rime-ice)

在 Niri 桌面会话中，从仓库根目录运行以下命令。Fcitx5 由 XDG 自启动服务启动。

```bash
bash scripts/setup-fcitx5.sh
```

脚本会暂存输入法个人数据的取消跟踪和忽略规则，不会提交或推送。它从 archlinuxcn 安装雾凇全拼，将原配置备份到 `~/.local/state/fcitx5/`，仅逐个链接 `home/.local/share/fcitx5/rime/` 下的自定义补丁，然后请求 Rime 重新部署。保留当前方案，按原有的 `F4` 可选雾凇。

个人词库和同步数据留在本机。不要把整个 Rime 数据目录链接到仓库。

### 显卡驱动

```bash
sudo pacman -S mesa vulkan-intel intel-media-driver
```

- `mesa`: 提供 OpenGl 支持
- `vulkan-intel`: Intel Arc 核显的 Vulkan 驱动
- `intel-media-driver`: 提供 VA-API 的视频硬件解码支持

### 剪切板和截屏

```bash
sudo pacman -S wl-clipboard cliphist fuzzel grim slurp swappy
```

- `wl-clipboard`: Wayland 下的底层剪切板工具，提供 `wl-copy` 和 `wl-paste` 工具
- `cliphist`: 提供支持文本和图片的后台历史记录守护进程
- `fuzzel`: 应用程序启动器，作为剪切板的前端显示部分
- `grim`: Wayland 原生截图底层工具
- `slurp`: 用于获取屏幕上指定区域
- `swappy`: 图片标注工具


然后需要在 `niri` 的配置文件中添加如下内容

```kdl
spawn-at-startup "wl-paste" "--watch" "cliphist" "store"    

binds {
    // 使用 fuzzel 查看并选择剪切板历史
    Mod+Alt+V { spawn "sh" "-c" "cliphist list | fuzzel -d -p ' Clipboard: ' | cliphist decode | wl-copy"; }
    // 区域截图：选区 -> 自动复制到剪贴板 -> 存入图片目录
    Mod+Shift+S { spawn "sh" "-c" "grim -g \"$(slurp)\" - | wl-copy && wl-paste > ~/Pictures/Screenshots/Screenshot_$(date +'%Y%m%m_%H%M%S').png"; }
    // 交互式标注截图：选区 -> 唤起 Swappy 标注 -> 自由保存/复制
    Print { spawn "sh" "-c" "grim -g \"$(slurp)\" - | swappy -f -"; }
}
```

### 登录管理器

```bash
sudo pacman -S greetd greetd-tuigreet

sudo systemctl enable greetd
```

- `greetd`: 提供登录管理器的守护进程
- `greetd-tuigreet`: 基于 `greetd` 的登录管理器前端

## 字体和主题

解决 Chrome 标签栏字体不是中文字体的问题

```bash
# 1. 设置颜色模式为暗色
gsettings set org.gnome.desktop.interface color-scheme 'prefer-dark'
gsettings set org.gnome.desktop.interface gtk-theme    'Adwaita'
gsettings set org.gnome.desktop.interface icon-theme   'Adwaita'
gsettings set org.gnome.desktop.interface cursor-theme 'Adwaita'
# 2. 设置系统界面字体
gsettings set org.gnome.desktop.interface font-name 'Noto Sans CJK SC 11'
```

