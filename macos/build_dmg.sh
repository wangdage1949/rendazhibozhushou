#!/usr/bin/env bash
# 在 macOS 上把 .app 打成 dmg（双击打开、把图标拖到 Applications 就装好了）
#
# 用法：
#   bash macos/build_dmg.sh              只打包（要求 dist 里已有 .app）
#   bash macos/build_macos.sh --dmg      先构建再打包
set -e

cd "$(dirname "$0")/.."
APP="仁达直播配音助手"

# 版本号从代码里读，别写死（写死过一次，出了 1.5.24 的旧包）
VERSION=$(grep -m1 'APP_VERSION' core/config.py 2>/dev/null \
          | sed 's/.*"\([0-9][0-9.]*\)".*/\1/')
[ -z "$VERSION" ] && VERSION="1.0.0"

APP_PATH="dist/${APP}.app"

echo "==> 当前目录：$(pwd)"
echo "==> 版本：$VERSION"

if [ ! -d "$APP_PATH" ]; then
  echo "==> 没找到 ${APP_PATH}，先执行构建"
  bash macos/build_macos.sh
fi

# 有残留的同名卷挂载时，hdiutil create 会失败，先卸掉
if [ -d "/Volumes/$APP" ]; then
  echo "==> 卸载残留的同名磁盘卷"
  hdiutil detach "/Volumes/$APP" -force >/dev/null 2>&1 || true
fi

STAGE="build_dmg"
rm -rf "$STAGE"
mkdir -p "$STAGE"
cp -R "$APP_PATH" "$STAGE/"

# 拖拽安装用的 Applications 快捷方式
ln -s /Applications "$STAGE/Applications"

OUT="dist/${APP}_${VERSION}.dmg"
rm -f "$OUT"

echo "==> 生成 dmg（压缩中，约 30~90 秒）"
hdiutil create \
  -volname "$APP" \
  -srcfolder "$STAGE" \
  -ov -format UDZO \
  "$OUT"

rm -rf "$STAGE"

SIZE=$(du -h "$OUT" | cut -f1)
echo ""
echo "✅ 完成：$OUT（$SIZE）"
echo "   双击打开后，把左边的图标拖到 Applications 就行"
echo ""
echo "如果是发给别人，建议顺手签名（没有开发者证书可跳过）："
echo "   codesign --deep --force --sign - \"$APP_PATH\""
