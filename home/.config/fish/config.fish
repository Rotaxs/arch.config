# if status is-interactive
#     # Commands to run in interactive sessions can go here
# end


# eza 替代 ls
alias ls='eza --icons=auto --group-directories-first'
alias ll='eza -lh --icons=auto --group-directories-first --git'
alias la='eza -lah --icons=auto --group-directories-first --git'
alias lt='eza --tree --level=2 --icons=auto'


set -gx PATH "/home/aozu/.local/bin" $PATH
