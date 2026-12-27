local theme = {}
theme.fonts = { "JetBrainsMono Nerd Font", "LXGW WenKai", "Symbols Nerd Font Mono" }
theme.accent = "#b2cbe0"

theme.window_frame = {
    inactive_titlebar_bg = "#202020",
    active_titlebar_bg = "#202020",
    inactive_titlebar_fg = "#a0a0a0",
    active_titlebar_fg = "#dedede",
    inactive_titlebar_border_bottom = "#444444",
    active_titlebar_border_bottom = "#505050",
    button_fg = "#a0a0a0",
    button_bg = "#202020",
    button_hover_fg = "#f2f2f2",
    button_hover_bg = "#363636",
}

theme.colors = {
    foreground = "#e8e8e8",
    background = "#202020",

    cursor_bg = "#f2f2f2",
    cursor_fg = "#202020",
    cursor_border = "#f2f2f2",

    selection_bg = "#d6d6d6",
    selection_fg = "#202020",

    split = "#444444",
    visual_bell = "#363636",
    compose_cursor = "#d6d6d6",

    tab_bar = {
        background = "#202020",
        active_tab = {
            bg_color = "#2a2a2a",
            fg_color = "#f2f2f2",
            intensity = "Bold",
        },
        inactive_tab = {
            bg_color = "#202020",
            fg_color = "#a0a0a0",
        },
        inactive_tab_hover = {
            bg_color = "#363636",
            fg_color = "#dedede",
        },
        new_tab = {
            bg_color = "#202020",
            fg_color = "#a0a0a0",
        },
        new_tab_hover = {
            bg_color = "#363636",
            fg_color = "#f2f2f2",
        },
    },

    ansi = {
        "#363636",
        "#d18b8b",
        "#9ebaa5",
        "#c2b486",
        "#9bb7cf",
        "#b59ab6",
        "#91b8b6",
        "#e6e6e6",
    },

    brights = {
        "#666666",
        "#d18b8b",
        "#b2cbb7",
        "#d4c492",
        "#b2cbe0",
        "#c9aec9",
        "#abd0ce",
        "#fafafa",
    },

    indexed = {
        [16] = "#c89478",
        [17] = "#d8b1b1",
    },
}

return theme
