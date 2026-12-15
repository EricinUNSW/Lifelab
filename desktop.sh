#!/bin/sh
set -eu
cd "$(dirname "$(readlink -f "$0")")"
dest="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$dest"
case "$PWD" in *[%\"\$\`\\]*) echo "Use a simple install path"; exit 1;; esac
cat > "$dest/lifelab.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=LifeLab
Comment=Conway Life research
Icon=applications-science
Exec="$PWD/lifelab" open
Terminal=false
Categories=Science;Education;
Actions=Start;Stop;Close;
[Desktop Action Start]
Name=启动搜索
Exec="$PWD/lifelab" start
[Desktop Action Stop]
Name=停止搜索
Exec="$PWD/lifelab" stop
[Desktop Action Close]
Name=关闭本地网页服务
Exec="$PWD/lifelab" close
EOF
