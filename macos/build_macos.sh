#!/usr/bin/env bash
# 在 macOS 上构建「仁达直播配音助手.app」，可选顺便打成 dmg
#
# 用法：
#   bash macos/build_macos.sh          # 只构建 .app
#   bash macos/build_macos.sh --dmg    # 构建完顺手生成 .dmg
#
# 老 Mac 上最常见的问题是 pip 报 SSL: CERTIFICATE_VERIFY_FAILED，
# 本脚本会自动修证书，并且带 --trusted-host + 国内镜像兜底。
set -e

cd "$(dirname "$0")/.."
echo "==> 当前目录：$(pwd)"
echo ""

# ---------------------------------------------------------------- 1) Python
if ! command -v python3 >/dev/null 2>&1; then
  echo "❌ 没有找到 python3"
  echo "   请先安装 Python 3.10 ~ 3.12：https://www.python.org/downloads/"
  exit 1
fi
PYV=$(python3 -c 'import sys;print("%d.%d"%sys.version_info[:2])')
echo "==> Python $PYV"
case "$PYV" in
  3.9|3.10|3.11|3.12|3.13) ;;
  *) echo "⚠ 当前是 Python $PYV，建议 3.10~3.12，否则部分依赖可能没有对应版本" ;;
esac

# ---------------------------------------------------------------- 2) SSL 证书
# python.org 的安装包不会自动装根证书，pip 就会报
#   SSLCertVerificationError ... unable to get local issuer certificate
# 官方提供了一键修复脚本，这里自动跑一遍。
for c in "/Applications/Python $PYV/Install Certificates.command" \
         "/Applications/Python 3.12/Install Certificates.command" \
         "/Applications/Python 3.11/Install Certificates.command"; do
  if [ -f "$c" ]; then
    echo "==> 修复 Python SSL 证书（$(basename "$(dirname "$c")")）"
    bash "$c" >/dev/null 2>&1 || true
    break
  fi
done

# ---------------------------------------------------------------- 3) 虚拟环境
if [ ! -d ".venv" ]; then
  echo "==> 创建虚拟环境 .venv"
  python3 -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate

# ---------------------------------------------------------------- 4) 依赖
MIRROR="https://pypi.tuna.tsinghua.edu.cn/simple"
TRUST="--trusted-host pypi.tuna.tsinghua.edu.cn --trusted-host pypi.org --trusted-host files.pythonhosted.org"

pip_install() {
  python -m pip install $TRUST -i "$MIRROR" "$@" && return 0
  echo "   ⚠ 镜像源没成功，改用官方源重试…"
  python -m pip install $TRUST "$@" && return 0
  echo ""
  echo "❌ 依赖安装失败。按报错类型对号入座："
  echo ""
  echo "  【Failed building wheel / error: can't find Rust compiler / openssl】"
  echo "     某个包在老系统上没有预编译 wheel，pip 只能源码编译。"
  echo "     新版已不再依赖 cryptography（改用纯 Python 验签），一般不会遇到。"
  echo "     如果还遇到别的包报这个，先升级 pip 和 setuptools 再试："
  echo "       python -m pip install -U pip setuptools wheel"
  echo ""
  echo "  【SSL: CERTIFICATE_VERIFY_FAILED / Could not fetch URL】"
  echo "     1) 访达 → 应用程序 → Python $PYV → 双击 Install Certificates.command"
  echo "     2) 再执行一次 bash macos/build_macos.sh"
  echo ""
  echo "  【No matching distribution found for PyQt5】"
  echo "     系统太老，没有对应的 wheel。换 Python 3.11 或 3.10 重装一次。"
  echo ""
  echo "  【全都不像】把上面最后 15 行贴给客服。"
  return 1
}

echo "==> 安装依赖（首次约 1~3 分钟）"
# 注意用 return 而不是 exit：升级 pip 失败不算致命，装依赖失败才退出
pip_install --upgrade pip >/dev/null 2>&1 || true
pip_install -r requirements.txt || exit 1

# ---------------------------------------------------------------- 5) 授权
# 程序里只内置了验签公钥（Ed25519），不需要任何密钥文件，也不依赖第三方库。
# 私钥只在注册机那边，跟这里无关。

# ---------------------------------------------------------------- 6) 图标
if [ -f "assets/app.png" ] && [ ! -f "assets/app.icns" ]; then
  echo "==> 生成 macOS 图标"
  mkdir -p build_icon/app.iconset
  for s in 16 32 64 128 256 512; do
    sips -z $s $s assets/app.png --out "build_icon/app.iconset/icon_${s}x${s}.png" >/dev/null 2>&1 || true
    d=$((s * 2))
    sips -z $d $d assets/app.png --out "build_icon/app.iconset/icon_${s}x${s}@2x.png" >/dev/null 2>&1 || true
  done
  iconutil -c icns build_icon/app.iconset -o assets/app.icns 2>/dev/null || true
fi

ICON_ARGS=()
if [ -f "assets/app.icns" ]; then
  ICON_ARGS=(--icon assets/app.icns)
fi

# ---------------------------------------------------------------- 7) 依赖自检
# 打完才发现缺模块最费时间（PyInstaller 不会报错，运行时才弹窗）
echo "==> 检查关键依赖"
if ! python -c "
import importlib.util as u, sys
miss = [m for m in ('PyQt5','edge_tts','requests','pptx','docx','pypdf','openpyxl')
        if u.find_spec(m) is None]
print('   缺少：' + ', '.join(miss) if miss else '   全部就位')
sys.exit(1 if miss else 0)
"; then
  echo "❌ 依赖不完整。重新执行一次本脚本会自动补装；"
  echo "   也可以手动：source .venv/bin/activate && pip install -r requirements.txt"
  exit 1
fi

# ---------------------------------------------------------------- 8) 打包
echo "==> PyInstaller 打包中（首次约 1~3 分钟）"
python -m PyInstaller \
  --noconfirm --clean --windowed \
  --name "仁达直播配音助手" \
  "${ICON_ARGS[@]}" \
  --add-data "assets:assets" \
  --collect-all edge_tts \
  --hidden-import PyQt5.QtMultimedia \
  --hidden-import PyQt5.QtMultimediaWidgets \
  --hidden-import PyQt5.QtNetwork \
  --hidden-import core.pptx_builder \
  --hidden-import core.attachments \
  --hidden-import ui.dlg_activate \
  --hidden-import ui.dlg_history \
  --hidden-import ui.page_player \
  --hidden-import pptx \
  --hidden-import docx \
  --hidden-import pypdf \
  --hidden-import openpyxl \
  --hidden-import lxml \
  --hidden-import lxml.etree \
  --hidden-import PIL.Image \
  --exclude-module tkinter \
  --exclude-module matplotlib \
  --exclude-module numpy \
  --exclude-module pandas \
  --exclude-module scipy \
  --exclude-module PySide2 \
  --exclude-module PySide6 \
  --exclude-module PyQt6 \
  --exclude-module IPython \
  --exclude-module jupyter \
  --exclude-module pytest \
  main.py

echo ""
echo "✅ 构建完成：dist/仁达直播配音助手.app"
echo "   双击即可运行；首次打开如被拦截，右键 →「打开」"
echo ""
echo "如果提示「无法验证开发者」，执行："
echo "   xattr -cr \"dist/仁达直播配音助手.app\""

# 传 --dmg 就顺手打成 dmg
if [ "${1:-}" = "--dmg" ]; then
  echo ""
  echo "==> 继续生成 dmg"
  bash "$(dirname "$0")/build_dmg.sh"
fi
