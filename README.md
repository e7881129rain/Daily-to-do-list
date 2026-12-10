# 本機行程／待辦／續約到期提醒小工具

完全離線、零外部套件依賴的本機提醒工具（支援 **Windows** 與 **macOS**）。使用 `reminders.csv` 儲存資料（支援 Excel 直接開啟編輯），搭配系統排程發送原生桌面通知，並提供圖形化操作介面。

## 圖形化操作介面（GUI）

- **Windows**：點兩下 `start_gui.bat`（或執行 `pythonw gui.py`）
- **macOS**：先執行一次 `chmod +x start_gui.command`，之後點兩下 `start_gui.command`（或執行 `python3 gui.py`）
- 支援：**新增、編輯、刪除、標記完成／推進下期、延後 3 天、暫停／恢復**，以及一鍵匯入行事曆。

## 常用終端機指令（CLI）

- **查看今日到期與即將到期摘要**：
  ```bash
  python remind.py check
  ```
- **週報摘要**（已過期、本週 0–7 天、下週 8–14 天）：
  ```bash
  python remind.py summary
  ```
- **列出未來 30 天內項目**（可加上 `--days 7`、`--category 繳費` 或 `--all`）：
  ```bash
  python remind.py list
  ```
- **快速新增項目**：
  ```bash
  python remind.py add "電信費繳費" --date 2026-12-15 --category 繳費 --repeat monthly --remind 3
  ```
- **標記完成**（`monthly` / `yearly` 週期項目會自動推進至下一期）：
  ```bash
  python remind.py done 1
  ```
- **延後到期日**：
  ```bash
  python remind.py snooze 2 3
  ```
- **暫停／恢復提醒**：
  ```bash
  python remind.py pause 2
  python remind.py resume 2
  ```
- **手動觸發桌面通知測試**：
  ```bash
  python remind.py notify
  ```

## 匯入外部行事曆（支援 CLI 與 GUI 按鈕）

- **從 `.ics` 檔匯入**（Windows / Mac 通用、完全離線）：
  ```bash
  python remind.py import-ics my_cal.ics
  ```
- **從 macOS 內建「行事曆」App 抓取**（僅限 Mac）：
  ```bash
  python3 remind.py import-mac-cal --days 30
  ```
- **從 Google Calendar 抓取**：
  - **GUI 一鍵登入授權**：將 Google Cloud Console 下載的 `credentials.json` 放到本資料夾，在介面點擊「匯入 Google 行事曆 → Google 登入授權並匯入」即可自動開啟瀏覽器授權。
  - **CLI / 手動 Token**：
    ```bash
    python remind.py import-gcal --days 30 --token <YOUR_ACCESS_TOKEN>
    ```
    （Token 也可存於 `.gcal_token.txt`）

## 設定自動排程（每天 09:00 與登入時）

### Windows（工作排程器）
在 PowerShell 執行：
```powershell
.\setup_scheduler.ps1
```
移除排程：
```powershell
.\remove_scheduler.ps1
```

### macOS（launchd）
在終端機執行：
```bash
chmod +x setup_mac.sh remove_mac.sh
./setup_mac.sh
```
移除排程：
```bash
./remove_mac.sh
```
