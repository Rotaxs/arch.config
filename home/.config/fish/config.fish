fish_add_path --global "$HOME/.local/bin"

if status is-interactive
    set -g fish_greeting
    if type -q eza
        alias ls='eza --icons=auto --group-directories-first'
        alias ll='eza -lh --icons=auto --group-directories-first --git'
        alias la='eza -lah --icons=auto --group-directories-first --git'
        alias lt='eza --tree --level=2 --icons=auto'
    end
end
