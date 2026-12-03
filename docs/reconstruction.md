# 桃園國中校園重建紀錄

## 資料與座標

以 WGS84 東經 121.30491°、北緯 24.99633° 為原點。模型的 X 往東，Z 往南，高度以公尺表示。既有導覽平面資料的第二軸往北。轉入平面資料時對 Z 取負值。

- 校界採用內政部國土測繪中心 2025 年 10 月版圖徵 1413，面積約 25,137 平方公尺。採用臺灣政府資料開放授權條款第 1 版。[學校範圍圖](https://data.gov.tw/dataset/174606)
- 屋頂和運動場邊緣由國土測繪中心正射影像描繪。校區圖磚帶有 NLSC2024 浮水印，確切拍攝日未確認。個別圖磚及比對影像記錄在 [survey.json](../assets/survey.json)。
- Esri 影像服務在校區中心的來源資訊為 2025 年 12 月 23 日 WorldView-3。樹影與屋頂投影可能移動可見輪廓。[影像來源資訊](https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/0/query?f=pjson&geometry=121.30491%2C24.99633&geometryType=esriGeometryPoint&inSR=4326&outFields=%2A&returnGeometry=false)
- 樓層依學校 114 學年度圖及 112 學年度發展計畫比對。信義樓的主要量體為三層，兩端標有四樓。四維樓圖上標至五樓，體育館列為三層。[教室位置圖](https://www.tyjh.tyc.edu.tw/uploads/17506632592253x9eeOPB.pdf) · [學校發展計畫](https://www.tyjh.tyc.edu.tw/uploads/1692971258499vDWpITP2.pdf#page=15)
- 四座紅色場地、藍色禁區與圓圈、半戶外球場上部的直柵依校方簡報第 81 頁比對。科學館淺色外牆、黃色欄帶與藍紅色細節見第 68 頁。[運動場照片](https://www.tyjh.tyc.edu.tw/uploads/1680950776177cPaFdbL1.pdf#page=81) · [校舍照片](https://www.tyjh.tyc.edu.tw/uploads/1680950776177cPaFdbL1.pdf#page=68)
- 體育館端牆的石材、淺色立柱、入口及高處牌面依校方校園照片比對。[中正堂照片](https://www.tyjh.tyc.edu.tw/uploads/1542700420360UL4q5XmQ.jpg)

## 重建範圍

WebGL 模型重新描繪環形跑道、北側直跑道和場內四座球場，重建體育館、半戶外球場外觀與科學館。平面圖採用新版校界、各主要屋頂和運動場輪廓。司令台依校慶照片重建雨遮、外露梁、弧形台口及磚台基。WebGL 與相容 3D 使用相同的新版建物與場地輪廓。相容 3D 簡化周邊街廓與植栽。

屋頂外緣與牆腳存在差異。樓高、立面未拍到的區段、球架與標線的精確尺寸仍是估算。校界外的綜合大樓與中福非營利幼兒園依屋頂或平面輪廓提供三層量體，實際外牆材質及門窗待確認。校門、四維樓、和平樓等其餘校舍沿用既有外觀。校園整體外觀相符度仍待以明列的量測項目逐一驗收。

## 重建模型檔

在專案根目錄執行 `python3 tools/build-survey-model.py`，輸出網頁使用的 `assets/survey.glb.gz`。安裝 Blender 後可用 `blender --background --python tools/build-survey-model.py` 額外儲存可編輯的 Blender 檔案。

更新相容 3D 資產時，先安裝開發用套件，再由同一份 GLB 產生精簡幾何。瀏覽器不下載這些套件。

```sh
npm ci --prefix tools
npm --prefix tools run build:compat
```
