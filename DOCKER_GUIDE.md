# 🐳 AI-Invoice Auditor | Ubuntu Server 正式上線指南（內網 + VPN 團隊版）

本指南適用於 **Ubuntu Linux 實體主機／VM（建議 7–15 位同仁透過公司內網或 VPN 連線使用）**，透過 Docker Compose 長駐背景執行、開機自動重啟，並安全隔離公司空白報銷範本與 API 金鑰（不外洩至公開 GitHub）。

---

## 1. Ubuntu Server 前置環境安裝

於公司 Ubuntu Server 依序執行（安裝 Docker Engine 與 Compose plugin）：

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"
newgrp docker
```

下載專案並切換至專案目錄：

```bash
git clone https://github.com/Json105/AI-Invoice-Auditor.git
cd AI-Invoice-Auditor
```

---

## 2. 放入公司空白 Excel 範本與 `.env` 機密設定（不上傳 Git）

1. 將貴公司空白出差報銷單放入已由 `.gitignore` 排除的 `data/templates/` 目錄：
   ```bash
   mkdir -p data/templates
   # 將公司空白 .xlsx 複製或 SCP 上傳至此路徑：
   cp /path/to/your_company_blank_template.xlsx data/templates/company_template.xlsx
   chmod 600 data/templates/company_template.xlsx
   ```

2. 建立正式環境 `.env`（系統會自動載入，權限僅限擁有者可讀）：
   ```bash
   cp .env.example .env
   chmod 600 .env
   openssl rand -hex 32  # 產生高強度隨機密鑰，分別填入下方 JWT 與 ADMIN_SESSION_SECRET
   ```
   編輯 `.env` 重點欄位：
   ```env
   OPENROUTER_API_KEY=你的_OpenRouter_API_Key
   OPENROUTER_MODEL=openrouter/free
   TEMPLATE_XLSX_PATH=data/templates/company_template.xlsx
   ENABLE_DEMO_LOGIN=false
   JWT_SECRET_KEY=<填入剛剛產生的隨機字串1>
   ADMIN_SESSION_SECRET=<填入剛剛產生的隨機字串2>
   DATABASE_URL=sqlite:///data/invoices.db
   ```

---

## 3. 啟動與長駐運行（開機自動啟動）

```bash
docker compose up -d --build
```

確認容器健康狀態（應顯示 `healthy`）：

```bash
docker compose ps
docker compose logs -f --tail=50
```

開放公司內網／VPN 網段防火牆（以常見內網 `192.168.0.0/16` 與 `10.0.0.0/8` 為例）：

```bash
sudo ufw allow from 192.168.0.0/16 to any port 8000 proto tcp
sudo ufw allow from 10.0.0.0/8 to any port 8000 proto tcp
```

同仁連線方式：
- **公司電腦（內網／VPN）**：瀏覽器開啟 `http://<公司Server內網IP>:8000/`
- **管理員後台（建立 7 位同仁帳號）**：`http://<公司Server內網IP>:8000/admin`

> 💡 **上線第一件事**：以預設管理者登入後，立刻前往 `/admin` 修改預設密碼（`admin`、`finance`、`employee`），並建立 7 位同事的專屬帳號；同時確認「系統用量分析」中的模型已鎖定為 `openrouter/free`（非 admin 同仁完全看不到模型設定）。

---

## 4. 出差手機拍照 HTTPS 反向代理（選配・強烈建議）

出差同仁若需用手機瀏覽器直接開啟相機拍照，iOS Safari / Android Chrome 要求站點必須是 **HTTPS**。若內網有 DNS 與憑證，建議搭配 **Caddy**（支援內網 TLS 或公司既有憑證）：

```caddyfile
invoice.company.local {
    tls /etc/certs/company.crt /etc/certs/company.key
    reverse_proxy 127.0.0.1:8000
}
```

---

## 5. 每日自動備份（資料庫與原始發票圖檔）

所有正式資料皆保存在主機端的 `./data`（含 `invoices.db`、原始單據圖檔 `./data/uploads/` 與公司空白範本 `./data/templates/`）。可加入 `crontab -e` 設定每日凌晨 02:30 熱備份：

```cron
30 2 * * * mkdir -p /var/backups/invoice-auditor && sqlite3 /opt/AI-Invoice-Auditor/data/invoices.db ".backup '/var/backups/invoice-auditor/invoices_$(date +\%F).db'" && tar -czf /var/backups/invoice-auditor/uploads_$(date +\%F).tar.gz -C /opt/AI-Invoice-Auditor/data uploads templates
```

---

## 6. 日常維運指令

```bash
# 更新版本（公司範本與資料在 data/ 不受影響）
git pull origin main
docker compose up -d --build

# 僅重啟 / 停止服務
docker compose restart
docker compose down
```
