# 软件清单的维护与取舍

每个 `packages/<模块>.txt` 每行一个包，支持空行和 `#` 注释。普通名称交给 pacman，`archlinuxcn/`、`multilib/` 指定软件源，`aur/` 交给 paru 或 yay。相关系统服务写在同名 `.services` 文件中。设备专有的驱动放入 `hosts/<设备>/packages.txt`，Steam 的附加驱动放入该目录的 `gaming.txt`。

可从本机审查变化。第二条命令也可能列出手工打包或已经移出软件源的包，不要全部当作 AUR。

```bash
pacman -Qqen
pacman -Qqem
pacman-conf --repo-list
systemctl --root=/ list-unit-files --state=enabled
```

## 初次整理

本机当时有 168 个显式安装包，156 个在启用的同步数据库中，12 个在库外。RedmiBook 全部模块收录其中 130 个，另补 28 个直接使用的工具、库和字体。库外包按本地 paru 构建记录核对，含同一 WPS 构建产出的两个包。保留以下 38 项的用途记录，避免把所有历史选择都装到新机上。

| 范围 | 已有包 | 处理方式 |
| --- | --- | --- |
| 基础系统及启动 | base、btrfs-progs、efibootmgr、grub、intel-ucode、linux、linux-firmware、mkinitcpio、os-prober | 在安装基础系统时按设备选择 |
| 快照、分区及内存 | grub-btrfs、inotify-tools、timeshift、gparted、zram-generator | 依赖本机存储规划，未启用 grub-btrfsd |
| 源与构建 | archlinuxcn-keyring、paru、paru-debug | 前两项按需安装，调试包不单列 |
| 旧桌面与登录方案 | greetd、greetd-tuigreet、xfce4-appfinder、xfce4-clipman-plugin、xfce4-panel、xfce4-power-manager、xfce4-pulseaudio-plugin、xfce4-screenshooter、xfce4-session、xfce4-settings、xfdesktop、xfwm4、xorg-server | 默认只启用 Ly 与 Niri，旧的 etc/greetd 和 etc/tuigreet 保留参考 |
| 其他工具 | blueman、cronie、ex-vi-compat、network-manager-applet、quickshell、spice-vdagent | 当前桌面不依赖，按需补装 |
| 独立应用 | antigravity、chatgpt-bin | 前者为本地 AUR 构建，后者来自 openai-chatgpt 源，由各自渠道管理 |

原有 `niri/scripts/swayidle.sh` 作为独立脚本保留，未加入启动项。若计划使用，先安装 swayidle 并确认锁屏、熄屏和挂起时间。桌面不强制启用 TLP。音频使用发行版的 PipeWire、WirePlumber 用户服务及套接字，输入法由 XDG 自启动。虚拟机镜像、打印队列、开发板权限规则和本地模型需要独立维护。

清单恢复软件选择，版本跟随 Arch 仓库。新装前查看 [archlinuxcn 使用说明](https://www.archlinuxcn.org/archlinux-cn-repo-and-mirror/) 和 [pacman 手册](https://man.archlinux.org/man/pacman.8.en)。若某个 AUR 项更名或暂时不可构建，可先安装其他模块，再更新对应清单。
