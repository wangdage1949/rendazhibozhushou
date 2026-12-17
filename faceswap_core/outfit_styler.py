# -*- coding: utf-8 -*-
"""程序化上衣贴片（无需模型/素材文件）。

在换脸后的帧上，按人脸 bbox 推算肩线，给上身画一件衣服：
  短袖T恤 —— 圆领 + 短袖
  长袖衬衫 —— V 领 + 领子 + 长袖
  西装外套 —— 翻领 + 长袖

纯 cv2/numpy，每帧 <2ms，不引入新依赖或模型，不影响打包架构。
这是"看起来换了件衣服"的贴片：正面效果最好，大幅转身/抬手
会有贴片感；后续若提供真实服装 PNG 素材可替换 draw 逻辑。
"""
from __future__ import annotations

import cv2
import numpy as np

# 衣服颜色 —— BGR（opencv 顺序）
COLORS = {
    "white": (238, 238, 238),
    "black": (32, 32, 36),
    "gray": (128, 130, 135),
    "navy": (90, 60, 38),
    "blue": (160, 95, 45),
    "red": (55, 55, 185),
    "pink": (175, 165, 225),
    "beige": (205, 215, 228),
    "green": (70, 125, 80),
}
STYLE_LABELS = {
    "无（不加衣服）": "none",
    "短袖T恤": "tshirt",
    "长袖衬衫": "shirt",
    "西装外套": "suit",
}
COLOR_LABELS = {
    "无（原色）": "none",
    "白色": "white", "黑色": "black", "灰色": "gray",
    "藏青": "navy", "蓝色": "blue", "红色": "red",
    "粉色": "pink", "米色": "beige", "绿色": "green",
}


def _fill_poly(img, mask, pts, color):
    cv2.fillPoly(img, [pts], color, cv2.LINE_AA)
    cv2.fillPoly(mask, [pts], 255, cv2.LINE_AA)


def _draw_garment(layer, mask, x, y, bw, bh, style, bgr):
    """在 layer/mask 上画一件衣服，定位基于人脸 bbox。"""
    H, W = mask.shape[:2]
    cx = x + bw / 2.0
    chin = y + bh
    shoulder_y = int(chin + bh * 0.10)      # 肩线在下巴略下
    neck_w = max(6, int(bw * 0.32))         # 脖子半宽
    sh_w = int(bw * 1.25)                   # 肩半宽
    torso_w = int(bw * 1.45)                # 躯干半宽（往下）
    bottom = H + 20

    # --- 主体躯干（梯形：肩 → 画面底）---
    body = np.array([
        [cx - sh_w, shoulder_y + int(bh * 0.12)],
        [cx - neck_w, shoulder_y],
        [cx + neck_w, shoulder_y],
        [cx + sh_w, shoulder_y + int(bh * 0.12)],
        [cx + torso_w, bottom],
        [cx - torso_w, bottom],
    ], np.int32)
    _fill_poly(layer, mask, body, bgr)

    # --- 袖子 ---
    if style == "tshirt":
        sleeve_len = int(bh * 0.7)
        sw = int(bw * 0.30)
    else:  # shirt / suit 长袖
        sleeve_len = int(bh * 2.2)
        sw = int(bw * 0.34)
    for sgn in (-1, 1):
        sx = cx + sgn * sh_w
        sleeve = np.array([
            [sx - sw * sgn * 0.2, shoulder_y + int(bh * 0.06)],
            [sx + sgn * sw, shoulder_y + int(bh * 0.25)],
            [sx + sgn * (sw + int(bw * 0.12)), shoulder_y + sleeve_len],
            [sx - sgn * int(bw * 0.05), shoulder_y + sleeve_len],
        ], np.int32)
        _fill_poly(layer, mask, sleeve, bgr)

    # --- 领口挖空（露出脖子，不盖下巴）---
    neck_cy = shoulder_y + int(bh * 0.06)
    if style == "tshirt":          # 圆领
        cv2.ellipse(mask, (int(cx), neck_cy),
                    (neck_w, int(bh * 0.16)), 0, 0, 360, 0, -1)
    else:                          # V 领 / 翻领
        v = np.array([
            [cx - neck_w, shoulder_y - int(bh * 0.02)],
            [cx, shoulder_y + int(bh * 0.30)],
            [cx + neck_w, shoulder_y - int(bh * 0.02)],
        ], np.int32)
        cv2.fillPoly(mask, [v], 0, cv2.LINE_AA)

    # --- 款式细节 ---
    hi = tuple(min(255, int(c) + 45) for c in bgr)   # 提亮色（领子/翻领）
    if style == "shirt":
        # 衬衫领子：两个小三角
        for sgn in (-1, 1):
            col = np.array([
                [cx + sgn * neck_w * 0.2, shoulder_y],
                [cx + sgn * neck_w * 1.5, shoulder_y + int(bh * 0.05)],
                [cx + sgn * neck_w * 0.5, shoulder_y + int(bh * 0.28)],
            ], np.int32)
            _fill_poly(layer, mask, col, hi)
    elif style == "suit":
        # 西装翻领：两个大三角 + 内搭 V
        for sgn in (-1, 1):
            lapel = np.array([
                [cx + sgn * neck_w * 0.3, shoulder_y],
                [cx + sgn * neck_w * 1.9, shoulder_y + int(bh * 0.10)],
                [cx + sgn * neck_w * 0.4, shoulder_y + int(bh * 0.55)],
            ], np.int32)
            _fill_poly(layer, mask, lapel, hi)
        # 领口中间露出的内搭（深色 V）
        inner = np.array([
            [cx - neck_w * 0.55, shoulder_y + int(bh * 0.05)],
            [cx, shoulder_y + int(bh * 0.55)],
            [cx + neck_w * 0.55, shoulder_y + int(bh * 0.05)],
        ], np.int32)
        _fill_poly(layer, mask, inner, (40, 40, 45))


def apply_outfit(frame: np.ndarray, faces, style: str, color: str,
                 opacity: float = 0.92) -> np.ndarray:
    """把上衣贴到画面里每个人身上。faces 来自 get_many_faces/get_one_face。"""
    if style not in ("tshirt", "shirt", "suit") or color == "none":
        return frame
    if faces is None:
        return frame
    if not isinstance(faces, (list, tuple)):
        faces = [faces]
    faces = [f for f in faces if f is not None]
    if not faces:
        return frame

    bgr = COLORS.get(color, COLORS["white"])
    H, W = frame.shape[:2]
    layer = np.zeros_like(frame)
    mask = np.zeros((H, W), np.uint8)

    for face in faces:
        try:
            # insightface bbox = [x1, y1, x2, y2]，不是 [x, y, w, h]。
            x1, y1, x2, y2 = [int(v) for v in face.bbox[:4]]
            x, y = x1, y1
            bw, bh = max(1, x2 - x1), max(1, y2 - y1)
        except Exception:
            continue
        if bw <= 0 or bh <= 0:
            continue
        _draw_garment(layer, mask, x, y, bw, bh, style, bgr)

    if not mask.any():
        return frame
    blur = cv2.GaussianBlur(mask, (0, 0), max(1.0, 480 * 0.008))
    alpha = np.repeat((blur.astype(np.float32) / 255.0 * opacity)[:, :, None], 3, axis=2)
    out = layer.astype(np.float32) * alpha + frame.astype(np.float32) * (1.0 - alpha)
    frame[:] = np.clip(out, 0, 255).astype(np.uint8)
    return frame
