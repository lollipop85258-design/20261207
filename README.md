# 🏸 靜宜校園運動約戰平台

結合 **Google 試算表 + Google Apps Script (GAS) API + Streamlit + OpenStreetMap** 打造的雲端運動揪團與約戰平台。

## 主要功能

- **雲端即時同步**：透過 GAS Web App 與 Token 驗證讀寫 Google 試算表（`Events` / `Joins`），無本機示範模式。
- **出發位置定位與備援**：支援瀏覽器定位授權（`streamlit-geolocation`），並提供手動座標輸入與校園周邊參考地標備援。
- **OpenStreetMap 地圖選點開團**：強制於地圖點擊聚會地點取得經緯度後才允許送出建立活動。
- **直線距離計算與導航**：以 Haversine 公式計算使用者與各活動的直線距離（公里），提供距離滑桿篩選與 Google Maps 一鍵導航連結。
- **進階加分功能**：
  - **功能 A**：關鍵字即時搜尋（活動名稱／地標／類別／主揪）與「隱藏已額滿活動」篩選。
  - **功能 C**：串接 OpenStreetMap Nominatim 反向地理編碼（遵守每秒最多 1 次請求、自訂 `User-Agent` 與 `© OpenStreetMap contributors` 署名規範），點擊地圖後自動帶入建議地標。

## 本機執行方式

1. 安裝相依套件：
   ```bash
   pip install -r requirements.txt
   ```
2. 在 `.streamlit/secrets.toml` 設定私密參數（此檔已加入 `.gitignore`，請勿上傳）：
   ```toml
   GAS_WEB_APP_URL = "你的 GAS /exec 網址"
   GAS_API_TOKEN = "你的高強度 API Token"
   ```
3. 啟動應用程式：
   ```bash
   streamlit run app.py
   ```
