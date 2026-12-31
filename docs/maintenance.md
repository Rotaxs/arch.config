# 维护与恢复

## 软件和服务

日常装卸软件后，直接运行 `./install.sh --sync` 即可。想先看看差异可以用 `--diff`，想试一遍选择流程可以用 `--sync --dry-run`。

1. 输入要处理的包名或编号，多个用空格隔开。只选下次重装想加上或去掉的包。基础系统包、临时工具、没装的可选模块都可以跳过。
2. 给每个新增包选模块或当前设备的清单。脚本按本地 pacman 数据库推断软件源，查不到时会询问是否来自 AUR，不确定就回车跳过。暂不支持的第三方源会跳过。
3. 核对差异，输入 `y` 写入。直接回车不保存，输入 `q` 可取消整次同步。同步只修改选中的软件清单，不装卸软件，也不提交 Git。

### 手动维护清单

- `packages/<模块>.txt` 每行一个包，首行可用 `# 中文名称` 设置菜单标题。默认写包名，可指定 `archlinuxcn/包名`、`multilib/包名` 或 `aur/包名`。
- 新建一个 `.txt` 就能增加模块，菜单、`--list` 和 `--full` 自动识别。需要开机启用的系统服务写在同名 `.services` 中，每行一个单元。删除条目不会停用原有服务。
- 例如要长期保留 tmux，在 `packages/terminal.txt` 加一行 `tmux`。已经装好就直接提交清单。还没装时可先运行 `./install.sh --modules terminal --dry-run`，核对整个模块的计划后去掉 `--dry-run`。
- 安装器使用 pacman 补装仓库包，用普通用户运行 paru 或 yay 构建 AUR 包。可在[社区仓库说明](https://www.archlinuxcn.org/archlinux-cn-repo-and-mirror/)中核对软件源设置。安装中断后可重跑原命令。

## 配置和主题

使用默认的 `~/.config` 和 `~/.local/share` 布局。新装时按 [links.toml](../packages/links.toml) 逐文件链接，通配符匹配的文件都会参与部署。不要把私钥、令牌、个人词库、缓存或历史记录放入匹配范围。`.gitignore` 只影响 Git，不控制部署。

例如要纳入 `~/.config/tmux/tmux.conf`，先放到 `home/.config/tmux/tmux.conf`，在 `terminal` 数组里添加 `".config/tmux/tmux.conf",`，再运行 `./install.sh --config-only --modules terminal`。以后编辑已链接文件就可以了。若不再管理某项，移除匹配规则后检查旧链接，安装器不会主动清理它。

主题文件的编辑入口在 [themes/templates/](../themes/templates/)。运行 `python3 scripts/theme.py --check` 可以看到有差异的文件及源模板。**重新生成会替换输出文件**，先将手改内容保留到模板，再运行 `python3 scripts/theme.py`，将模板和生成结果一起提交。Qt6ct 的本机路径通过 `./install.sh --config-only` 合并。默认桌面首次启用 SDDM 时会部署 [登录主题](../etc/sddm/)。修改模板后运行 `python3 scripts/theme.py`，再用 `python3 scripts/login.py --theme` 将主题和当前模糊壁纸复制到系统目录。新装时仍想用 Ly 可指定 `--ly-theme`。

## 设备和首次登录

复制 [hosts/generic/](../hosts/generic/) 为新的设备目录，修改显示器、状态栏和驱动清单。可用 `--host 目录名` 手动选择。需要自动识别时，将 `cat /sys/class/dmi/id/product_name` 的输出写入该目录的 `product_name`，每行一个型号。未匹配时使用通用配置。设备专有的模块附加包放在同目录的 `<模块>.txt`。

- 使用 `niri validate -c ~/.config/niri/config.kdl` 检查最终配置，登录后用 `niri msg outputs` 核对接口。快捷键以 [binds.kdl](../home/.config/niri/binds.kdl) 为准。
- 首次桌面安装的[会话脚本](../scripts/session.sh)会同步 GTK 偏好、目录默认应用和输入法。手动同步时在 Niri 终端执行 `bash scripts/session.sh`。仅刷新输入法时执行 `bash scripts/setup-fcitx5.sh --reload-only`。

## 找回原文件

每次有变更时，安装器打印本次运行目录。默认位于 `~/.local/state/arch-config/`，也支持 `XDG_STATE_HOME`。查看其中的 `install.log`，在 `backup/` 下按家目录的相对路径找回冲突文件。备份里的相对链接放回原位置后才能正确解析。

1. 关闭会改写该文件的程序。用 `ls -l` 和 `readlink` 核实当前文件，把它移到安全位置，避免沿链接覆盖仓库。
2. 用 `cp -a` 将备份复制回原位置。旧版 Niri 目录链接迁移时备份的是整个链接，先移开新目录再还原。对于没有前身的新链接，核实指向后只移除链接本身。
3. 若改过软件源或登录配色，执行目录下还会有 `pacman.conf` 或 `ly-config.ini`。先比较差异，再按需合并。会话偏好的旧值位于 `session.*` 目录，首次同步日志为 `session.log`。

恢复这些文件不会回退系统升级或卸载软件。个人数据须单独备份。维护安装逻辑后可运行 `python3 -B tests/test_install.py -v`，测试使用临时家目录。
