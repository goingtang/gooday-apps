# 好日子創意所（Gooday Creative）網站

GitHub Pages 網站：https://goingtang.github.io/gooday-apps/

| 路徑 | 內容 |
|---|---|
| `index.html` | 開發者首頁 |
| `petpal/index.html` | PetPal 支援頁（常見問題） |
| `petpal/privacy.html` | PetPal 隱私權政策（商店上架使用） |
| `petpal/data/tw-pets.json` | 店家名冊資料（農業部公開資料，App 會下載） |
| `caresync/index.html` | 孝親合作支援頁（常見問題） |
| `caresync/privacy.html` | 孝親合作隱私權政策（商店上架使用） |
| `caresync/terms.html` | 孝親合作使用條款 |
| `medbuddy/index.html` | 藥伴宣傳頁（Claude Design 匯出；外層 head 補上分享標籤與 App Store 橫幅） |
| `medbuddy/og-image.png` | 藥伴分享預覽圖（1200×630） |
| `medbuddy/articles/` | 藥伴「照顧筆記」：每天 18:20 從 `_queue/` 發佈一篇圖文文章（用藥安全、照顧指南、使用教學、情境示範），由 `.github/workflows/medbuddy-articles.yml` 執行 `scripts/build-medbuddy-articles.py`；佇列由 Claude 排程每週日補 7 篇 |
| `bucketguard/index.html` | BucketGuard 存錢桶管家支援頁 |
| `bucketguard/privacy.html`、`privacy-en.html` | BucketGuard 隱私權政策（商店上架使用） |
| `bucketguard/terms.html` | BucketGuard 使用條款 |
| `bucket/index.html` | BucketGuard 宣傳頁（「最新文章」區塊在 `<!-- bucket-articles:start/end -->` 標記之間，由腳本自動更新；重新上傳宣傳頁後，下次發佈會自動補回） |
| `bucket/articles/` | BucketGuard「存錢筆記」：每天 12:10 從 `_queue/` 發佈一篇圖文文章（情境示範、功能教學、理財觀念），由 `.github/workflows/bucket-articles.yml` 執行 `scripts/build-bucket-articles.py`；佇列用完要請 Claude 補寫 |
| `AIStock/index.html` | 定額存股宣傳頁（App Store 與網頁版下載連結） |
| `AIStock/og-image.png` | 定額存股分享預覽圖 |
| `AIStock/articles/` | 定額存股「存股筆記」：每日存股快報（交易日 08:40 自動發佈）與使用案例（週六自動發佈，佇列在 `_queue/`），由 `.github/workflows/aistock-articles.yml` 執行 `scripts/build-aistock-articles.py` |

店家名冊每月 2 日由 `.github/workflows/tw-pets.yml` 自動更新（`scripts/build-tw-pets.py`）。下載失敗或筆數異常時不會覆蓋舊資料。

資料來源：農業部「獸醫師(佐)開業執照」「合法特定寵物業名單」，依政府資料開放授權條款－第 1 版使用。寵物業者的負責人與專任人員姓名不收錄。
