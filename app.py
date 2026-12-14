import hashlib
import json
import time
from pathlib import Path

import streamlit as st
from PIL import Image, UnidentifiedImageError

from inference import (MODEL_PATH, WATER_MODEL_PATH, SOAP_MODEL_PATH, ROOT, STEPS,
                       annotate, load_models, png_bytes, predict_all, read_photo)

st.set_page_config(page_title="洗手步驟測試台", page_icon="🫧", layout="wide")
st.markdown("""<style>
.stApp {background: #f4f8fa;}
.block-container {max-width: 1220px; padding-top: 2.5rem;}
h1 {letter-spacing: -.04em; color: #123d43;}
[data-testid="stMetric"] {background:white;border:1px solid #dce8e9;border-radius:14px;padding:16px;}
[data-testid="stSidebar"] {background:#eaf2f3;}
.eyebrow {font-size:12px;letter-spacing:3px;color:#0d827b;font-weight:700;}
.steps {display:flex;gap:10px;flex-wrap:wrap;margin:20px 0 26px;}
.step {background:white;border:1px solid #dce8e9;border-radius:12px;padding:10px 20px;color:#123d43;}
.step small {color:#66888b;margin-right:8px;}
</style>""", unsafe_allow_html=True)


@st.cache_resource
def get_models():
    return load_models()


with st.sidebar:
    st.header("偵測設定")
    threshold = st.slider("七步驟信心門檻", 0.05, 0.95, 0.69, 0.01,
                          help="調低可顯示較不確定的結果；調高可能漏掉部分動作。")
    st.caption("預設 0.69，參考現有驗證集的 F1 曲線。")
    hand_threshold = st.slider("手部／泡泡信心門檻", 0.05, 0.95, 0.40, 0.01)
    water_threshold = st.slider("水流信心門檻", 0.05, 0.95, 0.50, 0.01,
                                help="有水流（water_on）的信心達門檻，即判定有水流。")
    st.selectbox("執行裝置", ["CPU"], help="使用 CPU 推論，可在未配備 NVIDIA GPU 的電腦上執行。")
    st.divider()
    st.caption("模型：洗手七步驟＋手部／泡泡＋水流\n\n輸入尺寸：640\n\n照片於本機處理，不另存上傳原圖。")
    st.caption("此工具辨識照片中的動作，無法由單張照片判定洗手時間或流程是否完成。")

st.markdown('<div class="eyebrow">WASH HAND / MODEL TEST</div>', unsafe_allow_html=True)
st.title("洗手步驟測試台")
st.write("上傳一張照片，同時測試洗手七步驟、手部泡泡與水流狀態。")
st.markdown('<div class="steps">' + ''.join(
    f'<div class="step"><small>{key}</small><b>{label}</b></div>' for key, label in STEPS.items()
) + '</div>', unsafe_allow_html=True)

upload = st.file_uploader("上傳洗手照片", type=["jpg", "jpeg", "png", "webp"],
                          max_upload_size=20, help="支援 JPG、PNG、WebP；單張上限 20 MB。")

if upload is None:
    st.session_state.pop("result", None)
    st.info("請選擇照片或將檔案拖曳至上方區域。建議讓雙手清楚入鏡。")
    st.stop()

data = upload.getvalue()
try:
    photo = read_photo(data)
except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as error:
    st.error(f"無法讀取照片：{error}")
    st.stop()

identity = (hashlib.sha256(data).hexdigest(), threshold, hand_threshold, water_threshold)
if st.session_state.get("result", {}).get("identity") != identity:
    st.session_state.pop("result", None)

st.caption(f"{upload.name} · {photo.width} × {photo.height} px")
run = st.button("開始偵測", type="primary", width="stretch")
if run:
    try:
        with st.spinner("正在辨識洗手步驟、手部泡泡與水流…"):
            models = get_models()
            start = time.perf_counter()
            analysis = predict_all(models, photo, threshold, hand_threshold, water_threshold)
            elapsed = time.perf_counter() - start
            step_image = annotate(photo, analysis["steps"])
            hand_image = annotate(photo, analysis["hands"])
            marked = annotate(step_image, analysis["hands"])
            st.session_state.result = dict(identity=identity, analysis=analysis, elapsed=elapsed,
                                           png=png_bytes(marked), step_png=png_bytes(step_image),
                                           hand_png=png_bytes(hand_image))
    except Exception as error:
        st.error(f"偵測失敗：{error}")
        st.caption("請確認模型存在，並使用「啟動測試工具.cmd」啟動已安裝依賴的環境。")

result = st.session_state.get("result")
if result:
    analysis = result["analysis"]
    detections = analysis["steps"]
    hand, bubble, water_card = st.columns(3)
    hand.metric("手部狀態", "有手" if analysis["has_hand"] else "沒有手")
    bubble.metric("手上泡泡", "有泡泡" if analysis["has_bubble"] else "無泡泡")
    water = analysis["water"]
    water_text = "不確定" if water["has_water"] is None else "有水流" if water["has_water"] else "無水流"
    water_card.metric("水流狀態", water_text)
    st.caption(f'有水流信心：{water["water_on_confidence"]:.2%}。水流模型對整張照片分類，不產生偵測框。')
    if water["has_water"] is None:
        st.info("水流分類信心低於門檻，目前無法確定有無水流。")
    if not analysis["has_hand"]:
        st.caption("手部／泡泡模型未偵測到框，依設定判定沒有手、無泡泡；不代表照片中一定沒有手。")
    a, b, c = st.columns(3)
    a.metric("最高信心動作", detections[0]["step"] if detections else "未偵測到")
    b.metric("最高信心分數", f'{detections[0]["confidence"]:.1%}' if detections else "—")
    c.metric("推論耗時", f'{result["elapsed"]:.2f} 秒')
    view = st.radio("標註顯示", ["全部", "七步驟", "手部／泡泡"], horizontal=True)
    image_key = {"全部": "png", "七步驟": "step_png", "手部／泡泡": "hand_png"}[view]
    left, right = st.columns(2)
    left.image(photo, caption="原始照片", width="stretch")
    right.image(result[image_key], caption=f"偵測結果 · {view}", width="stretch")
    boxes = [dict(d, source="七步驟", label=d["step"]) for d in detections]
    boxes += [dict(d, source="手部／泡泡") for d in analysis["hands"]]
    if boxes:
        st.subheader("偵測明細")
        st.dataframe([{"來源": d["source"], "辨識內容": d["label"], "模型類別": d["class"],
                       "信心分數": f'{d["confidence"]:.2%}', "框座標 (x1, y1, x2, y2)": str(d["box"])}
                      for d in boxes], hide_index=True, width="stretch")
    if not detections:
        st.warning("目前門檻下未偵測到洗手步驟。可調低信心門檻，或換一張手部更清楚的照片後再次偵測。")
    name = Path(upload.name).stem
    x, y = st.columns(2)
    x.download_button("下載標註圖片", result[image_key], f"{name}_{image_key}_detected.png", "image/png", width="stretch")
    payload = dict(filename=upload.name, thresholds=dict(steps=threshold, hands=hand_threshold, water=water_threshold),
                   models={key: str(path.relative_to(ROOT)) for key, path in
                           (("steps", MODEL_PATH), ("hands", SOAP_MODEL_PATH), ("water", WATER_MODEL_PATH))},
                   image_size=list(photo.size), inference_seconds=result["elapsed"], **analysis)
    y.download_button("下載結果 JSON", json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"),
                       f"{name}_result.json", "application/json", width="stretch")
else:
    st.image(photo, caption="照片預覽 · 按下「開始偵測」查看結果", width="stretch")
