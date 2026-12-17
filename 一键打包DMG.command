#!/bin/bash
# 双击这个文件就能打包（不用敲命令）
# 生成 dist/仁达直播配音助手.app 和 dist/仁达直播配音助手_版本号.dmg
cd "$(dirname "$0")" || exit 1
clear

echo "======================================"
echo "   仁达直播配音助手 · 一键打包 DMG"
echo "======================================"
echo ""
echo "当前目录：$(pwd)"
echo ""

if [ ! -f "main.py" ]; then
  echo "❌ 这个文件必须和 main.py 放在同一层"
  echo "   现在这个目录里没有 main.py，可能解压错位置了。"
  echo ""
  read -n 1 -s -r -p "按任意键关闭…"
  exit 1
fi

bash macos/build_macos.sh --dmg
RC=$?

echo ""
if [ $RC -eq 0 ]; then
  echo "✅ 打包完成，正在打开 dist 文件夹…"
  open dist
else
  echo "❌ 打包失败（退出码 $RC）"
  echo "   把上面的报错截图发我"
fi
echo ""
read -n 1 -s -r -p "按任意键关闭…"
