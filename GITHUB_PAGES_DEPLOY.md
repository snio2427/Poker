# 上傳 GitHub Pages 與手機攝影讀牌使用指南

專案已整理好可直接發布至 **GitHub Pages** 的靜態檔案資料夾 `docs/`（內含離線 PWA 快取與手機後鏡頭即時辨識功能）。

---

## 方法一：免指令！直接在 GitHub 網頁上傳 `docs/` 內容（最快）
1. 登入 GitHub，點右上角 **`+` → `New repository`**，名稱可取 `poker-ev`（設為 **Public**），點 **Create repository**。
2. 點頁面中的 **`uploading an existing file`**。
3. 打開本專案的 **`docs/`** 資料夾，把裡面的**所有檔案**（`index.html`、`styles.css`、`engine.js`、`worker.js`、`screenshot_reader.js`、`app.js`、`manifest.json`、`sw.js`、`icon.svg`、`poker_standalone.html`、`.nojekyll`）全選拖曳上傳後，點 **Commit changes**。
4. 進入該 Repository 的 **Settings → Pages**：
   - **Source** 選 `Deploy from a branch`
   - **Branch** 選 `main`，資料夾選 `/ (root)` → 按 **Save**。
5. 等待約 1 分鐘重新整理頁面，上方就會出現您的專屬 HTTPS 網址：`https://<您的帳號>.github.io/poker-ev/`。

---

## 方法二：用 Git 推送整個專案（自動透過 `docs/` 發布）
若您把整個 `Poker` 資料夾推上 GitHub `main` 分支：
- 方式 A：在 Repository **Settings → Pages → Branch** 選擇 `main` / `/docs` 按 **Save**。
- 方式 B：或選擇 **Source: `GitHub Actions`**，專案內附的 `.github/workflows/pages.yml` 會自動部署 `./docs`。

---

## 手機安裝 PWA 與「攝影讀牌」使用步驟
1. 用 **iPhone Safari** 或 **Android Chrome** 開啟您的 `https://<帳號>.github.io/poker-ev/` 網址。
2. **加入主畫面（離線使用）**：
   - **iPhone**：點底部「分享」→「加入主畫面」。
   - **Android**：點右上角選單 →「安裝應用程式 / 加到主畫面」。
3. **手機攝影分辨牌面**：
   - 點頂部 **`📷 攝影讀牌`** → **`📹 開啟後鏡頭`**（首次需允許瀏覽器使用相機權限）。
   - 將實體撲克牌或另一台螢幕的牌面對準畫面上的藍色對齊框（或選下方槽位用手指拖曳調整框線位置，點 **`📏 對齊公牌`** 自動等距排列 5 張公牌）。
   - 點 **`📸 拍照鎖定辨識`**（或開啟 **`⚡ 即時連拍辨識`**）。
   - 第一次使用該副撲克牌時，在下方列表點 **`標記牌`** 錄入點數與花色（錄滿 13 種點數與 4 種花色後即可辨識整副 52 張牌，設定會保存於手機中）。
   - 辨識完成後點 **`✅ 套用辨識牌面到牌桌並計算 EV`** 即可立刻算出最佳打法與勝率樹！
