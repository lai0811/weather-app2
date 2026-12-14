# 洗手監控系統 Hand Washing Monitoring System

這是一個使用 **YOLOv8 + OpenCV + Gradio** 製作的簡易洗手監控程式。

目前系統可以判斷：

- 畫面中是否有水流
- 畫面中是否有手
- 手上是否有肥皂泡泡
- 支援即時攝影機、圖片與影片偵測
- 顯示即時狀態與影片統計結果

---

## 系統使用的模型

目前程式使用兩個 YOLO 模型。

### 1. 水流模型

水流模型使用 **YOLO Classification**。

```python
WATER_MODEL_PATH = r"Waterflow\best.pt"
```

主要負責判斷：

```text
water_on
water_off
```

當模型信心值高於 `WATER_CONF = 0.70` 時，才會採用該次辨識結果。

---

### 2. 泡泡 / 手部模型

泡泡模型使用 **YOLO Detection**。

```python
BUBBLE_MODEL_PATH = r"soapy\best.pt"
```

目前模型有兩個類別：

```text
0 = Clean Hand
1 = Soapy Hand
```

程式會利用這個模型同時判斷「有沒有手」與「有沒有泡泡」。

邏輯如下：

```text
YOLO 沒有偵測到任何框
        ↓
      沒有手

YOLO 偵測到 Clean Hand
        ↓
      有手
      無泡泡

YOLO 偵測到 Soapy Hand
        ↓
      有手
      有泡泡
```

因此目前的「手部偵測」並不是獨立的手部模型，而是只要泡泡模型有偵測到 `Clean Hand` 或 `Soapy Hand`，程式就判定畫面中有手。

---

## 主要辨識流程

程式的核心函式為：

```python
infer_frame(frame, use_smooth=True)
```

每一張影像會依序進行：

```text
輸入畫面
   │
   ├── 水流模型
   │      └── 判斷有水 / 無水
   │
   └── 泡泡模型
          ├── Clean Hand → 有手、無泡泡
          └── Soapy Hand → 有手、有泡泡
```

最後回傳：

```python
has_water
has_bubble
has_hand
w_conf
b_conf
annotated_frame
```

---

## 多幀平滑

即時攝影機與影片模式使用最近 **6 幀** 的結果進行平滑：

```python
SMOOTH_N = 6
```

例如最近 6 幀：

```text
hand
hand
no_hand
hand
hand
no_hand
```

因為 `hand` 出現次數較多，所以最後會判定：

```text
有手
```

這可以避免攝影機辨識結果快速在「有 / 無」之間閃爍。

---

## 信心值設定

目前設定：

```python
WATER_CONF  = 0.70
BUBBLE_CONF = 0.40
IMG_SIZE    = 640
SMOOTH_N    = 6
```

說明：

| 設定 | 功能 |
|---|---|
| `WATER_CONF` | 水流分類最低信心值 |
| `BUBBLE_CONF` | 泡泡 / 手部偵測最低信心值 |
| `IMG_SIZE` | YOLO 推論圖片大小 |
| `SMOOTH_N` | 多幀平滑使用的幀數 |

---

## 支援模式

### 即時攝影機

使用 Gradio Webcam Streaming 即時讀取攝影機畫面。

會即時顯示：

- 水流狀態
- 泡泡狀態
- 手部狀態
- YOLO 偵測框

---

### 圖片偵測

可以上傳單張圖片進行辨識。

圖片模式不使用多幀平滑，直接以該張圖片的辨識結果為準。

---

### 影片偵測

可以上傳：

```text
mp4
mov
avi
```

程式會逐幀進行辨識，並輸出新的偵測結果影片。

影片處理完成後會統計：

```text
有水流的幀數比例
有泡泡的幀數比例
有手的幀數比例
```

目前整體洗手判斷條件為：

```python
bubble_pct >= 40 and hand_pct >= 50
```

---

## 安裝套件

建議先建立 Python 虛擬環境，再安裝：

```bash
pip install ultralytics opencv-python gradio numpy pillow
```

主要套件：

```text
ultralytics
opencv-python
gradio
numpy
Pillow
```

---

## 模型路徑設定

執行前需要先修改程式最上方的模型路徑：

```python
WATER_MODEL_PATH = r"你的水流模型\best.pt"
BUBBLE_MODEL_PATH = r"你的泡泡模型\best.pt"
```

例如：

```python
WATER_MODEL_PATH = r"C:\Project\HWDM_project\models\water\best.pt"
BUBBLE_MODEL_PATH = r"C:\Project\HWDM_project\models\bubble\best.pt"
```

只做模型推論時，主要需要保留訓練完成後的：

```text
best.pt
```

不需要把整個 `runs` 資料夾放進正式系統。

---

## 執行程式

假設主程式名稱為：

```text
app.py
```

執行：

```bash
python app.py
```

Gradio 預設會啟動：

```text
http://localhost:7860
```

程式目前設定：

```python
demo.launch(
    server_name="0.0.0.0",
    server_port=7860,
    share=False,
    inbrowser=True,
)
```

因此啟動後會自動開啟瀏覽器。

---

## 中文字型注意事項

目前程式指定 Windows 微軟正黑體：

```python
"C:/Windows/Fonts/msjh.ttc"
```

如果在 Linux、Docker 或其他作業系統執行，需要修改成該系統存在的中文字型路徑。

---

## 目前系統架構

```text
攝影機 / 圖片 / 影片
        │
        ▼
   infer_frame()
        │
        ├── Water Classification
        │       └── 有水 / 無水
        │
        └── Bubble Detection
                ├── Clean Hand
                └── Soapy Hand
                     │
                     ├── 判斷有沒有手
                     └── 判斷有沒有泡泡
        │
        ▼
   多幀平滑
        │
        ▼
   狀態顯示
        │
        ▼
 Gradio 使用者介面
```

---

## 未來預計擴充

完整版本預計拆分為四個辨識功能：

```text
1. 手部偵測模型
2. 水流偵測模型
3. 泡泡偵測模型
4. 洗手七步驟辨識模型
```

未來架構可改成：

```text
Camera
  │
  ├── Hand Model
  ├── Water Model
  ├── Bubble Model
  └── Seven-Step Model
          │
          ▼
   Washing State Manager
          │
          ▼
      洗手完成判定
```

目前程式已經具備水流、泡泡與基本手部狀態判斷，可作為後續完整洗手監控系統的基礎。

---

## 技術

- Python
- YOLOv8 / Ultralytics
- OpenCV
- Gradio
- NumPy
- Pillow
