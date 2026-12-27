# 维护与恢复

## 配置归属

仓库通过软链接提供配置，改动可能直接影响正在使用的程序。提交前查看 `git status --short` 和 `git diff`。使用标准的 `~/.config`、`~/.local/share` 布局。安装器遇到非默认 XDG 配置目录、未知的父目录软链接或同名目录会停止，防止写错位置。

- 老版本把 Niri、Fish 等整个目录链接到仓库。已经正确的链接会保留。旧版 Niri 目录链接在首次切换设备时会被备份并改为逐项链接，不改仓库默认设备。
- 新装时只链接清单内的文件。个人词库、Rime 同步目录和构建产物、Fish 通用变量、GTK 书签和 Vim 浏览记录留在本机。Rime 仅部署 `*.custom.yaml`，不要链接整个数据目录。
- 首次安装桌面会标记一次会话同步。Niri 启动后设置 GTK 偏好，将 Bennu 设为目录默认应用，并请求 Fcitx5 重新部署。成功后移除标记。日志位于 `~/.local/state/arch-config/session.log`，失败可登录后运行 `bash scripts/session.sh`。只刷新已安装的输入法可运行 `bash scripts/setup-fcitx5.sh --reload-only`。
- 私钥、令牌、浏览器数据、输入法词库、私有代码、模型和虚拟机磁盘请单独备份。软件包清单和 Git 不包含这些数据。

## 还原冲突文件

每次有变更时生成独立目录，默认在 `~/.local/state/arch-config/`，也支持 XDG_STATE_HOME。查看该次 `install.log` 后，按原相对路径找回文件。备份中的软链接保留原始目标。相对链接在备份目录中看似失效，放回原位置后才能正确解析。

例如要恢复 Fish 旧配置，先关闭会自动改写该配置的程序，将下方的运行目录换成安装器打印的实际路径，在 Bash 中执行。

```bash
run="$HOME/.local/state/arch-config/替换为运行目录"
old="$run/backup/.config/fish/config.fish"
dest="$HOME/.config/fish/config.fish"
if [[ -L "$dest" && ( -f "$old" || -L "$old" ) ]]; then
    mv -- "$dest" "$run/fish-link-before-restore" &&
        cp -a -- "$old" "$dest"
fi
```

Qt6ct 是合并后的普通文件，先单独保存现有文件，再复制备份。新建的链接没有前身，可用 `readlink` 核实目标后单独移除。若要恢复旧版 Niri 目录链接，先将现有目录完整移开，再还原 `backup/.config/niri`。不要对整个家目录递归覆盖。

软件源和 Ly 主题变更分别备份到同次运行的 `pacman.conf`、`ly-config.ini`。需要撤销时先比较系统当前版本，按需合并修改。恢复用户文件不会卸载软件或回退系统升级。会话偏好的原始值和已有的 mimeapps.list 存在 `session.*` 目录中，原始 GSettings 值可通过 `gsettings set org.gnome.desktop.interface 键名 原值` 还原。

## Git 与仓库体积

对旧仓库运行 `bash scripts/cleanup-index.sh` 后，用 `git diff --cached --name-status` 检查暂存区。安装器从不修改 Git 索引。历史里有视频壁纸及旧 Rime 构建文件，浅克隆可减少新机器下载量。不要为清理体积直接删除 .git 中的对象、包或临时文件。历史重写和远端清理需单独安排。

## 排查顺序

1. 运行 `./install.sh --config-only --check`，确认主题结果及链接。
2. 用 `niri validate -c ~/.config/niri/config.kdl` 检查最终配置。登录后通过 `niri msg outputs` 查看接口，通过 `~/.config/waybar/scripts/start.sh --profile` 查看当前栏布局。
3. 用 `systemctl --root=/ is-enabled ly@tty2.service NetworkManager.service bluetooth.service` 查看开机设置。若保留其他登录器，安装加 `--no-services`，并自行管理网络等服务。
4. 用 `fc-match 'LXGW WenKai'`、`fc-match 'JetBrainsMono Nerd Font'` 检查字体。原来手动放入用户目录的字体可能优先于软件包版本。
5. 需要检查软件时使用对应选择参数加 `--check`。安装中断后可原样重跑，已安装的包与正确的链接会被跳过。
