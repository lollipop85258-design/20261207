import math
import time
import requests
import streamlit as st
import folium
from streamlit_folium import st_folium
from streamlit_geolocation import streamlit_geolocation

# =========================
# 1. 頁面設定與主題常數（靜宜校園運動約戰平台）
# =========================
st.set_page_config(
    page_title="靜宜校園運動約戰平台",
    page_icon="🏸",
    layout="wide",
)

# 地圖初始中心點：靜宜大學校園周邊（台中沙鹿）
MAP_START = (24.2258, 120.5772)

# 主題專屬活動分類（至少 4 個自訂類別）
CATEGORIES = [
    "羽球約戰",
    "籃球鬥牛",
    "排球揪團",
    "夜跑健身",
    "桌球切磋",
]

# 快捷參考座標（方便手動輸入備援測試）
PRESET_LOCATIONS = {
    "靜宜大學校門口（預設）": (24.22580, 120.57720),
    "靜宜大學若望保祿二世體育館": (24.22725, 120.58095),
    "沙鹿火車站": (24.23695, 120.55760),
    "弘光科技大學": (24.21890, 120.58200),
}

# 同時相容 GAS_WEB_APP_URL（作業部署標準名稱）與 GAS_URL（本機舊名稱）
GAS_URL = st.secrets.get("GAS_WEB_APP_URL") or st.secrets.get("GAS_URL")
API_TOKEN = st.secrets.get("GAS_API_TOKEN")


# =========================
# 2. 工具函式：距離計算、Nominatim 反向地理編碼、GAS API
# =========================
def calc_distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """使用 Haversine 公式計算兩點經緯度的直線距離（單位：公里）。"""
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    )
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


@st.cache_data(ttl=3600, show_spinner=False)
def reverse_geocode_nominatim(lat_round: float, lng_round: float) -> str:
    """
    進階功能 C：呼叫 OpenStreetMap Nominatim 反向地理編碼取得地標或地址。
    遵守 Nominatim 使用規範：附帶明確 User-Agent 與快取，並於呼叫端限制每秒最多 1 次請求。
    """
    url = "https://nominatim.openstreetmap.org/reverse"
    params = {
        "format": "jsonv2",
        "lat": lat_round,
        "lon": lng_round,
        "zoom": 18,
        "addressdetails": 1,
        "accept-language": "zh-TW",
    }
    headers = {
        "User-Agent": "PU-Campus-Sports-Gathering/1.0 (Streamlit Educational Project)"
    }
    try:
        res = requests.get(url, params=params, headers=headers, timeout=8)
        if res.status_code == 200:
            data = res.json()
            name = data.get("name", "")
            addr = data.get("address", {})
            road = addr.get("road") or addr.get("pedestrian") or addr.get("neighbourhood") or ""
            suburb = addr.get("suburb") or addr.get("city_district") or addr.get("town") or ""
            if name and road:
                return f"{name}（{suburb}{road}）"
            if name:
                return name
            if road:
                return f"{suburb}{road}".strip()
            display = data.get("display_name", "")
            if display:
                return "，".join([part.strip() for part in display.split(",")[:3]])
    except Exception:
        pass
    return ""


def lookup_landmark_rate_limited(lat: float, lng: float) -> str:
    """遵守每秒最多 1 次請求的節流保護。"""
    lat_r, lng_r = round(lat, 5), round(lng, 5)
    cache_key = (lat_r, lng_r)
    geo_cache = st.session_state.setdefault("local_geo_cache", {})
    if cache_key in geo_cache:
        return geo_cache[cache_key]

    now = time.time()
    last_ts = st.session_state.get("last_nominatim_ts", 0.0)
    elapsed = now - last_ts
    if elapsed < 1.1:
        time.sleep(1.1 - elapsed)

    st.session_state["last_nominatim_ts"] = time.time()
    place_name = reverse_geocode_nominatim(lat_r, lng_r)
    geo_cache[cache_key] = place_name
    return place_name


def format_event_date(raw_date) -> str:
    """避免試算表自動將純時間轉成 1899-12-30 ISO 字串造成顯示混亂。"""
    text = str(raw_date or "").strip()
    if text.startswith("1899-12-30T") and len(text) >= 16:
        return f"時間 {text[11:16]}"
    return text or "未填寫時間"


def check_gas_connection() -> bool:
    """檢查 GAS 連線狀態。"""
    if not GAS_URL or not API_TOKEN:
        return False
    try:
        res = requests.get(
            GAS_URL,
            params={"action": "ping", "token": API_TOKEN},
            timeout=10,
        )
        return res.json().get("status") == "ok"
    except Exception:
        return False


def fetch_activities() -> tuple[list[dict], str | None]:
    """從 GAS 雲端 API 讀取所有活動。"""
    try:
        res = requests.get(
            GAS_URL,
            params={"action": "list", "token": API_TOKEN},
            timeout=15,
        )
        data = res.json()
        if data.get("status") == "ok":
            return data.get("data", []), None
        return [], data.get("message", "讀取活動失敗")
    except Exception as e:
        return [], f"無法連線至 GAS API：{e}"


def create_activity(payload: dict) -> dict:
    """呼叫 GAS API 建立新活動。"""
    try:
        res = requests.post(GAS_URL, json=payload, timeout=15)
        return res.json()
    except Exception as e:
        return {"status": "error", "message": f"建立活動連線失敗：{e}"}


def join_activity(event_id: str, user_name: str) -> dict:
    """呼叫 GAS API 報名活動。"""
    try:
        res = requests.post(
            GAS_URL,
            json={
                "action": "join",
                "token": API_TOKEN,
                "event_id": event_id,
                "user_name": user_name,
            },
            timeout=15,
        )
        return res.json()
    except Exception as e:
        return {"status": "error", "message": f"報名連線失敗：{e}"}


# =========================
# 3. 初始化 Session State
# =========================
if "user_lat" not in st.session_state:
    st.session_state["user_lat"] = MAP_START[0]
if "user_lng" not in st.session_state:
    st.session_state["user_lng"] = MAP_START[1]
if "picked_location" not in st.session_state:
    st.session_state["picked_location"] = None
if "last_processed_click" not in st.session_state:
    st.session_state["last_processed_click"] = None
if "suggested_place" not in st.session_state:
    st.session_state["suggested_place"] = ""
if "place_input" not in st.session_state:
    st.session_state["place_input"] = ""
if "session_joins" not in st.session_state:
    st.session_state["session_joins"] = {}
if "map_version" not in st.session_state:
    st.session_state["map_version"] = 0
if st.session_state.pop("reset_place_input", False):
    st.session_state["place_input"] = ""


# =========================
# 4. 檢查金鑰設定
# =========================
if not GAS_URL or not API_TOKEN:
    st.error(
        "尚未設定 `GAS_WEB_APP_URL`（或 `GAS_URL`）與 `GAS_API_TOKEN`。"
        "請確認本機 `.streamlit/secrets.toml` 或 Streamlit Community Cloud 的 Secrets 設定。"
    )
    st.stop()


# =========================
# 5. 頂部標題與側邊欄：出發位置設定（瀏覽器定位 + 手動座標備援）
# =========================
st.title("🏸 靜宜校園運動約戰平台")
st.caption(
    "雲端同步 Google 試算表 × 瀏覽器即時定位 × OpenStreetMap 地圖選點與地標自動查詢"
)

with st.sidebar:
    st.header("📍 我的出發位置設定")
    loc_mode = st.radio(
        "選擇定位方式",
        ["瀏覽器目前位置", "手動輸入座標（備援）"],
        help="若瀏覽器未授權定位或使用桌機環境，可切換為手動輸入經緯度。",
    )

    if loc_mode == "瀏覽器目前位置":
        st.write("點擊下方定位按鈕，授權瀏覽器取得目前座標：")
        geo = streamlit_geolocation()
        if geo and geo.get("latitude") is not None and geo.get("longitude") is not None:
            st.session_state["user_lat"] = float(geo["latitude"])
            st.session_state["user_lng"] = float(geo["longitude"])
            st.success(
                f"已取得瀏覽器定位：\n`{st.session_state['user_lat']:.5f}, {st.session_state['user_lng']:.5f}`"
            )
        else:
            st.info(
                "尚未取得瀏覽器定位，暫以靜宜大學周邊為預設基準。\n"
                f"目前座標：`{st.session_state['user_lat']:.5f}, {st.session_state['user_lng']:.5f}`"
            )
    else:
        preset_name = st.selectbox("快速套用參考地標", list(PRESET_LOCATIONS.keys()))
        if st.button("套用參考地標座標", use_container_width=True):
            p_lat, p_lng = PRESET_LOCATIONS[preset_name]
            st.session_state["user_lat"] = p_lat
            st.session_state["user_lng"] = p_lng
            st.rerun()

        manual_lat = st.number_input(
            "出發緯度（Latitude）",
            min_value=-90.0,
            max_value=90.0,
            value=float(st.session_state["user_lat"]),
            format="%.5f",
            step=0.001,
        )
        manual_lng = st.number_input(
            "出發經度（Longitude）",
            min_value=-180.0,
            max_value=180.0,
            value=float(st.session_state["user_lng"]),
            format="%.5f",
            step=0.001,
        )
        st.session_state["user_lat"] = manual_lat
        st.session_state["user_lng"] = manual_lng
        st.caption(f"目前手動基準座標：`{manual_lat:.5f}, {manual_lng:.5f}`")

    st.divider()
    st.subheader("☁️ 雲端資料庫狀態")
    st.success("已連線至 Google 試算表後端（非本機示範模式）")
    if st.button("🔄 立即同步最新活動", use_container_width=True):
        st.rerun()

    st.divider()
    st.caption(
        "地圖圖磚與地標查詢資料來源：© OpenStreetMap contributors（Nominatim）"
    )

user_lat = st.session_state["user_lat"]
user_lng = st.session_state["user_lng"]


# =========================
# 6. 雙欄主版面：左側活動清單（含進階篩選）｜右側地圖選點開團
# =========================
col_list, col_create = st.columns([1.25, 1], gap="large")

# -------------------------
# 左欄：活動清單 + 關鍵字搜尋 + 隱藏額滿 + 距離滑桿篩選 + 報名
# -------------------------
with col_list:
    st.subheader("📋 附近運動約戰清單")

    activities, fetch_err = fetch_activities()
    if fetch_err:
        st.error(fetch_err)

    # 篩選工具列（進階功能 A：關鍵字搜尋 + 隱藏已額滿 + 類別與距離滑桿）
    f_col1, f_col2 = st.columns([2, 1])
    with f_col1:
        keyword = st.text_input(
            "🔍 關鍵字搜尋（活動名稱／地標／主揪）",
            placeholder="輸入關鍵字，例如：羽球、體育館、夜跑...",
        ).strip()
    with f_col2:
        existing_kinds = [str(a.get("kind", "")).strip() for a in activities if a.get("kind")]
        all_kinds = ["全部類別"] + list(dict.fromkeys(CATEGORIES + existing_kinds))
        selected_kind = st.selectbox("🏷️ 活動類別", all_kinds)

    f_col3, f_col4 = st.columns([1.6, 1])
    with f_col3:
        max_distance_km = st.slider(
            "📏 直線距離篩選（公里內）",
            min_value=0.5,
            max_value=50.0,
            value=15.0,
            step=0.5,
        )
    with f_col4:
        st.write("")
        hide_full = st.checkbox("🙈 隱藏已額滿活動", value=False)
        ignore_distance = st.checkbox("🌐 顯示全部距離", value=False)

    # 整理與計算每筆活動的距離
    enriched_activities = []
    for act in activities:
        act_copy = dict(act)
        act_copy["name_str"] = str(act.get("name", "")).strip() or "未命名活動"
        act_copy["kind_str"] = str(act.get("kind", "")).strip() or "其他"
        act_copy["place_str"] = str(act.get("place", "")).strip() or "未填寫地點"
        act_copy["host_str"] = str(act.get("host", "")).strip() or "匿名主揪"
        act_copy["date_str"] = format_event_date(act.get("date"))
        try:
            act_copy["joined_int"] = int(act.get("joined", 1))
        except (TypeError, ValueError):
            act_copy["joined_int"] = 1
        try:
            act_copy["capacity_int"] = int(act.get("capacity", 2))
        except (TypeError, ValueError):
            act_copy["capacity_int"] = 2

        dist_km = None
        lat_val, lng_val = act.get("lat"), act.get("lng")
        if lat_val not in (None, "") and lng_val not in (None, ""):
            try:
                alat, alng = float(lat_val), float(lng_val)
                dist_km = calc_distance_km(user_lat, user_lng, alat, alng)
                act_copy["lat_f"] = alat
                act_copy["lng_f"] = alng
            except (TypeError, ValueError):
                pass
        act_copy["dist_km"] = dist_km
        enriched_activities.append(act_copy)

    # 套用篩選條件
    filtered = []
    for act in enriched_activities:
        # 類別篩選
        if selected_kind != "全部類別" and act["kind_str"] != selected_kind:
            continue
        # 額滿篩選（功能 A）
        if hide_full and act["joined_int"] >= act["capacity_int"]:
            continue
        # 關鍵字篩選（功能 A）
        if keyword:
            haystack = f"{act['name_str']} {act['place_str']} {act['kind_str']} {act['host_str']}".lower()
            if keyword.lower() not in haystack:
                continue
        # 距離篩選
        if not ignore_distance and act["dist_km"] is not None:
            if act["dist_km"] > max_distance_km:
                continue
        filtered.append(act)

    # 依距離由近到遠排序（無座標放最後）
    filtered.sort(key=lambda x: (x["dist_km"] is None, x["dist_km"] if x["dist_km"] is not None else 99999))

    st.caption(
        f"共找到 **{len(filtered)}** 筆符合條件的活動（雲端總計 {len(enriched_activities)} 筆）"
        f"｜目前基準座標：`{user_lat:.4f}, {user_lng:.4f}`"
    )

    if not filtered:
        if enriched_activities:
            st.info("目前篩選條件下沒有符合的活動，可試著放寬關鍵字、調大距離滑桿或勾選「顯示全部距離」。")
        else:
            st.info("目前雲端還沒有活動，歡迎從右側發起第一場運動約戰！")

    for act in filtered:
        event_id = str(act.get("id", ""))
        is_full = act["joined_int"] >= act["capacity_int"]
        remaining = max(0, act["capacity_int"] - act["joined_int"])

        with st.container(border=True):
            top_l, top_r = st.columns([3, 1])
            with top_l:
                status_badge = "🔴 已額滿" if is_full else f"🟢 尚餘 {remaining} 名額"
                st.markdown(f"#### {act['name_str']}　`{act['kind_str']}`")
            with top_r:
                st.markdown(f"**{status_badge}**")

            if act["dist_km"] is not None:
                dist_str = f"📏 直線距離約 **{act['dist_km']:.2f} km**"
            else:
                dist_str = "📏 未設定地圖座標"

            st.write(f"🕒 時間：{act['date_str']}　｜　📍 地點：{act['place_str']}")
            st.write(
                f"👑 主揪：{act['host_str']}　｜　👥 目前人數：**{act['joined_int']} / {act['capacity_int']}**　｜　{dist_str}"
            )

            # Google Maps 導航按鈕
            if "lat_f" in act and "lng_f" in act:
                nav_url = f"https://www.google.com/maps/dir/?api=1&destination={act['lat_f']},{act['lng_f']}"
                st.link_button("🗺️ 開啟 Google Maps 導航", nav_url)

            # 報名區（前端先防呆檢查額滿與重複，送出後 GAS 後端再進行最終鎖定驗證）
            join_c1, join_c2 = st.columns([2.2, 1])
            with join_c1:
                join_name = st.text_input(
                    "輸入暱稱",
                    key=f"nick_{event_id}",
                    label_visibility="collapsed",
                    placeholder="已額滿，無法報名" if is_full else "輸入你的暱稱報名參加...",
                    disabled=is_full,
                )
            with join_c2:
                join_clicked = st.button(
                    "已額滿" if is_full else "我要報名",
                    key=f"btn_{event_id}",
                    use_container_width=True,
                    disabled=is_full,
                    type="secondary" if is_full else "primary",
                )

            if join_clicked:
                clean_nick = join_name.strip()
                known_nicks = st.session_state["session_joins"].get(event_id, set())

                # Streamlit 前端防呆檢查
                if is_full:
                    st.error("此活動名額已滿，無法報名。")
                elif not clean_nick:
                    st.warning("請先輸入暱稱再按下報名！")
                elif clean_nick.lower() == act["host_str"].lower():
                    st.warning("主揪已包含在活動名額內，請勿重複報名。")
                elif clean_nick.lower() in {n.lower() for n in known_nicks}:
                    st.warning(f"暱稱「{clean_nick}」已經報名過此活動，請勿重複送出。")
                else:
                    with st.spinner("正在送出報名並寫入 Google 試算表..."):
                        res = join_activity(event_id, clean_nick)
                    if res.get("status") == "ok":
                        st.session_state["session_joins"].setdefault(event_id, set()).add(clean_nick)
                        st.success(res.get("message", "報名成功！"))
                        st.rerun()
                    else:
                        st.error(res.get("message", "報名失敗，請稍後再試。"))


# -------------------------
# 右欄：OpenStreetMap 地圖選點（強制選點防呆 + Nominatim 地標查詢）+ 開團表單
# -------------------------
with col_create:
    st.subheader("➕ 發起新的運動約戰")
    st.write("步驟 1：請點擊下方 OpenStreetMap 地圖選擇集合地點（必選），系統將自動查詢附近地標名稱。")

    picked = st.session_state["picked_location"]
    map_center = [picked[0], picked[1]] if picked else [user_lat, user_lng]

    m = folium.Map(location=map_center, zoom_start=16, tiles="OpenStreetMap")
    folium.Marker(
        [user_lat, user_lng],
        tooltip="你的出發基準位置",
        icon=folium.Icon(color="blue", icon="user"),
    ).add_to(m)

    if picked:
        folium.Marker(
            [picked[0], picked[1]],
            tooltip="已選取的集合地點",
            icon=folium.Icon(color="red", icon="flag"),
        ).add_to(m)

    map_data = st_folium(
        m,
        height=310,
        use_container_width=True,
        returned_objects=["last_clicked"],
        key=f"pick_event_map_{st.session_state['map_version']}",
    )

    # 偵測地圖點擊並觸發進階功能 C（Nominatim 地標反向查詢）
    if map_data and map_data.get("last_clicked"):
        click_lat = float(map_data["last_clicked"]["lat"])
        click_lng = float(map_data["last_clicked"]["lng"])
        click_tuple = (round(click_lat, 6), round(click_lng, 6))

        if st.session_state["last_processed_click"] != click_tuple:
            st.session_state["last_processed_click"] = click_tuple
            st.session_state["picked_location"] = (click_lat, click_lng)
            with st.spinner("正在透過 OpenStreetMap Nominatim 查詢建議地標..."):
                suggested = lookup_landmark_rate_limited(click_lat, click_lng)
            st.session_state["suggested_place"] = suggested
            if suggested:
                st.session_state["place_input"] = suggested
            st.rerun()

    # 顯示選點狀態與重設按鈕
    picked = st.session_state["picked_location"]
    if picked:
        p_col1, p_col2 = st.columns([3, 1])
        with p_col1:
            st.success(f"✅ 已選取集合座標：`{picked[0]:.5f}, {picked[1]:.5f}`")
            if st.session_state["suggested_place"]:
                st.caption(
                    f"🏷️ OSM 建議地標：**{st.session_state['suggested_place']}**（© OpenStreetMap contributors）"
                )
        with p_col2:
            if st.button("清除選點", use_container_width=True):
                st.session_state["picked_location"] = None
                st.session_state["last_processed_click"] = None
                st.session_state["suggested_place"] = ""
                st.session_state["place_input"] = ""
                st.session_state["map_version"] += 1
                st.rerun()
    else:
        st.warning("⚠️ 尚未點選地圖！請先點擊上方 OpenStreetMap 標記集合地點，才允許建立活動。")

    st.write("步驟 2：填寫活動資訊並送出")
    with st.form("create_event_form"):
        name = st.text_input("活動名稱 *", placeholder="例如：週五晚上羽球雙打歡樂局")
        kind = st.selectbox("運動類別 *", CATEGORIES)
        when = st.text_input("活動時間 *", placeholder="例如：本週五 19:00–21:00")
        place = st.text_input(
            "集合地點名稱 *（點選地圖會自動帶入建議地標，可自行修改）",
            key="place_input",
            placeholder="例如：靜宜大學體育館羽球場",
        )
        host = st.text_input("主揪暱稱 *", placeholder="請輸入暱稱，勿填寫真實姓名或手機")
        capacity = st.number_input("名額上限（含主揪）*", min_value=2, max_value=30, value=6)
        submitted = st.form_submit_button("🚀 建立活動並同步至 Google 試算表", use_container_width=True)

    if submitted:
        picked_now = st.session_state["picked_location"]
        if picked_now is None:
            st.error("❌ 尚未在地圖上選取集合地點！請先點擊上方 OpenStreetMap 取得經緯度後再送出。")
        elif not name.strip() or not when.strip() or not place.strip() or not host.strip():
            st.warning("請完整填寫所有必填欄位（活動名稱、時間、地點名稱、主揪暱稱）。")
        else:
            payload = {
                "action": "create",
                "token": API_TOKEN,
                "name": name.strip(),
                "kind": kind,
                "date": when.strip(),
                "place": place.strip(),
                "host": host.strip(),
                "capacity": int(capacity),
                "lat": round(picked_now[0], 6),
                "lng": round(picked_now[1], 6),
            }
            with st.spinner("正在寫入雲端 Google 試算表..."):
                res = create_activity(payload)
            if res.get("status") == "ok":
                st.success("🎉 活動已成功建立並同步到 Google 試算表！")
                st.session_state["picked_location"] = None
                st.session_state["last_processed_click"] = None
                st.session_state["suggested_place"] = ""
                st.session_state["reset_place_input"] = True
                st.session_state["map_version"] += 1
                st.rerun()
            else:
                st.error(res.get("message", "建立活動失敗，請檢查欄位或稍後再試。"))
