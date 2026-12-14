import cv2
import gradio as gr
import numpy as np
import tempfile
import collections
from pathlib import Path
from ultralytics import YOLO
from PIL import Image, ImageDraw, ImageFont

# ─────────────────────────────────────────
#  設定區 要自己改路徑 這是我本地端測試的
# ─────────────────────────────────────────
WATER_MODEL_PATH  = r"Waterflow\best.pt"
BUBBLE_MODEL_PATH = r"soapy\best.pt"

WATER_CONF  = 0.70
BUBBLE_CONF = 0.40
IMG_SIZE    = 640
SMOOTH_N    = 6   # 攝像頭多幀平滑幀數

# 泡泡模型類別設定
BUBBLE_CLASS = {
    0: {"label": "Clean Hand",  "color": (220,  60,  60), "is_bubble": False},
    1: {"label": "Soapy Hand",  "color": ( 60, 200,  60), "is_bubble": True },
}

# ─────────────────────────────────────────
#  載入模型
# ─────────────────────────────────────────
water_model  = YOLO(WATER_MODEL_PATH)
bubble_model = YOLO(BUBBLE_MODEL_PATH)

# 攝像頭用平滑 buffer
water_buf  = collections.deque(maxlen=SMOOTH_N)
bubble_buf = collections.deque(maxlen=SMOOTH_N)
hand_buf   = collections.deque(maxlen=SMOOTH_N)


# ─────────────────────────────────────────
#  中文文字繪製（支援 UTF-8）
# ─────────────────────────────────────────
def put_chinese_text(img, text, position,
                      font_size=30,
                      color=(255, 255, 255)):

    # OpenCV(BGR) → PIL(RGB)
    img_pil = Image.fromarray(
        cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    )

    draw = ImageDraw.Draw(img_pil)

    # Windows 微軟正黑體
    font = ImageFont.truetype(
        "C:/Windows/Fonts/msjh.ttc",
        font_size
    )

    draw.text(position, text,
              font=font,
              fill=color)

    # PIL → OpenCV
    return cv2.cvtColor(
        np.array(img_pil),
        cv2.COLOR_RGB2BGR
    )


# ─────────────────────────────────────────
#  核心推論函式
# ─────────────────────────────────────────
def infer_frame(frame, use_smooth=True):
    """
    單幀推論
    回傳 (has_water, has_bubble, has_hand, w_conf, b_conf, annotated_frame)
    """
    if not use_smooth:
        water_buf.clear()
        bubble_buf.clear()
        hand_buf.clear()

    # ── 水流偵測（classify）──────────────
    w_res  = water_model(frame, imgsz=IMG_SIZE, verbose=False)[0]
    w_lbl  = water_model.names[w_res.probs.top1]
    w_conf = w_res.probs.top1conf.item()
    water_buf.append(w_lbl if w_conf >= WATER_CONF else "uncertain")
    has_water = max(set(water_buf), key=water_buf.count) == "water_on"

    # ── 泡泡 + 手部偵測（detect）─────────
    b_res  = bubble_model(frame, imgsz=IMG_SIZE, verbose=False, conf=BUBBLE_CONF)[0]

    has_hand_frame   = False
    has_bubble_frame = False
    best_b_conf      = 0.0

    for box in b_res.boxes:
        cls_id = int(box.cls[0])
        conf   = float(box.conf[0])
        cfg    = BUBBLE_CLASS.get(cls_id, {})
        color  = cfg.get("color", (200, 200, 200))
        label  = f"{cfg.get('label', str(cls_id))}  {conf:.0%}"

        has_hand_frame = True
        if cfg.get("is_bubble"):
            has_bubble_frame = True
            best_b_conf = max(best_b_conf, conf)

        # 畫框 + 標籤
        x1, y1, x2, y2 = map(int, box.xyxy[0])
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
        cv2.rectangle(frame, (x1, y1 - th - 10), (x1 + tw + 8, y1), color, -1)
        cv2.putText(frame, label, (x1 + 4, y1 - 6),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2, cv2.LINE_AA)

    # 多幀平滑
    bubble_buf.append("bubble" if has_bubble_frame else "no_bubble")
    hand_buf.append("hand"     if has_hand_frame   else "no_hand")

    has_bubble = max(set(bubble_buf), key=bubble_buf.count) == "bubble"
    has_hand   = max(set(hand_buf),   key=hand_buf.count)   == "hand"

    return has_water, has_bubble, has_hand, w_conf, best_b_conf, frame


def draw_status_bar(frame, has_water, has_bubble, has_hand, w_conf, b_conf):
    """繪製底部三格警示欄 + 頂部整體狀態"""

    h, w = frame.shape[:2]

    GREEN  = (60, 210, 80)
    RED    = (50, 60, 220)
    YELLOW = (0, 200, 220)
    GRAY   = (160, 160, 160)

    # ── 半透明底板 ─────────────────────
    overlay = frame.copy()
    cv2.rectangle(overlay, (0, h - 130), (w, h), (20, 20, 20), -1)
    cv2.addWeighted(overlay, 0.65, frame, 0.35, 0, frame)

    alerts = [
        {
            "label": "水流狀態",
            "ok": has_water,
            "ok_text": f"ON 有水流 {w_conf:.0%}",
            "err_text": f"OFF 無水流 {w_conf:.0%}",
        },
        {
            "label": "泡泡偵測",
            "ok": has_bubble,
            "ok_text": f"有泡泡 {b_conf:.0%}" if b_conf > 0 else "有泡泡",
            "err_text": "無泡泡（請搓揉）",
        },
        {
            "label": "手部偵測",
            "ok": has_hand,
            "ok_text": "偵測到手",
            "err_text": "畫面中無手",
        },
    ]

    col_w = w // 3

    for i, a in enumerate(alerts):

        x = i * col_w + 16

        color = GREEN if a["ok"] else RED
        text  = a["ok_text"] if a["ok"] else a["err_text"]

        # 中文 label
        frame = put_chinese_text(
            frame,
            a["label"],
            (x, h - 110),
            font_size=24,
            color=GRAY[::-1]
        )

        # 中文狀態
        frame = put_chinese_text(
            frame,
            text,
            (x, h - 72),
            font_size=26,
            color=color[::-1]
        )

        # 狀態燈
        cv2.circle(frame, (x + 8, h - 28), 7, color, -1)

    # ── 頂部整體狀態 ───────────────────
    all_ok  = has_water and has_bubble and has_hand
    no_hand = not has_hand

    top_text = (
        "✔ 洗手中"
        if all_ok else
        "⚠ 請伸出雙手"
        if no_hand else
        "⚠ 請注意洗手步驟"
    )

    top_color = GREEN if all_ok else YELLOW

    cv2.rectangle(frame, (0, 0), (w, 52), (20, 20, 20), -1)

    frame = put_chinese_text(
        frame,
        top_text,
        (16, 8),
        font_size=32,
        color=top_color[::-1]
    )

    return frame


# ─────────────────────────────────────────
#  Gradio 處理函式
# ─────────────────────────────────────────
def predict_image(image):
    """圖片模式"""
    if image is None:
        return None, "請上傳圖片"

    frame = cv2.cvtColor(image, cv2.COLOR_RGB2BGR)
    has_water, has_bubble, has_hand, w_conf, b_conf, frame = infer_frame(frame, use_smooth=False)
    frame = draw_status_bar(frame, has_water, has_bubble, has_hand, w_conf, b_conf)

    summary = _build_summary_text(has_water, has_bubble, has_hand, w_conf, b_conf)
    output  = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    return output, summary


def predict_video(video_path):
    """影片模式"""
    if video_path is None:
        return None, "請上傳影片"

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return None, "無法開啟影片，請確認格式是否正確"

    fps    = cap.get(cv2.CAP_PROP_FPS) or 25
    vw     = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    vh     = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total  = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    out_path = tempfile.mktemp(suffix="_result.mp4")
    writer   = cv2.VideoWriter(
        out_path, cv2.VideoWriter_fourcc(*"mp4v"), fps, (vw, vh)
    )

    # 統計用
    water_on_count  = 0
    bubble_count    = 0
    hand_count      = 0
    frame_count     = 0

    # 影片模式重置 buffer
    water_buf.clear(); bubble_buf.clear(); hand_buf.clear()

    while True:
        ret, frame = cap.read()
        if not ret:
            break
        frame_count += 1

        has_water, has_bubble, has_hand, w_conf, b_conf, frame = infer_frame(frame, use_smooth=True)
        frame = draw_status_bar(frame, has_water, has_bubble, has_hand, w_conf, b_conf)
        writer.write(frame)

        if has_water:  water_on_count += 1
        if has_bubble: bubble_count   += 1
        if has_hand:   hand_count     += 1

        if frame_count % 60 == 0:
            print(f"  處理中：{frame_count}/{total} 幀")

    cap.release()
    writer.release()

    # 統計摘要
    if frame_count == 0:
        return out_path, "影片中無法讀取幀"

    water_pct  = water_on_count / frame_count * 100
    bubble_pct = bubble_count   / frame_count * 100
    hand_pct   = hand_count     / frame_count * 100
    pass_flag  = bubble_pct >= 40 and hand_pct >= 50

    summary = (
        f"📊 影片偵測統計（共 {frame_count} 幀）\n"
        f"💧 有水流：{water_on_count} 幀（{water_pct:.1f}%）\n"
        f"🫧 有泡泡：{bubble_count} 幀（{bubble_pct:.1f}%）\n"
        f"✋ 有手：  {hand_count} 幀（{hand_pct:.1f}%）\n\n"
        f"{'✅ 整體判斷：洗手過程正確！' if pass_flag else '❌ 整體判斷：洗手不完整，請加強！'}"
    )
    return out_path, summary


def predict_webcam(frame):
    """攝像頭串流模式（Gradio streaming）"""
    if frame is None:
        return None, ""

    f = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
    has_water, has_bubble, has_hand, w_conf, b_conf, f = infer_frame(f, use_smooth=True)
    f = draw_status_bar(f, has_water, has_bubble, has_hand, w_conf, b_conf)

    summary = _build_summary_text(has_water, has_bubble, has_hand, w_conf, b_conf)
    return cv2.cvtColor(f, cv2.COLOR_BGR2RGB), summary


def _build_summary_text(has_water, has_bubble, has_hand, w_conf, b_conf):
    lines = []
    lines.append(f"💧 水流：{'✅ 有水流' if has_water  else '❌ 無水流'}（信心 {w_conf:.0%}）")
    lines.append(f"🫧 泡泡：{'✅ 有泡泡' if has_bubble else '❌ 無泡泡'}{'（信心 ' + f'{b_conf:.0%}）' if b_conf > 0 else ''}")
    lines.append(f"✋ 手部：{'✅ 偵測到手' if has_hand else '❌ 畫面中無手'}")
    if has_water and has_bubble and has_hand:
        lines.append("\n✅ 正確洗手中！")
    elif not has_hand:
        lines.append("\n⚠️  請將雙手放入畫面")
    else:
        lines.append("\n⚠️  請確認使用肥皂搓揉")
    return "\n".join(lines)


# ─────────────────────────────────────────
#  Gradio 介面
# ─────────────────────────────────────────
def build_ui():
    with gr.Blocks(title="洗手監控系統", theme=gr.themes.Soft()) as demo:

        gr.Markdown("""
        # 🧼 洗手監控系統
        結合**水流偵測**與**泡泡辨識**，自動判斷洗手是否正確。

        | 指示燈 | 意義 |
        |--------|------|
        | 🟢 綠色 | 狀態正常 |
        | 🔴 紅色 | 需要注意 |
        """)

        with gr.Tabs():

            # ── 攝像頭頁籤 ──────────────────────────
            with gr.Tab("🎥 即時攝像頭"):
                with gr.Row():
                    with gr.Column():
                        cam_input  = gr.Image(
                            label="攝像頭畫面",
                            sources=["webcam"],
                            streaming=True,
                            type="numpy",
                        )
                    with gr.Column():
                        cam_output  = gr.Image(label="偵測結果")
                        cam_summary = gr.Textbox(label="即時狀態", lines=5)

                cam_input.stream(
                    fn=predict_webcam,
                    inputs=cam_input,
                    outputs=[cam_output, cam_summary],
                )

            # ── 圖片頁籤 ────────────────────────────
            with gr.Tab("📷 圖片偵測"):
                with gr.Row():
                    with gr.Column():
                        img_input = gr.Image(label="上傳圖片", type="numpy")
                        img_btn   = gr.Button("開始偵測", variant="primary")
                    with gr.Column():
                        img_output  = gr.Image(label="偵測結果")
                        img_summary = gr.Textbox(label="偵測摘要", lines=5)

                img_btn.click(
                    fn=predict_image,
                    inputs=img_input,
                    outputs=[img_output, img_summary],
                )

            # ── 影片頁籤 ────────────────────────────
            with gr.Tab("🎬 影片偵測"):
                with gr.Row():
                    with gr.Column():
                        vid_input = gr.Video(label="上傳影片（mp4 / mov / avi）")
                        vid_btn   = gr.Button("開始偵測", variant="primary")
                        gr.Markdown("⚠️ 影片較長時需要等待處理")
                    with gr.Column():
                        vid_output  = gr.Video(label="偵測結果影片")
                        vid_summary = gr.Textbox(label="偵測統計", lines=7)

                vid_btn.click(
                    fn=predict_video,
                    inputs=vid_input,
                    outputs=[vid_output, vid_summary],
                )

    return demo


if __name__ == "__main__":
    demo = build_ui()
    demo.launch(
        server_name="0.0.0.0",
        server_port=7860,
        share=False,
        inbrowser=True,
    )