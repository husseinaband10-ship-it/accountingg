import os
import sqlite3
from datetime import date
from decimal import Decimal, InvalidOperation

import flet as ft

CURRENCY = "ر.س"  # غيّر العملة من هنا

DB_DIR = os.getenv("FLET_APP_STORAGE_DATA", os.getcwd())
DB_PATH = os.path.join(DB_DIR, "accounting.db")

MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
          "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]

DEFAULT_CATS = [
    ("مبيعات", "income"), ("خدمات", "income"), ("إيرادات أخرى", "income"),
    ("إيجار", "expense"), ("رواتب", "expense"), ("مشتريات", "expense"),
    ("مواصلات", "expense"), ("فواتير", "expense"), ("مصروفات أخرى", "expense"),
]


# ---------- قاعدة البيانات (المبالغ كأعداد صحيحة بالهللة/السنت) ----------
def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS categories(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL, kind TEXT NOT NULL)""")
        con.execute("""CREATE TABLE IF NOT EXISTS transactions(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL,
            amount INTEGER NOT NULL,
            category_id INTEGER,
            note TEXT DEFAULT '',
            tx_date TEXT NOT NULL,
            cancelled INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        if con.execute("SELECT COUNT(*) FROM categories").fetchone()[0] == 0:
            con.executemany("INSERT INTO categories(name, kind) VALUES(?,?)", DEFAULT_CATS)


def categories(kind):
    with db() as con:
        return con.execute(
            "SELECT id, name FROM categories WHERE kind=? ORDER BY id", (kind,)).fetchall()


def add_tx(kind, amount, cat_id, note, tx_date):
    with db() as con:
        con.execute(
            "INSERT INTO transactions(kind, amount, category_id, note, tx_date) VALUES(?,?,?,?,?)",
            (kind, amount, cat_id, note, tx_date))


def cancel_tx(tx_id):
    with db() as con:  # لا نحذف نهائيًا، بل نلغي
        con.execute("UPDATE transactions SET cancelled=1 WHERE id=?", (tx_id,))


def totals(month=None):
    sql = "SELECT kind, COALESCE(SUM(amount),0) s FROM transactions WHERE cancelled=0"
    params = []
    if month:
        sql += " AND tx_date LIKE ?"
        params.append(month + "%")
    sql += " GROUP BY kind"
    with db() as con:
        r = {row["kind"]: row["s"] for row in con.execute(sql, params)}
    return r.get("income", 0), r.get("expense", 0)


def list_tx(limit=None, month=None):
    sql = """SELECT t.id, t.kind, t.amount, t.note, t.tx_date, c.name cat
             FROM transactions t LEFT JOIN categories c ON c.id=t.category_id
             WHERE t.cancelled=0"""
    params = []
    if month:
        sql += " AND t.tx_date LIKE ?"
        params.append(month + "%")
    sql += " ORDER BY t.tx_date DESC, t.id DESC"
    if limit:
        sql += f" LIMIT {int(limit)}"
    with db() as con:
        return con.execute(sql, params).fetchall()


def by_category(kind, month):
    with db() as con:
        return con.execute(
            """SELECT COALESCE(c.name,'بدون تصنيف') name, SUM(t.amount) s
               FROM transactions t LEFT JOIN categories c ON c.id=t.category_id
               WHERE t.cancelled=0 AND t.kind=? AND t.tx_date LIKE ?
               GROUP BY name ORDER BY s DESC""", (kind, month + "%")).fetchall()


def money(cents):
    return f"{cents / 100:,.2f} {CURRENCY}"


# ---------- الواجهة ----------
def main(page: ft.Page):
    init_db()
    page.title = "محاسبتي"
    page.rtl = True
    page.padding = 0
    page.theme_mode = ft.ThemeMode.LIGHT
    state = {"tab": 0, "month": date.today().strftime("%Y-%m")}

    body = ft.Column(expand=True, scroll=ft.ScrollMode.AUTO, spacing=10)

    def card(title, value, color):
        return ft.Container(
            content=ft.Column(
                [ft.Text(title, size=12), ft.Text(money(value), size=15, weight=ft.FontWeight.BOLD)],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
            bgcolor=color, padding=12, border_radius=12, expand=True)

    def tx_tile(r):
        is_in = r["kind"] == "income"
        color = ft.Colors.GREEN_700 if is_in else ft.Colors.RED_700
        title = r["cat"] or "بدون تصنيف"
        sub = r["tx_date"] + (f" • {r['note']}" if r["note"] else "")

        def on_cancel(e, tid=r["id"]):
            cancel_tx(tid)
            render()

        return ft.ListTile(
            leading=ft.Icon(ft.Icons.ARROW_DOWNWARD if is_in else ft.Icons.ARROW_UPWARD, color=color),
            title=ft.Text(title),
            subtitle=ft.Text(sub, size=12),
            trailing=ft.Row(
                [ft.Text(("+" if is_in else "-") + money(r["amount"]), color=color,
                         weight=ft.FontWeight.BOLD, size=13),
                 ft.IconButton(ft.Icons.CANCEL_OUTLINED, tooltip="إلغاء المعاملة", on_click=on_cancel)],
                tight=True))

    def view_home():
        inc, exp = totals()
        body.controls = [
            ft.Container(
                content=ft.Column(
                    [ft.Text("الرصيد الحالي", color=ft.Colors.WHITE70),
                     ft.Text(money(inc - exp), size=28, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE)],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                bgcolor=ft.Colors.BLUE_700, padding=20, border_radius=16,
                alignment=ft.alignment.center),
            ft.Row([card("الإيرادات", inc, ft.Colors.GREEN_100),
                    card("المصروفات", exp, ft.Colors.RED_100)]),
            ft.Text("آخر المعاملات", weight=ft.FontWeight.BOLD),
        ] + ([tx_tile(r) for r in list_tx(limit=8)] or [ft.Text("لا توجد معاملات بعد. اضغط + للإضافة.")])

    def view_list():
        rows = list_tx(month=state["month"])
        body.controls = [month_bar()] + (
            [tx_tile(r) for r in rows] or [ft.Text("لا توجد معاملات في هذا الشهر.")])

    def view_report():
        inc, exp = totals(state["month"])
        controls = [month_bar(),
                    ft.Row([card("الإيرادات", inc, ft.Colors.GREEN_100),
                            card("المصروفات", exp, ft.Colors.RED_100)]),
                    card("صافي الربح / (الخسارة)", inc - exp,
                         ft.Colors.BLUE_100 if inc - exp >= 0 else ft.Colors.ORANGE_100)]
        for kind, title in (("income", "الإيرادات حسب التصنيف"), ("expense", "المصروفات حسب التصنيف")):
            controls.append(ft.Text(title, weight=ft.FontWeight.BOLD))
            rows = by_category(kind, state["month"])
            if not rows:
                controls.append(ft.Text("—"))
            for r in rows:
                controls.append(ft.ListTile(title=ft.Text(r["name"]), trailing=ft.Text(money(r["s"])), dense=True))
        body.controls = controls

    def shift_month(delta):
        y, m = map(int, state["month"].split("-"))
        m += delta
        if m == 0:
            y, m = y - 1, 12
        elif m == 13:
            y, m = y + 1, 1
        state["month"] = f"{y:04d}-{m:02d}"
        render()

    def month_bar():
        y, m = map(int, state["month"].split("-"))
        return ft.Row(
            [ft.IconButton(ft.Icons.CHEVRON_RIGHT, on_click=lambda e: shift_month(-1)),
             ft.Text(f"{MONTHS[m - 1]} {y}", size=16, weight=ft.FontWeight.BOLD),
             ft.IconButton(ft.Icons.CHEVRON_LEFT, on_click=lambda e: shift_month(1))],
            alignment=ft.MainAxisAlignment.CENTER)

    def render():
        (view_home, view_list, view_report)[state["tab"]]()
        page.update()

    # ---------- نافذة إضافة معاملة ----------
    def open_add(e):
        kind = ft.RadioGroup(
            value="expense",
            content=ft.Row([ft.Radio(value="expense", label="مصروف"),
                            ft.Radio(value="income", label="إيراد")]))
        amount = ft.TextField(label="المبلغ", keyboard_type=ft.KeyboardType.NUMBER)
        cat = ft.Dropdown(label="التصنيف")
        note = ft.TextField(label="ملاحظة (اختياري)")
        tx_date = ft.TextField(label="التاريخ (YYYY-MM-DD)", value=date.today().isoformat())

        def fill_cats(e=None):
            cat.options = [ft.dropdown.Option(key=str(c["id"]), text=c["name"]) for c in categories(kind.value)]
            cat.value = cat.options[0].key if cat.options else None
            if e:
                page.update()

        kind.on_change = fill_cats
        fill_cats()

        def save(e):
            amount.error_text = tx_date.error_text = None
            try:
                val = Decimal(amount.value.replace(",", ".").strip())
                if val <= 0:
                    raise InvalidOperation
                cents = int((val * 100).to_integral_value())
            except (InvalidOperation, AttributeError):
                amount.error_text = "أدخل مبلغًا صحيحًا أكبر من صفر"
                page.update()
                return
            try:
                d = date.fromisoformat(tx_date.value.strip()).isoformat()
            except ValueError:
                tx_date.error_text = "صيغة التاريخ غير صحيحة"
                page.update()
                return
            add_tx(kind.value, cents, int(cat.value) if cat.value else None, note.value.strip(), d)
            page.close(dlg)
            render()

        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text("معاملة جديدة"),
            content=ft.Column([kind, amount, cat, note, tx_date], tight=True, scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton("إلغاء", on_click=lambda e: page.close(dlg)),
                     ft.ElevatedButton("حفظ", on_click=save)])
        page.open(dlg)

    def on_nav(e):
        state["tab"] = e.control.selected_index
        render()

    page.navigation_bar = ft.NavigationBar(
        destinations=[
            ft.NavigationBarDestination(icon=ft.Icons.HOME, label="الرئيسية"),
            ft.NavigationBarDestination(icon=ft.Icons.LIST_ALT, label="المعاملات"),
            ft.NavigationBarDestination(icon=ft.Icons.BAR_CHART, label="التقارير"),
        ],
        on_change=on_nav)
    page.floating_action_button = ft.FloatingActionButton(icon=ft.Icons.ADD, on_click=open_add)

    page.add(ft.SafeArea(ft.Container(body, padding=12, expand=True), expand=True))
    render()


ft.app(target=main)
