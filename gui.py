#!/usr/bin/env python3
"""Cross-platform Tkinter GUI for Daily To-Do & Renewal Reminder."""

from __future__ import annotations

import datetime as dt
import sys
import tkinter as tk
import webbrowser
from types import SimpleNamespace
from tkinter import filedialog, messagebox, ttk

import remind


class ReminderApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("每日待辦與續約到期提醒")
        self.geometry("960x560")
        self.minsize(780, 460)

        self.filter_var = tk.StringVar(value="active")
        self._build_ui()
        self.refresh_table()

    def _build_ui(self) -> None:
        top = ttk.Frame(self, padding=10)
        top.pack(fill=tk.X)

        ttk.Label(top, text="顯示模式：").pack(side=tk.LEFT)
        for text, val in [
            ("進行中", "active"),
            ("僅看需提醒", "due"),
            ("全部項目", "all"),
        ]:
            ttk.Radiobutton(
                top,
                text=text,
                value=val,
                variable=self.filter_var,
                command=self.refresh_table,
            ).pack(side=tk.LEFT, padx=4)

        ttk.Button(top, text="重新整理", command=self.refresh_table).pack(side=tk.RIGHT)
        ttk.Button(top, text="＋ 新增項目", command=self.open_add_dialog).pack(
            side=tk.RIGHT, padx=6
        )

        mid = ttk.Frame(self)
        mid.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 8))

        cols = ("id", "urgency", "category", "title", "due_date", "repeat", "status", "notes")
        self.tree = ttk.Treeview(mid, columns=cols, show="headings", selectmode="browse")
        headers = {
            "id": ("#", 45),
            "urgency": ("急迫度", 105),
            "category": ("分類", 80),
            "title": ("項目名稱", 200),
            "due_date": ("到期日", 100),
            "repeat": ("週期", 75),
            "status": ("狀態", 70),
            "notes": ("備註", 180),
        }
        for col, (label, width) in headers.items():
            self.tree.heading(col, text=label)
            self.tree.column(col, width=width, anchor=tk.W)

        scrollbar = ttk.Scrollbar(mid, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        bottom = ttk.Frame(self, padding=(10, 0, 10, 10))
        bottom.pack(fill=tk.X, side=tk.BOTTOM)

        row1 = ttk.Frame(bottom)
        row1.pack(fill=tk.X, pady=(0, 6))
        ttk.Button(row1, text="編輯", command=self.edit_selected).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        ttk.Button(row1, text="刪除", command=self.delete_selected).pack(
            side=tk.LEFT, padx=(0, 12)
        )
        ttk.Button(row1, text="標記完成 / 推進下期", command=self.mark_done).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        ttk.Button(row1, text="延後 3 天", command=lambda: self.snooze_selected(3)).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        ttk.Button(row1, text="暫停 / 恢復", command=self.toggle_pause).pack(
            side=tk.LEFT
        )

        row2 = ttk.Frame(bottom)
        row2.pack(fill=tk.X)
        ttk.Label(row2, text="行事曆匯入：").pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(row2, text="匯入 .ics", command=self.import_ics_gui).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        if sys.platform == "darwin":
            ttk.Button(row2, text="匯入 Mac 行事曆", command=self.import_mac_gui).pack(
                side=tk.LEFT, padx=(0, 6)
            )
        ttk.Button(row2, text="匯入 Google 行事曆", command=self.import_gcal_gui).pack(
            side=tk.LEFT
        )

    def refresh_table(self) -> None:
        for item in self.tree.get_children():
            self.tree.delete(item)

        today = dt.date.today()
        mode = self.filter_var.get()
        rows_to_show = []

        for row in remind.load_reminders():
            status = row.get("status", "active").strip().lower()
            if mode in ("active", "due") and status != "active":
                continue
            try:
                due_date = remind.parse_date(row["due_date"])
                remind_days = int(row.get("remind_days") or 3)
            except ValueError:
                continue

            delta = (due_date - today).days
            if mode == "due" and delta > remind_days:
                continue

            priority, urgency = remind.classify_urgency(delta)
            rows_to_show.append((priority, due_date, row, urgency))

        rows_to_show.sort(key=lambda x: (x[0], x[1], x[2].get("id", "")))
        for _, _, row, urgency in rows_to_show:
            self.tree.insert(
                "",
                tk.END,
                values=(
                    row.get("id", "").strip(),
                    urgency,
                    row.get("category", "").strip() or "一般",
                    row.get("title", "").strip(),
                    row.get("due_date", "").strip(),
                    row.get("repeat", "none").strip(),
                    row.get("status", "active").strip(),
                    row.get("notes", "").strip(),
                ),
            )

    def _selected_id(self) -> str | None:
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("提示", "請先在清單中選取一個項目。")
            return None
        return str(self.tree.item(sel[0], "values")[0])

    def mark_done(self) -> None:
        target_id = self._selected_id()
        if not target_id:
            return
        ok, msg = remind.advance_or_complete(target_id)
        if not ok:
            messagebox.showerror("錯誤", msg)
        self.refresh_table()

    def snooze_selected(self, days: int) -> None:
        target_id = self._selected_id()
        if not target_id:
            return
        ok, msg = remind.snooze_item(target_id, days)
        if not ok:
            messagebox.showerror("錯誤", msg)
        self.refresh_table()

    def toggle_pause(self) -> None:
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("提示", "請先在清單中選取一個項目。")
            return
        values = self.tree.item(sel[0], "values")
        target_id = str(values[0])
        cur_status = str(values[6]).strip().lower()
        new_status = "active" if cur_status == "paused" else "paused"
        ok, msg = remind.set_item_status(target_id, new_status)
        if not ok:
            messagebox.showerror("錯誤", msg)
        self.refresh_table()

    def open_add_dialog(self) -> None:
        self._open_item_dialog(edit_id=None)

    def edit_selected(self) -> None:
        target_id = self._selected_id()
        if not target_id:
            return
        self._open_item_dialog(edit_id=target_id)

    def delete_selected(self) -> None:
        target_id = self._selected_id()
        if not target_id:
            return
        if not messagebox.askyesno("確認刪除", f"確定要刪除編號 #{target_id} 的項目嗎？"):
            return
        rows = remind.load_reminders()
        new_rows = [r for r in rows if r.get("id", "").strip() != target_id]
        remind.save_reminders(new_rows)
        self.refresh_table()

    def _open_item_dialog(self, edit_id: str | None) -> None:
        existing_row: dict[str, str] | None = None
        if edit_id is not None:
            for r in remind.load_reminders():
                if r.get("id", "").strip() == edit_id:
                    existing_row = r
                    break
            if existing_row is None:
                messagebox.showerror("錯誤", f"找不到編號 #{edit_id} 的項目。")
                return

        win = tk.Toplevel(self)
        win.title("編輯提醒項目" if edit_id else "新增提醒項目")
        win.geometry("360x290")
        win.transient(self)
        win.grab_set()

        fields = {}
        defaults = [
            ("title", "項目名稱", existing_row["title"] if existing_row else ""),
            ("category", "分類（繳費/訂閱/證照/活動）", existing_row.get("category", "一般") if existing_row else "一般"),
            ("due_date", "到期日 (YYYY-MM-DD)", existing_row["due_date"] if existing_row else dt.date.today().isoformat()),
            ("repeat", "週期 (none/monthly/yearly)", existing_row.get("repeat", "none") if existing_row else "none"),
            ("remind_days", "提前提醒天數", existing_row.get("remind_days", "3") if existing_row else "3"),
            ("notes", "備註", existing_row.get("notes", "") if existing_row else ""),
        ]
        for idx, (key, label, default) in enumerate(defaults):
            ttk.Label(win, text=label).grid(row=idx, column=0, sticky=tk.W, padx=10, pady=5)
            ent = ttk.Entry(win, width=22)
            ent.insert(0, default)
            ent.grid(row=idx, column=1, padx=10, pady=5)
            fields[key] = ent

        def on_save() -> None:
            title = fields["title"].get().strip()
            due_str = fields["due_date"].get().strip()
            repeat = fields["repeat"].get().strip().lower()
            if not title:
                messagebox.showerror("錯誤", "項目名稱不能為空。", parent=win)
                return
            try:
                remind.parse_date(due_str)
                remind_days = int(fields["remind_days"].get().strip() or "3")
            except ValueError:
                messagebox.showerror("錯誤", "日期格式須為 YYYY-MM-DD，天數須為數字。", parent=win)
                return
            if repeat not in remind.VALID_REPEATS:
                messagebox.showerror("錯誤", "週期只能是 none / monthly / yearly。", parent=win)
                return

            rows = remind.load_reminders()
            if existing_row is not None:
                for r in rows:
                    if r.get("id", "").strip() == edit_id:
                        r["title"] = title
                        r["category"] = fields["category"].get().strip() or "一般"
                        r["due_date"] = due_str
                        r["repeat"] = repeat
                        r["remind_days"] = str(remind_days)
                        r["notes"] = fields["notes"].get().strip()
                        break
            else:
                max_id = max((int(r["id"]) for r in rows if r.get("id", "").isdigit()), default=0)
                rows.append(
                    {
                        "id": str(max_id + 1),
                        "title": title,
                        "category": fields["category"].get().strip() or "一般",
                        "due_date": due_str,
                        "repeat": repeat,
                        "remind_days": str(remind_days),
                        "status": "active",
                        "notes": fields["notes"].get().strip(),
                    }
                )
            remind.save_reminders(rows)
            win.destroy()
            self.refresh_table()

        ttk.Button(win, text="儲存", command=on_save).grid(
            row=len(defaults), column=0, columnspan=2, pady=12
        )

    def import_ics_gui(self) -> None:
        path = filedialog.askopenfilename(
            title="選擇 .ics 行事曆檔案",
            filetypes=[("iCalendar files", "*.ics"), ("All files", "*.*")],
        )
        if not path:
            return
        rc = remind.cmd_import_ics(SimpleNamespace(file=path))
        if rc == 0:
            messagebox.showinfo("完成", "已成功從 .ics 匯入行事曆活動！")
            self.refresh_table()
        else:
            messagebox.showerror("錯誤", "匯入 .ics 失敗，請確認檔案格式。")

    def import_mac_gui(self) -> None:
        rc = remind.cmd_import_mac_cal(SimpleNamespace(days=30))
        if rc == 0:
            messagebox.showinfo("完成", "已成功從 Mac 行事曆匯入未來 30 天活動！")
            self.refresh_table()
        else:
            messagebox.showerror("錯誤", "讀取 Mac 行事曆失敗，請確認已允許行事曆權限。")

    def import_gcal_gui(self) -> None:
        token_file = remind.BASE_DIR / ".gcal_token.txt"
        if token_file.exists():
            rc = remind.cmd_import_gcal(
                SimpleNamespace(days=30, calendar="primary", token="")
            )
            if rc == 0:
                messagebox.showinfo("完成", "已成功從 Google 行事曆匯入未來 30 天活動！")
                self.refresh_table()
            else:
                messagebox.showerror("錯誤", "Google 行事曆匯入失敗，請確認 .gcal_token.txt 中的 Token 是否已過期。")
            return

        win = tk.Toplevel(self)
        win.title("匯入 Google 行事曆")
        win.geometry("540x430")
        win.transient(self)
        win.grab_set()

        guide_oauth = (
            "方式一：一鍵 Google 登入授權（推薦，需先準備 credentials.json）\n"
            "1. 開啟 Google Cloud Console → 建立專案並啟用「Google Calendar API」\n"
            "2. 到「憑證」建立 OAuth 用戶端 ID（類型選「電腦版應用程式」）\n"
            "3. 下載 JSON 並重新命名為 credentials.json，放到本程式資料夾\n"
            "4. 點擊下方「Google 登入授權並匯入」即可自動開啟瀏覽器授權"
        )
        ttk.Label(win, text=guide_oauth, justify=tk.LEFT, padding=(10, 10, 10, 4)).pack(
            fill=tk.X, anchor=tk.W
        )

        btn_row = ttk.Frame(win)
        btn_row.pack(fill=tk.X, padx=10, pady=(0, 10))
        ttk.Button(
            btn_row,
            text="開啟 Google Cloud Console",
            command=lambda: webbrowser.open("https://console.cloud.google.com/apis/credentials"),
        ).pack(side=tk.LEFT, padx=(0, 8))

        def on_oauth_login() -> None:
            ok, res = remind.oauth_login_gcal()
            if not ok:
                messagebox.showerror("授權失敗", res, parent=win)
                return
            rc = remind.cmd_import_gcal(
                SimpleNamespace(days=30, calendar="primary", token=res)
            )
            if rc == 0:
                win.destroy()
                messagebox.showinfo("完成", "已成功授權並從 Google 行事曆匯入未來 30 天活動！")
                self.refresh_table()
            else:
                messagebox.showerror("錯誤", "授權成功但匯入失敗，請稍後再試。", parent=win)

        ttk.Button(
            btn_row, text="Google 登入授權並匯入", command=on_oauth_login
        ).pack(side=tk.LEFT)

        ttk.Separator(win, orient=tk.HORIZONTAL).pack(fill=tk.X, padx=10, pady=6)

        guide_manual = (
            "方式二：手動貼上 Access Token（免建 credentials.json）\n"
            "開啟 OAuth 2.0 Playground 授權 calendar.readonly 後，將 Token 貼在下方："
        )
        ttk.Label(win, text=guide_manual, justify=tk.LEFT, padding=(10, 4)).pack(
            fill=tk.X, anchor=tk.W
        )

        ttk.Button(
            win,
            text="開啟 Google OAuth 2.0 Playground",
            command=lambda: webbrowser.open("https://developers.google.com/oauthplayground/"),
        ).pack(anchor=tk.W, padx=10, pady=(0, 8))

        ent = ttk.Entry(win, width=64)
        ent.pack(padx=10, pady=(0, 8))

        def on_import() -> None:
            token = ent.get().strip()
            if not token:
                messagebox.showerror("錯誤", "請先貼上 Access Token。", parent=win)
                return
            rc = remind.cmd_import_gcal(
                SimpleNamespace(days=30, calendar="primary", token=token)
            )
            if rc == 0:
                win.destroy()
                messagebox.showinfo("完成", "已成功從 Google 行事曆匯入未來 30 天活動！")
                self.refresh_table()
            else:
                messagebox.showerror("錯誤", "Google 行事曆匯入失敗，請確認 Token 是否有效。", parent=win)

        ttk.Button(win, text="使用手動 Token 匯入", command=on_import).pack(pady=4)


if __name__ == "__main__":
    app = ReminderApp()
    app.mainloop()
