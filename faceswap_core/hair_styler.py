# -*- coding: utf-8 -*-
"""程序化发型贴片（无需模型/素材文件）。

在换脸后的帧上，按人脸 bbox 把头发区域画出来并染成指定颜色：
  短发 —— 贴头皮，两侧到耳朵
  中发 —— 到下巴
  长发 —— 到肩膀/胸口

纯 cv2/numpy，每帧 <2ms，不引入任何新依赖或模型，不影响打包架构。
注意：这是"看起来换了发型"的贴片，正面效果最好，大幅侧转/抬头
会有贴片感；后续若提供真实发型 PNG 素材可直接替换 draw() 逻辑。
"""
from __future__ import annotations

import cv2
import numpy as np

# 发型 → 发丝下垂长度（相对脸高 h 的倍数）
_LENGTHS = {"short": 0.18, "medium": 0.62, "long": 1.15}

# 发色 —— BGR（opencv 顺序）
COLORS = {
    "black": (28, 28, 30),
    "dark_brown": (48, 62, 82),
    "brown": (62, 92, 128),
    "light_brown": (96, 130, 170),
    "blonde": (110, 180, 225),
    "red": (60, 70, 185),
    "blue": (200, 130, 55),
    "gray": (140, 145, 150),
}
COLOR_LABELS = {
    "无（原色）": "none",
    "自然黑": "black", "深棕": "dark_brown", "棕色": "brown",
    "浅棕": "light_brown", "金色": "blonde", "酒红": "red",
    "蓝色": "blue", "银灰": "gray",
}
STYLE_LABELS = {
    "无（不加发型）": "none", "短发": "short",
    "中发": "medium", "长发": "long",
}


def apply_hair(frame: np.ndarray, faces, style: str, color: str,
               opacity: float = 0.88) -> np.ndarray:
    """把发型贴到画面里每个人脸上。faces 来自 get_many_faces/get_one_face。

    frame: BGR ndarray（会被原地修改后返回）
    faces: None / 单个 Face / Face 列表
    """
    if style not in _LENGTHS or color == "none":
        return frame
    if faces is None:
        return frame
    if not isinstance(faces, (list, tuple)):
        faces = [faces]
    if not faces:
        return frame

    h_frame, w_frame = frame.shape[:2]
    bgr = COLORS.get(color, COLORS["black"])
    layer = np.zeros_like(frame)
    mask_total = np.zeros((h_frame, w_frame), np.uint8)

    for face in faces:
        if face is None:
            continue
        try:
            # insightface 的 bbox 是 [x1, y1, x2, y2]（左上角+右下角），
            # 不是 [x, y, w, h]。face_swapper.py 里也是这么解的。
            # 之前当成 wh 用 → 贴片画到画面外/尺寸翻倍，看起来"没效果"。
            x1, y1, x2, y2 = [int(v) for v in face.bbox[:4]]
            x, y = x1, y1
            bw, bh = max(1, x2 - x1), max(1, y2 - y1)
        except Exception:
            continue
        cx = x + bw // 2
        drop = _LENGTHS[style]
        # 头顶略高于 bbox（刘海覆盖额头）
        top = y - int(bh * 0.16)
        bottom = y + int(bh * (1.0 + drop))

        # --- 主头发块：椭圆盖住头顶+两侧 ---
        rx = int(bw * 0.60)
        ry = int(bh * 0.46)
        cv2.ellipse(layer, (cx, top + int(ry * 0.55)), (rx, ry),
                    0, 180, 360, bgr, -1, cv2.LINE_AA)
        # 两侧垂发（长/中发到下巴/肩，短发只到耳）
        side_w = int(bw * (0.30 if style == "short" else 0.36))
        for sx in (x - int(bw * 0.14), x + bw + int(bw * 0.14)):
            cv2.ellipse(layer, (sx, y + int((bottom - y) * 0.55)),
                        (side_w, max(1, (bottom - y) // 2)),
                        0, 0, 360, bgr, -1, cv2.LINE_AA)
        # 刘海：一条覆盖额头的弧带（避免教学式"锅盖"，做斜刘海）
        cv2.ellipse(layer, (cx, y + int(bh * 0.06)),
                    (int(bw * 0.50), int(bh * 0.30)),
                    0, 200, 340, bgr, int(bh * 0.14), cv2.LINE_AA)

        # 同步写 mask（用非黑像素判定）
        cv2.ellipse(mask_total, (cx, top + int(ry * 0.55)), (rx, ry),
                    0, 180, 360, 255, -1, cv2.LINE_AA)
        for sx in (x - int(bw * 0.14), x + bw + int(bw * 0.14)):
            cv2.ellipse(mask_total, (sx, y + int((bottom - y) * 0.55)),
                        (side_w, max(1, (bottom - y) // 2)),
                        0, 0, 360, 255, -1, cv2.LINE_AA)
        cv2.ellipse(mask_total, (cx, y + int(bh * 0.06)),
                    (int(bw * 0.50), int(bh * 0.30)),
                    0, 200, 340, 255, int(bh * 0.14), cv2.LINE_AA)

    if not mask_total.any():
        return frame
    # 边缘柔化，避免硬边
    blur = cv2.GaussianBlur(mask_total, (0, 0), max(1.0, min(bh, 480) * 0.012))
    alpha = cv2.merge([blur.astype(np.float32) / 255.0 * opacity] * 3)
    src = layer.astype(np.float32)
    dst = frame.astype(np.float32)
    out = src * alpha + dst * (1.0 - alpha)
    frame[:] = np.clip(out, 0, 255).astype(np.uint8)
    return frame
