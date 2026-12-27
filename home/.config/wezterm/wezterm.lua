local wezterm = require("wezterm")

local config = wezterm.config_builder()
local theme = dofile(wezterm.config_dir .. "/theme.lua")

config.default_prog = { "/bin/fish" }

config.font = wezterm.font_with_fallback(theme.fonts)
config.font_size = 12.0

config.window_background_opacity = 0.9
config.window_padding = { left = 8, right = 8, top = 8, bottom = 8 }

config.cursor_blink_rate = 800
config.default_cursor_style = "BlinkingBar"
config.cursor_thickness = 1

config.window_decorations = "NONE"

config.hide_tab_bar_if_only_one_tab = true
config.use_fancy_tab_bar = true
config.show_tab_index_in_tab_bar = false
config.show_close_tab_button_in_tabs = false
config.show_new_tab_button_in_tab_bar = false
config.tab_max_width = 40

config.inactive_pane_hsb = { saturation = 0.5, brightness = 0.85 }

config.window_frame = theme.window_frame
config.colors = theme.colors

local function basename(path)
    if not path or path == "" then
        return ""
    end
    return string.gsub(path, "^.*[/\\]", "")
end

local function last_dir(path)
    if not path or path == "" then
        return "~"
    end
    local clean = string.gsub(path, "^file://", "")
    local seg = string.gsub(clean, "^(.*[/\\])([^/\\]+)/?$", "%2")
    if seg == clean then
        return clean
    end
    return seg
end

wezterm.on("format-tab-title", function(tab, tabs, panes, config, hover, max_width)
    local pane = tab.active_pane
    local proc = basename(pane.foreground_process_name)
    local cwd = last_dir(pane.current_working_dir)
    local index = tab.tab_index + 1

    local text = string.format(" %d  %s · %s ", index, proc, cwd)
    text = wezterm.truncate_right(text, max_width)

    if tab.is_active then
        return {
            { Foreground = { Color = theme.accent } },
            { Text = "▍" },
            { Foreground = { Color = "#f2f2f2" } },
            { Text = text },
        }
    end
    if hover then
        return {
            { Foreground = { Color = theme.accent } },
            { Text = "▍" },
            { Foreground = { Color = "#d6d6d6" } },
            { Text = text },
        }
    end
    return {
        { Foreground = { Color = "#8c8c8c" } },
        { Text = " " .. index .. " " },
        { Text = text },
    }
end)

wezterm.on("format-window-title", function(tab, pane, tabs, panes, config)
    local proc = basename(pane.foreground_process_name)
    local cwd = last_dir(pane.current_working_dir)
    return string.format("%s · %s", proc, cwd)
end)

return config
