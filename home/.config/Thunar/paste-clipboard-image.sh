#!/usr/bin/bash

fail() {
    printf '%s\n' "$1" >&2
    notify-send --app-name=Thunar --icon=dialog-error -- '无法粘贴图片' "$1" || true
    exit 1
}

# Thunar starts custom actions in the folder shown in the view.
# A local %f argument confirms it had a filesystem path for that context.
[[ ${1:-} == /* ]] || fail '请在本地文件夹中使用此操作。'

types=$(timeout 10s wl-paste --list-types) || fail '无法读取剪贴板，请重新复制图片。'
mime_type=
for candidate in image/png image/jpeg image/webp image/gif image/bmp image/x-ms-bmp image/tiff image/avif image/heic image/svg+xml; do
    if grep -Fxq -- "$candidate" <<< "$types"; then
        mime_type=$candidate
        break
    fi
done

case "$mime_type" in
    '') fail '剪贴板里没有可保存的图片。' ;;
    image/jpeg) extension=jpg ;;
    image/x-ms-bmp) extension=bmp ;;
    image/svg+xml) extension=svg ;;
    *) extension=${mime_type#image/} ;;
esac

temp_file=$(mktemp -- ./.clipboard-image.XXXXXXXX) || fail '无法在当前文件夹创建文件。'
trap 'rm -f -- "$temp_file"' EXIT
trap 'exit 1' HUP INT TERM

if ! timeout 30s wl-paste --no-newline --type "$mime_type" > "$temp_file" || [[ ! -s $temp_file ]]; then
    fail '无法读取图片数据，请重新复制后再试。'
fi

timestamp=$(date '+%Y%m%d-%H%M%S')
filename="剪贴板图片-$timestamp-${temp_file##*.}.$extension"
mv -T --update=none-fail -- "$temp_file" "$filename" || fail '无法在当前文件夹保存图片。'
trap - EXIT
