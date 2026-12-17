#!/bin/bash
# 双击运行：构建 .app 并生成 .dmg
# （macOS 上双击这个文件就行，不用敲命令）
cd "$(dirname "$0")/.." || exit 1
clear

echo "======================================"
echo "   仁达直播配音助手 · macOS 一键打包"
echo "======================================"
echo ""
echo "当前目录：$(pwd)"
echo ""

if ! command -v python3 >/dev/null 2>&1; then
  echo "❌ 没有找到 python3"
  echo ""
  echo "请先安装 Python 3.10 或更高版本："
  echo "   https://www.python.org/downloads/"
  echo ""
  read -n 1 -s -r -p "按任意键关闭…"
  exit 1
fi

bash macos/build_macos.sh --dmg
RC=$?

if [ $RC -ne 0 ]; then
  echo ""
  echo "❌ 构建失败（退出码 $RC），把上面的报错截图发给开发者"
  echo ""
  read -n 1 -s -r -p "按任意键关闭…"
  exit $RC
fi

echo ""
echo "✅ 完成！dmg 在 dist 文件夹里，正在打开…"
open dist
echo ""
read -n 1 -s -r -p "按任意键关闭…"
