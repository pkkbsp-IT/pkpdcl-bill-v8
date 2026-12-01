import base64
import datetime
import json
import os
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget

try:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas as pdf_canvas
    HAS_REPORTLAB = True
except Exception:
    HAS_REPORTLAB = False

try:
    import qrcode
    HAS_QRCODE = True
except Exception:
    HAS_QRCODE = False

BG_LIGHT = (0.94, 0.96, 0.98, 1)
NAVY = (0.06, 0.18, 0.36, 1)
BLUE = (0.10, 0.35, 0.70, 1)
GREEN = (0.11, 0.48, 0.25, 1)
ORANGE = (0.80, 0.45, 0.10, 1)
PURPLE = (0.36, 0.20, 0.58, 1)
SLATE = (0.50, 0.56, 0.64, 1)
RED = (0.65, 0.18, 0.18, 1)
WHITE = (1, 1, 1, 1)
TEXT_DARK = (0.15, 0.18, 0.22, 1)
TEXT_MUTED = (0.45, 0.50, 0.56, 1)

SERVER_URL = "http://127.0.0.1:8000"
LOCAL_DB = "pkpdcl_local.db"
LOGO_FILE = "pkpdcl_logo.png"
UPI_ID = "9009203060@ptsbi"
ORG_NAME = "PRAMOD KASHYAP POWER DISTRIBUTION CORPORATION LIMITED"

REQUIRED_BATCH_COLUMNS = {
    "batch_round",
    "billing_cycle",
    "consumer_no",
    "consumer_name",
    "mobile_no",
    "meter_no",
    "address",
    "load_kw",
    "previous_reading",
    "new_reading",
    "units",
    "bill_amount",
    "latitude",
    "longitude",
    "meter_photo",
    "location_captured_at",
}


class PKPDCLFullApp(App):

    def build(self):
        Window.clearcolor = BG_LIGHT
        Window.bind(on_keyboard=self.on_key_down)
        self.base_url = SERVER_URL
        self.token = ""
        self.offline_mode = False
        self.billing_cycle = "2026-12"
        self.current_screen = "login"
        self.last_batch = 1
        self.last_meter_photo = ""
        self.photo_taken_for = set()
        self.photo_confirmed_for = set()
        self.spot_locations = {}
        self._photo_poll_ev = None
        self._active_photo_target = None
        self._loc_listener = None
        self.init_local_db()
        self.root_box = BoxLayout(orientation="vertical")
        self.show_login()
        return self.root_box

    def on_resume(self):
        if self.current_screen == "batch" and self._active_photo_target:
            Clock.schedule_once(lambda _dt: self._check_photo_file_now(), 0.5)
        return True

    def on_key_down(self, window, key, scancode, codepoint, modifiers):
        if key == 27:
            screen = getattr(self, "current_screen", "login")
            if screen in ("registration", "batch", "consumer_list", "ledger", "pdf_preview", "message"):
                self.show_dashboard()
                return True
            if screen == "dashboard":
                self.show_login()
                return True
            if screen == "login":
                return True
        return False

    def resolve_path(self, filename):
        script_dir = os.path.dirname(os.path.abspath(__file__))
        candidates = [
            os.path.join(script_dir, filename),
            os.path.join(os.getcwd(), filename),
            os.path.join(os.getcwd(), "pkpdcl_apk", filename),
            os.path.join(os.getcwd(), "ok project", filename),
            filename,
        ]
        return next(
            (p for p in candidates if os.path.exists(p)),
            os.path.join(script_dir, filename),
        )

    def _reset_strict_photo_sets(self):
        if not hasattr(self, "photo_taken_for"):
            self.photo_taken_for = set()
        if not hasattr(self, "photo_confirmed_for"):
            self.photo_confirmed_for = set()

    def _photo_key(self, consumer_no):
        return f"{self.billing_cycle}:{consumer_no}"

    def reset_consumer_photo_lock(self, consumer_no, clear_existing_file=False):
        self._reset_strict_photo_sets()
        key = self._photo_key(consumer_no)
        self.photo_taken_for.discard(key)
        self.photo_confirmed_for.discard(key)
        if clear_existing_file:
            photo_path = self.get_meter_photo_path(consumer_no)
            try:
                if os.path.exists(photo_path):
                    os.remove(photo_path)
            except Exception:
                pass

    def get_meter_photo_path(self, consumer_no):
        base_dir = os.path.dirname(self.resolve_path(LOCAL_DB))
        safe_cno = "".join(
            ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in str(consumer_no)
        )
        return os.path.join(base_dir, f"meter_{self.billing_cycle}_{safe_cno}.jpg")

    def has_meter_photo(self, consumer_no):
        self._reset_strict_photo_sets()
        key = self._photo_key(consumer_no)
        return (key in self.photo_taken_for) and (key in self.photo_confirmed_for)

    def _is_device_location_on(self):
        try:
            from jnius import autoclass
            Context = autoclass("android.content.Context")
            LocationManager = autoclass("android.location.LocationManager")
            PythonActivity = autoclass("org.kivy.android.PythonActivity")

            loc_mgr = PythonActivity.mActivity.getSystemService(Context.LOCATION_SERVICE)
            if loc_mgr is None:
                return False
            return bool(
                loc_mgr.isProviderEnabled(LocationManager.GPS_PROVIDER)
                or loc_mgr.isProviderEnabled(LocationManager.NETWORK_PROVIDER)
            )
        except Exception:
            return True

    def fetch_spot_location(self):
        try:
            from android.permissions import Permission, check_permission, request_permissions
            perms = [
                Permission.ACCESS_FINE_LOCATION,
                Permission.ACCESS_COARSE_LOCATION,
                Permission.CAMERA,
            ]
            missing = [p for p in perms if not check_permission(p)]
            if missing:
                request_permissions(missing)
                return None, "Location / Camera permission allow karein."
        except Exception:
            pass

        try:
            from jnius import PythonJavaClass, autoclass, java_method
            Context = autoclass("android.content.Context")
            LocationManager = autoclass("android.location.LocationManager")
            Looper = autoclass("android.os.Looper")
            PythonActivity = autoclass("org.kivy.android.PythonActivity")

            class _SpotLocListener(PythonJavaClass):
                __javainterfaces__ = ["android/location/LocationListener"]
                __javacontext__ = "app"

                def __init__(self):
                    super().__init__()
                    self.last_fix = None

                @java_method("(Landroid/location/Location;)V")
                def onLocationChanged(self, loc):
                    if loc is not None:
                        self.last_fix = loc

                @java_method("(Ljava/lang/String;)V")
                def onProviderEnabled(self, provider):
                    pass

                @java_method("(Ljava/lang/String;)V")
                def onProviderDisabled(self, provider):
                    pass

                @java_method("(Ljava/lang/String;ILandroid/os/Bundle;)V")
                def onStatusChanged(self, provider, status, extras):
                    pass

            activity = PythonActivity.mActivity
            loc_mgr = activity.getSystemService(Context.LOCATION_SERVICE)
            if loc_mgr is None:
                return None, "Location service unavailable."

            gps_on = loc_mgr.isProviderEnabled(LocationManager.GPS_PROVIDER)
            net_on = loc_mgr.isProviderEnabled(LocationManager.NETWORK_PROVIDER)
            if not gps_on and not net_on:
                return None, "Spot Location OFF hai! Kripya GPS / Location ON karein."

            if self._loc_listener is None:
                self._loc_listener = _SpotLocListener()
                for prov in (LocationManager.NETWORK_PROVIDER, LocationManager.GPS_PROVIDER):
                    if loc_mgr.isProviderEnabled(prov):
                        try:
                            loc_mgr.requestLocationUpdates(
                                prov, 1000, 0.0, self._loc_listener, Looper.getMainLooper()
                            )
                        except Exception:
                            pass

            best_loc = self._loc_listener.last_fix
            for prov in (LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER):
                if loc_mgr.isProviderEnabled(prov):
                    try:
                        loc = loc_mgr.getLastKnownLocation(prov)
                    except Exception:
                        loc = None
                    if loc is not None:
                        if best_loc is None or loc.getAccuracy() < best_loc.getAccuracy():
                            best_loc = loc

            if best_loc is not None:
                lat = round(float(best_loc.getLatitude()), 6)
                lon = round(float(best_loc.getLongitude()), 6)
                ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                return {"lat": lat, "lon": lon, "ts": ts}, None

            ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            return {"lat": 0.0, "lon": 0.0, "ts": ts}, None
        except Exception as e:
            short_err = str(e).splitlines()[0][:80]
            return None, f"Location error: {short_err}"

    def get_verified_spot_location(self, consumer_no):
        key = self._photo_key(consumer_no)
        loc, err = self.fetch_spot_location()
        if loc:
            self.spot_locations[key] = loc
            return loc, None
        if key in self.spot_locations:
            return self.spot_locations[key], None
        return None, err or "Spot location required."

    def is_reading_unlocked(self, consumer_no):
        self._reset_strict_photo_sets()
        key = self._photo_key(consumer_no)
        if key not in self.photo_taken_for:
            return False, "Pehle CAMERA se photo lein (Reading locked)."
        if key not in self.photo_confirmed_for:
            return False, "Photo lene ke baad CONFIRM PHOTO dabayein (Reading locked)."
        if not self._is_device_location_on():
            return False, "Spot Location OFF hai! Kripya Location ON karein."
        loc, err = self.get_verified_spot_location(consumer_no)
        if not loc:
            return False, err
        if loc["lat"] != 0.0 or loc["lon"] != 0.0:
            return True, f"Unlocked | GPS: {loc['lat']}, {loc['lon']}"
        return True, "Unlocked | Photo Confirmed & Location ON"

    def _check_photo_file_now(self):
        active = self._active_photo_target
        if not active:
            return
        _batch, consumer_no, photo_path, new_input, save_btn, status_lbl = active
        if os.path.exists(photo_path) and os.path.getsize(photo_path) > 0:
            self.photo_taken_for.add(self._photo_key(consumer_no))
            new_input.disabled = True
            save_btn.disabled = True
            save_btn.background_color = SLATE
            status_lbl.text = "Photo file mil gayi. CONFIRM PHOTO dabayein."
            if self._photo_poll_ev is not None:
                self._photo_poll_ev.cancel()
                self._photo_poll_ev = None

    def capture_meter_photo(self, batch, consumer_no, new_input, save_btn, status_lbl):
        self._reset_strict_photo_sets()
        key = self._photo_key(consumer_no)

        self.photo_taken_for.discard(key)
        self.photo_confirmed_for.discard(key)
        new_input.disabled = True
        save_btn.disabled = True
        save_btn.background_color = SLATE

        status_lbl.text = "Opening camera..."
        photo_path = self.get_meter_photo_path(consumer_no)
        os.makedirs(os.path.dirname(photo_path), exist_ok=True)
        self._active_photo_target = (batch, consumer_no, photo_path, new_input, save_btn, status_lbl)

        loc, _loc_err = self.fetch_spot_location()
        if loc:
            self.spot_locations[key] = loc

        try:
            from jnius import autoclass
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            Intent = autoclass("android.content.Intent")
            MediaStore = autoclass("android.provider.MediaStore")

            activity = PythonActivity.mActivity
            intent = Intent(MediaStore.ACTION_IMAGE_CAPTURE)
            activity.startActivity(intent)
            self.photo_taken_for.add(key)
            self.last_meter_photo = photo_path
            status_lbl.text = "Photo lein aur phir CONFIRM PHOTO dabayein."

            if self._photo_poll_ev is not None:
                self._photo_poll_ev.cancel()
            self._photo_poll_ev = Clock.schedule_interval(
                lambda dt: self._check_photo_file_now(),
                1.0,
            )
            return
        except Exception as e:
            short_err = str(e).splitlines()[0][:80]
            status_lbl.text = f"Camera error: {short_err}"

    def confirm_meter_photo(self, batch, consumer_no, new_input, save_btn, status_lbl):
        self._reset_strict_photo_sets()
        key = self._photo_key(consumer_no)

        if key not in self.photo_taken_for:
            new_input.disabled = True
            save_btn.disabled = True
            save_btn.background_color = SLATE
            status_lbl.text = "Photo lene se pehle new reading nahi khulegi! Pehle CAMERA dabayein."
            return

        if not self._is_device_location_on():
            new_input.disabled = True
            save_btn.disabled = True
            save_btn.background_color = SLATE
            status_lbl.text = "Spot Location OFF hai! Kripya Location ON karein."
            return

        loc, _loc_err = self.get_verified_spot_location(consumer_no)
        if not loc:
            ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            loc = {"lat": 0.0, "lon": 0.0, "ts": ts}
            self.spot_locations[key] = loc

        self.photo_confirmed_for.add(key)
        new_input.disabled = False
        save_btn.disabled = False
        save_btn.background_color = BLUE
        if loc["lat"] != 0.0 or loc["lon"] != 0.0:
            status_lbl.text = f"Confirmed | GPS: {loc['lat']}, {loc['lon']} — New Reading darj karein."
        else:
            status_lbl.text = "Photo confirmed! Ab New Reading darj karein."

    def calculate_cg_fixed_charge(self, load_kw):
        load_f = max(0.0, float(load_kw or 0.0))
        if load_f <= 0:
            return 0.0
        slab1_kw = min(load_f, 5.0)
        slab2_kw = max(0.0, min(load_f, 10.0) - 5.0)
        slab3_kw = max(0.0, load_f - 10.0)
        return round((slab1_kw * 20.0) + (slab2_kw * 30.0) + (slab3_kw * 50.0), 2)

    def calculate_cg_energy_charge(self, units):
        u = max(0.0, float(units or 0.0))
        total = 0.0

        s1 = min(u, 100.0)
        total += s1 * 4.40

        if u > 100.0:
            s2 = min(u, 200.0) - 100.0
            total += s2 * 4.50

        if u > 200.0:
            s3 = min(u, 400.0) - 200.0
            total += s3 * 6.00

        if u > 400.0:
            s4 = u - 400.0
            total += s4 * 9.10

        return round(total, 2)

    def calculate_bill_breakdown(self, units, stored_amt=None, load_kw=1.0):
        u_f = max(0.0, float(units or 0.0))

        # 201-400 units mein 100 units free (0-300 ke barabar units par charge)
        if 201.0 <= u_f <= 400.0:
            chargeable_units = max(0.0, u_f - 100.0)
        else:
            chargeable_units = u_f

        slab_energy = self.calculate_cg_energy_charge(chargeable_units)
        fixed_charge = self.calculate_cg_fixed_charge(load_kw)

        # 0-200 units mein half bill (50% relief)
        if u_f <= 200.0:
            scheme_relief = round(-(slab_energy * 0.5), 2)
        else:
            scheme_relief = 0.00

        net_energy = round(slab_energy + scheme_relief, 2)
        elec_duty = 0.00
        cess = 0.00
        other_charges = 0.00
        arrears = 0.00
        adjustment = 0.00
        gross_amount = round(
            net_energy + fixed_charge + elec_duty + cess + other_charges + arrears + adjustment,
            2,
        )
        rebate = 0.00
        net_payable = round(max(0.0, gross_amount - rebate), 2)
        rate_val = round(slab_energy / chargeable_units, 2) if chargeable_units > 0 else 4.40
        return {
            "chargeable_units": chargeable_units,
            "rate_val": rate_val,
            "slab_energy": slab_energy,
            "scheme_relief": scheme_relief,
            "net_energy": net_energy,
            "fixed_charge": fixed_charge,
            "elec_duty": elec_duty,
            "cess": cess,
            "other_charges": other_charges,
            "arrears": arrears,
            "adjustment": adjustment,
            "gross_amount": gross_amount,
            "rebate": rebate,
            "net_payable": net_payable,
        }

    def init_local_db(self):
        conn = sqlite3.connect(self.resolve_path(LOCAL_DB))
        cur = conn.cursor()

        cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='batch_consumers'"
        )
        if cur.fetchone():
            cols = {
                c[1] for c in cur.execute("PRAGMA table_info(batch_consumers)").fetchall()
            }
            if not REQUIRED_BATCH_COLUMNS.issubset(cols):
                cur.execute("DROP TABLE batch_consumers")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS batch_consumers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_round INTEGER,
                billing_cycle TEXT,
                consumer_no TEXT,
                consumer_name TEXT,
                mobile_no TEXT,
                meter_no TEXT,
                address TEXT,
                load_kw REAL DEFAULT 1.0,
                previous_reading REAL DEFAULT 0,
                new_reading REAL,
                units REAL DEFAULT 0,
                bill_amount REAL DEFAULT 0,
                latitude REAL,
                longitude REAL,
                meter_photo TEXT,
                location_captured_at TEXT,
                UNIQUE(batch_round, billing_cycle, consumer_no)
            )
        """)
        conn.commit()
        conn.close()

    def api_request(self, method, path, payload=None, use_auth=False):
        url = self.base_url.rstrip("/") + path
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"}
        if use_auth and self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                body = resp.read().decode("utf-8")
                return resp.status, json.loads(body) if body else {}
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8")
            try:
                parsed = json.loads(body) if body else {"detail": str(e)}
            except ValueError:
                parsed = {"detail": body or str(e)}
            return e.code, parsed
        except Exception as e:
            return 0, {"detail": str(e)}

    def clear_screen(self):
        if self._photo_poll_ev is not None:
            self._photo_poll_ev.cancel()
            self._photo_poll_ev = None
        self._active_photo_target = None
        self.root_box.clear_widgets()

    def make_label(self, text, size=15, color=TEXT_DARK, height=dp(36), bold=False):
        lbl = Label(
            text=text,
            font_size=sp(size),
            color=color,
            bold=bold,
            size_hint_y=None,
            height=height,
            halign="center",
            valign="middle",
        )
        lbl.bind(
            width=lambda instance, value: setattr(
                instance, "text_size", (max(0, value - dp(8)), None)
            )
        )
        return lbl

    def make_input(
        self, hint, text="", password=False, height=dp(48), input_filter=None, disabled=False
    ):
        return TextInput(
            text=text,
            hint_text=hint,
            password=password,
            input_filter=input_filter,
            disabled=disabled,
            multiline=False,
            size_hint_y=None,
            height=height,
            font_size=sp(15),
            foreground_color=TEXT_DARK,
            disabled_foreground_color=TEXT_MUTED,
            hint_text_color=TEXT_MUTED,
            background_color=WHITE,
            padding=[dp(12), dp(12), dp(12), dp(12)],
        )

    def make_button(self, text, callback, color=BLUE, height=dp(46), disabled=False):
        btn = Button(
            text=text,
            disabled=bool(disabled),
            size_hint_y=None,
            height=height,
            background_normal="",
            background_color=SLATE if disabled else color,
            color=WHITE,
            bold=True,
            font_size=sp(14),
        )
        btn.bind(on_release=callback)
        return btn

    def make_card(self):
        card = BoxLayout(
            orientation="vertical",
            padding=dp(14),
            spacing=dp(10),
            size_hint_y=None,
        )
        card.bind(minimum_height=card.setter("height"))

        with card.canvas.before:
            Color(*WHITE)
            card.bg = RoundedRectangle(
                pos=card.pos,
                size=card.size,
                radius=[dp(14)],
            )

        card.bind(
            pos=lambda obj, value: setattr(obj.bg, "pos", value),
            size=lambda obj, value: setattr(obj.bg, "size", value),
        )
        return card

    def make_logo(self, size=dp(115), filename=LOGO_FILE):
        logo_box = BoxLayout(
            size_hint=(None, None),
            size=(size, size),
            pos_hint={"center_x": 0.5},
        )
        found_path = self.resolve_path(filename)
        if os.path.exists(found_path):
            logo_box.add_widget(Image(source=found_path, fit_mode="contain"))
        else:
            logo_box.add_widget(self.make_label("PKPDCL", 22, NAVY, size, True))
        return logo_box

    def toggle_password(self, btn):
        self.password.password = not self.password.password
        btn.text = "SHOW" if self.password.password else "HIDE"

    def show_login(self, *args):
        self.current_screen = "login"
        self.offline_mode = False
        self.clear_screen()

        page = BoxLayout(
            orientation="vertical",
            padding=[dp(18), dp(10), dp(18), dp(10)],
            spacing=dp(8),
        )

        page.add_widget(self.make_logo(dp(115)))
        page.add_widget(self.make_label("SPOT BILLING APP V8.1", 18, NAVY, dp(30), True))
        page.add_widget(self.make_label(ORG_NAME, 10.5, TEXT_DARK, dp(38), True))

        self.username = self.make_input("Username", text="pkpdcl2027")
        page.add_widget(self.username)

        pw_row = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8))
        self.password = self.make_input("Password", password=True, height=dp(48))
        eye_btn = Button(
            text="SHOW",
            size_hint_x=None,
            width=dp(74),
            background_normal="",
            background_color=BLUE,
            color=WHITE,
            bold=True,
            font_size=sp(13),
        )
        eye_btn.bind(on_release=self.toggle_password)
        pw_row.add_widget(self.password)
        pw_row.add_widget(eye_btn)
        page.add_widget(pw_row)

        page.add_widget(self.make_button("LOGIN", self.login, GREEN))
        page.add_widget(self.make_button("CONSUMER REGISTRATION", self.show_registration, NAVY, dp(42)))
        page.add_widget(self.make_button("OFFLINE / LOCAL MODE", self.enter_offline_mode, SLATE, dp(40)))

        self.login_status = self.make_label("User ID: pkpdcl2027", 12, TEXT_MUTED, dp(26))
        page.add_widget(self.login_status)

        page.add_widget(Widget())
        self.root_box.add_widget(page)

    def enter_offline_mode(self, *args):
        self.token = ""
        self.offline_mode = True
        self.show_dashboard()

    def login(self, *args):
        u = self.username.text.strip()
        p = self.password.text.strip()
        if not u or not p:
            self.login_status.text = "Username and password required."
            return

        status, res = self.api_request(
            "POST",
            "/reader/login",
            {"username": u, "password": p, "billing_cycle": self.billing_cycle},
        )
        if status == 200 and isinstance(res, dict):
            self.token = res.get("access_token") or res.get("token") or ""
            self.offline_mode = False
            self.billing_cycle = res.get("billing_cycle") or self.billing_cycle
            self.show_dashboard()
        else:
            self.login_status.text = f"Login failed: {res.get('detail', res)}"

    def show_registration(self, *args):
        self.current_screen = "registration"
        self.clear_screen()

        page = BoxLayout(
            orientation="vertical",
            padding=[dp(16), dp(8), dp(16), dp(8)],
            spacing=dp(6),
        )

        page.add_widget(self.make_label("CONSUMER REGISTRATION", 18, NAVY, dp(30), True))

        reg_name = self.make_input("Consumer Name *", height=dp(44))
        reg_bp = self.make_input("Consumer / BP Number", height=dp(44))
        reg_mobile = self.make_input("Mobile Number", height=dp(44), input_filter="int")
        reg_meter = self.make_input("Meter Number", height=dp(44))
        reg_load = self.make_input("Sanctioned Load (kW)", text="1.0", height=dp(44), input_filter="float")
        reg_addr = self.make_input("Service Address", height=dp(54))
        reg_status = self.make_label("New consumer.", 12, TEXT_MUTED, dp(22))

        def save_consumer(*_a):
            name_val = reg_name.text.strip()
            if not name_val:
                reg_status.text = "Consumer Name is required."
                return
            bp_val = reg_bp.text.strip() or f"NEW-{reg_mobile.text.strip() or '001'}"
            try:
                load_val = float((reg_load.text or "1.0").strip())
            except ValueError:
                load_val = 1.0
            conn = sqlite3.connect(self.resolve_path(LOCAL_DB))
            cur = conn.cursor()
            cur.execute("""
                INSERT OR REPLACE INTO batch_consumers (
                    batch_round, billing_cycle, consumer_no, consumer_name,
                    mobile_no, meter_no, address, load_kw, previous_reading,
                    new_reading, units, bill_amount
                ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, 0.0, NULL, 0.0, 0.0)
            """, (
                self.billing_cycle,
                bp_val,
                name_val,
                reg_mobile.text.strip(),
                reg_meter.text.strip(),
                reg_addr.text.strip(),
                load_val,
            ))
            conn.commit()
            conn.close()
            reg_status.text = f"Saved: {name_val} ({bp_val})"

        page.add_widget(reg_name)
        page.add_widget(reg_bp)
        page.add_widget(reg_mobile)
        page.add_widget(reg_meter)
        page.add_widget(reg_load)
        page.add_widget(reg_addr)
        page.add_widget(self.make_button("SAVE CONSUMER", save_consumer, GREEN, dp(42)))
        page.add_widget(self.make_button("BACK", self.show_login, SLATE, dp(40)))
        page.add_widget(reg_status)
        page.add_widget(Widget())
        self.root_box.add_widget(page)

    def show_dashboard(self, *args):
        self.current_screen = "dashboard"
        self.clear_screen()

        page = BoxLayout(
            orientation="vertical",
            padding=[dp(18), dp(10), dp(18), dp(10)],
            spacing=dp(8),
        )

        page.add_widget(self.make_label("PKPDCL DASHBOARD", 20, NAVY, dp(36), True))
        mode_text = "OFFLINE LOCAL" if self.offline_mode else "ONLINE"
        page.add_widget(self.make_label(
            f"Cycle: {self.billing_cycle} | {mode_text}",
            13,
            TEXT_MUTED,
            dp(24),
        ))

        card = self.make_card()
        card.add_widget(self.make_label("SELECT YOUR BATCH", 16, NAVY, dp(32), True))

        for batch in (1, 2, 3):
            card.add_widget(self.make_button(
                f"BATCH {batch}",
                lambda btn, b=batch: self.show_batch(b),
                BLUE,
                dp(46),
            ))

        card.add_widget(self.make_button("LEDGER", lambda btn: self.show_ledger(self.last_batch), PURPLE, dp(44)))
        card.add_widget(self.make_button("CONSUMER LIST", self.show_consumer_list, GREEN, dp(44)))
        card.add_widget(self.make_button("CONSUMER REGISTRATION", self.show_registration, NAVY, dp(42)))
        card.add_widget(self.make_button("LOGOUT", self.logout, RED, dp(42)))

        page.add_widget(card)
        page.add_widget(Widget())
        self.root_box.add_widget(page)

    def logout(self, *args):
        self.token = ""
        self.offline_mode = False
        self.show_login()

    def get_batch_rows(self, batch, query=""):
        conn = sqlite3.connect(self.resolve_path(LOCAL_DB))
        cur = conn.cursor()
        q = f"%{query.strip().lower()}%"
        if query.strip():
            cur.execute("""
                SELECT consumer_no, consumer_name, mobile_no, meter_no,
                       previous_reading, new_reading, units, bill_amount, load_kw,
                       latitude, longitude, meter_photo, location_captured_at
                FROM batch_consumers
                WHERE batch_round = ? AND billing_cycle = ?
                  AND (
                      LOWER(consumer_no) LIKE ?
                      OR LOWER(consumer_name) LIKE ?
                      OR LOWER(mobile_no) LIKE ?
                  )
                ORDER BY id ASC
            """, (batch, self.billing_cycle, q, q, q))
        else:
            cur.execute("""
                SELECT consumer_no, consumer_name, mobile_no, meter_no,
                       previous_reading, new_reading, units, bill_amount, load_kw,
                       latitude, longitude, meter_photo, location_captured_at
                FROM batch_consumers
                WHERE batch_round = ? AND billing_cycle = ?
                ORDER BY id ASC
            """, (batch, self.billing_cycle))
        rows = cur.fetchall()
        conn.close()
        return rows

    def get_consumer_address(self, batch, consumer_no):
        conn = sqlite3.connect(self.resolve_path(LOCAL_DB))
        cur = conn.cursor()
        cur.execute("""
            SELECT address FROM batch_consumers
            WHERE batch_round = ? AND billing_cycle = ? AND consumer_no = ?
            LIMIT 1
        """, (batch, self.billing_cycle, consumer_no))
        row = cur.fetchone()
        conn.close()
        return (row[0] or "-") if row else "-"

    def download_batch(self, batch):
        if self.offline_mode or not self.token:
            self.show_message(
                f"Batch {batch} Download Failed:\nPlease login online with 'pkpdcl2027' first."
            )
            return

        status, res = self.api_request(
            "POST",
            f"/reader/request-batch/{batch}",
            {"billing_cycle": self.billing_cycle},
            use_auth=True,
        )
        if status != 200 or not isinstance(res, dict):
            detail = res.get("detail", res) if isinstance(res, dict) else res
            self.show_message(f"Batch {batch} Download Failed (HTTP {status}):\n{detail}")
            return

        consumers = res.get("consumers") or res.get("data") or []
        conn = sqlite3.connect(self.resolve_path(LOCAL_DB))
        cur = conn.cursor()
        cur.execute(
            "DELETE FROM batch_consumers WHERE batch_round = ? AND billing_cycle = ?",
            (batch, self.billing_cycle),
        )
        for c in consumers:
            cur.execute("""
                INSERT OR REPLACE INTO batch_consumers (
                    batch_round, billing_cycle, consumer_no, consumer_name,
                    mobile_no, meter_no, address, load_kw, previous_reading,
                    new_reading, units, bill_amount, latitude, longitude,
                    meter_photo, location_captured_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                batch,
                self.billing_cycle,
                str(c.get("consumer_no") or c.get("bp_number") or ""),
                str(c.get("consumer_name") or c.get("name") or ""),
                str(c.get("mobile_no") or c.get("mobile") or ""),
                str(c.get("meter_no") or ""),
                str(c.get("address") or ""),
                float(c.get("load_kw") or c.get("load") or 1.0),
                float(c.get("previous_reading") or 0.0),
                c.get("new_reading"),
                float(c.get("units") or 0.0),
                float(c.get("bill_amount") or 0.0),
                c.get("latitude"),
                c.get("longitude"),
                c.get("meter_photo"),
                c.get("location_captured_at"),
            ))
        conn.commit()
        conn.close()
        self.offline_mode = False
        self.show_batch(batch)

    def save_reading(self, batch, consumer_no, prev_input, load_input, new_reading_input, status_lbl):
        unlocked, lock_msg = self.is_reading_unlocked(consumer_no)
        if not unlocked:
            new_reading_input.disabled = True
            status_lbl.text = lock_msg
            return

        loc, _loc_err = self.get_verified_spot_location(consumer_no)
        if not loc:
            ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            loc = {"lat": 0.0, "lon": 0.0, "ts": ts}

        raw_prev = (prev_input.text or "").strip()
        raw_load = (load_input.text or "1.0").strip()
        raw_new = (new_reading_input.text or "").strip()

        try:
            prev_val = float(raw_prev)
            load_val = float(raw_load)
            new_val = float(raw_new)
        except ValueError:
            status_lbl.text = "Previous, Load aur New Reading mein sahi number dalein."
            return

        if new_val < prev_val:
            status_lbl.text = f"New Reading ({new_val}) Previous ({prev_val}) se kam nahi ho sakti."
            return

        units = round(max(0.0, new_val - prev_val), 2)
        bill_amount = self.calculate_bill_breakdown(units, load_kw=load_val)["net_payable"]
        photo_path = self.get_meter_photo_path(consumer_no)
        photo_ref = photo_path if os.path.exists(photo_path) else f"CONFIRMED:{consumer_no}"

        conn = sqlite3.connect(self.resolve_path(LOCAL_DB))
        cur = conn.cursor()
        cur.execute("""
            UPDATE batch_consumers
            SET previous_reading = ?, load_kw = ?, new_reading = ?, units = ?,
                bill_amount = ?, latitude = ?, longitude = ?,
                meter_photo = ?, location_captured_at = ?
            WHERE batch_round = ? AND billing_cycle = ? AND consumer_no = ?
        """, (
            prev_val,
            load_val,
            new_val,
            units,
            bill_amount,
            loc["lat"],
            loc["lon"],
            photo_ref,
            loc["ts"],
            batch,
            self.billing_cycle,
            consumer_no,
        ))
        conn.commit()
        conn.close()

        # Har nayi reading save hote hi lock dobara band karein
        self.reset_consumer_photo_lock(consumer_no, clear_existing_file=True)
        self._active_photo_target = None

        self.show_batch(batch, selected_cno=consumer_no)

    def share_bill_whatsapp(self, batch, consumer_row):
        c_no, c_name, _mob, _meter, prev_r, new_r, units, amt, load_kw = consumer_row[:9]
        prev_f = float(prev_r or 0.0)
        new_f = float(new_r if new_r is not None else prev_f)
        load_f = float(load_kw if load_kw is not None else 1.0)
        u_f = float(units if units is not None else max(0.0, new_f - prev_f))
        net_payable = self.calculate_bill_breakdown(u_f, amt, load_kw=load_f)["net_payable"]

        msg = (
            f"*{ORG_NAME}*\n"
            f"Bill Cycle: {self.billing_cycle}\n"
            f"Consumer: {c_name or '-'} (BP: {c_no})\n"
            f"Prev: {prev_f:g} | Curr: {new_f:g} | Units: {u_f:g}\n"
            f"*NET PAYABLE: Rs. {net_payable:.2f}*\n"
            f"UPI ID: {UPI_ID}"
        )

        encoded_msg = urllib.parse.quote(msg)
        wa_url = f"https://wa.me/?text={encoded_msg}"

        try:
            from jnius import autoclass
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            Intent = autoclass("android.content.Intent")
            Uri = autoclass("android.net.Uri")
            String = autoclass("java.lang.String")

            activity = PythonActivity.mActivity
            for pkg in ("com.whatsapp", "com.whatsapp.w4b"):
                try:
                    view_intent = Intent(Intent.ACTION_VIEW, Uri.parse(wa_url))
                    view_intent.setPackage(pkg)
                    activity.startActivity(view_intent)
                    return
                except Exception:
                    continue

            chooser = Intent(Intent.ACTION_SEND)
            chooser.setType("text/plain")
            chooser.putExtra(Intent.EXTRA_SUBJECT, "Electricity Bill")
            chooser.putExtra(Intent.EXTRA_TEXT, String(msg))
            activity.startActivity(Intent.createChooser(chooser, "Share Bill"))
            return
        except Exception:
            pass

        try:
            webbrowser.open(wa_url)
        except Exception as e:
            self.show_message(f"WhatsApp open nahi ho saka:\n{e}")

    def open_file_externally(self, file_path):
        if not file_path or not os.path.exists(file_path):
            return False, "File not found on storage."

        last_err = ""
        try:
            if hasattr(os, "startfile"):
                os.startfile(file_path)
                return True, "Opened with system viewer."
        except Exception as e:
            last_err = str(e)

        try:
            from jnius import autoclass
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            Intent = autoclass("android.content.Intent")
            Uri = autoclass("android.net.Uri")
            File = autoclass("java.io.File")
            StrictMode = autoclass("android.os.StrictMode")
            StrictMode.disableDeathOnFileUriExposure()

            activity = PythonActivity.mActivity
            file_obj = File(file_path)
            uri = Uri.fromFile(file_obj)
            mime_type = "application/pdf" if file_path.lower().endswith(".pdf") else "text/plain"

            send_intent = Intent(Intent.ACTION_SEND)
            send_intent.setType(mime_type)
            send_intent.putExtra(Intent.EXTRA_STREAM, uri)
            send_intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            activity.startActivity(Intent.createChooser(send_intent, "Print Bill"))
            return True, "Print / Share menu opened."
        except Exception as e:
            last_err = str(e)

        try:
            if webbrowser.open("file://" + file_path):
                return True, "Opened in browser/viewer."
        except Exception as e:
            last_err = str(e)

        return False, f"Saved on device ({last_err})"

    def create_qr_image(self, upi_uri, qr_path):
        if not HAS_QRCODE:
            return None
        try:
            qr = qrcode.QRCode(
                version=1,
                error_correction=qrcode.constants.ERROR_CORRECT_M,
                box_size=6,
                border=2,
            )
            qr.add_data(upi_uri)
            qr.make(fit=True)
            img = qr.make_image(fill_color="black", back_color="white")
            img.save(qr_path)
            return qr_path
        except Exception:
            return None

    def generate_pdf_bill(self, batch, consumer_row):
        c_no, c_name, mob, meter, prev_r, new_r, units, amt, load_kw = consumer_row[:9]
        prev_f = float(prev_r or 0.0)
        new_f = float(new_r if new_r is not None else prev_f)
        load_f = float(load_kw if load_kw is not None else 1.0)
        u_f = float(units if units is not None else max(0.0, new_f - prev_f))
        addr = str(self.get_consumer_address(batch, c_no) or "-")

        calc = self.calculate_bill_breakdown(u_f, amt, load_kw=load_f)
        chargeable_u = calc["chargeable_units"]
        rate_val = calc["rate_val"]
        slab_energy = calc["slab_energy"]
        scheme_relief = calc["scheme_relief"]
        net_energy = calc["net_energy"]
        fixed_charge = calc["fixed_charge"]
        elec_duty = calc["elec_duty"]
        cess = calc["cess"]
        other_charges = calc["other_charges"]
        arrears = calc["arrears"]
        adjustment = calc["adjustment"]
        gross_amount = calc["gross_amount"]
        rebate = calc["rebate"]
        net_payable = calc["net_payable"]

        today = datetime.date.today()
        bill_date_str = today.strftime("%d-%m-%Y")
        due_date_str = (today + datetime.timedelta(days=10)).strftime("%d-%m-%Y")

        upi_params = urllib.parse.urlencode({
            "pa": UPI_ID,
            "pn": ORG_NAME[:50],
            "am": f"{net_payable:.2f}",
            "cu": "INR",
            "tn": f"Bill {c_no} {self.billing_cycle}",
        })
        upi_uri = f"upi://pay?{upi_params}"

        base_dir = os.path.dirname(self.resolve_path(LOCAL_DB))
        safe_cno = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in str(c_no))
        pdf_path = os.path.join(base_dir, f"bill_{self.billing_cycle}_{safe_cno}.pdf")
        qr_path = os.path.join(base_dir, f"qr_{safe_cno}.png")
        saved_qr = self.create_qr_image(upi_uri, qr_path)

        detail_lines = [
            ORG_NAME,
            f"Consumer Name: {c_name or '-'} | BP No: {c_no}",
            f"Mobile: {mob or '-'} | Meter: {meter or '-'}",
            f"Address: {addr} | Cycle: {self.billing_cycle}",
            f"Bill Date: {bill_date_str} | Due: {due_date_str}",
            f"Load: {load_f:g} kW | Avg Rate: Rs. {rate_val:.2f}/unit",
            f"Prev: {prev_f:g} | Curr: {new_f:g} | Units: {u_f:g} (Billable: {chargeable_u:g})",
            f"Slab Energy: Rs. {slab_energy:.2f} | Relief: Rs. {scheme_relief:.2f} | Fixed: Rs. {fixed_charge:.2f}",
            f"Net Energy: Rs. {net_energy:.2f} | Gross: Rs. {gross_amount:.2f}",
            f"NET PAYABLE: Rs. {net_payable:.2f}",
            f"UPI ID: {UPI_ID}",
        ]

        if HAS_REPORTLAB:
            c = pdf_canvas.Canvas(pdf_path, pagesize=A4)
            page_w, page_h = A4
            left_x = 18 * mm
            right_x = page_w - 18 * mm
            mid_x = page_w / 2.0 + 2 * mm
            y = page_h - 12 * mm

            logo_path = self.resolve_path(LOGO_FILE)
            if os.path.exists(logo_path):
                logo_w = 22 * mm
                logo_h = 22 * mm
                c.drawImage(
                    ImageReader(logo_path),
                    (page_w - logo_w) / 2.0,
                    y - logo_h,
                    width=logo_w,
                    height=logo_h,
                    preserveAspectRatio=True,
                    mask="auto",
                )
                y -= (logo_h + 3 * mm)

            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont("Helvetica-Bold", 10.5)
            c.drawCentredString(page_w / 2.0, y, ORG_NAME)
            y -= 4 * mm
            c.setFont("Helvetica", 7.5)
            c.drawCentredString(page_w / 2.0, y, "ELECTRICITY BILL (CG TARIFF)")
            y -= 6 * mm

            c.setFont("Helvetica-Bold", 8.5)
            c.drawString(left_x, y, "CONSUMER DETAILS")
            y -= 4 * mm
            c.line(left_x, y, right_x, y)
            y -= 4.5 * mm

            detail_pairs = [
                (f"Consumer Name: {c_name or '-'}", f"BP Number: {c_no}"),
                (f"Mobile: {mob or '-'}", f"Meter Number: {meter or '-'}"),
                (f"Address: {addr[:28]}", f"Bill Cycle: {self.billing_cycle}"),
                (f"Bill Date: {bill_date_str}", f"Due Date: {due_date_str}"),
                (f"Load: {load_f:g} kW", f"UPI ID: {UPI_ID}"),
                (f"Prev Reading: {prev_f:g}", f"Curr Reading: {new_f:g}"),
                (f"Units: {u_f:g} (Billable: {chargeable_u:g})", f"Avg Rate: Rs. {rate_val:.2f}/unit"),
            ]
            c.setFont("Helvetica", 8)
            for left_txt, right_txt in detail_pairs:
                c.drawString(left_x, y, left_txt)
                c.drawString(mid_x, y, right_txt)
                y -= 4.2 * mm

            y -= 2 * mm
            c.setFont("Helvetica-Bold", 8.5)
            c.drawString(left_x, y, "BILL CALCULATION")
            y -= 4 * mm
            c.line(left_x, y, right_x, y)
            y -= 4.5 * mm

            calc_items = [
                ("Slab Energy Amount", f"{slab_energy:.2f}"),
                ("Scheme Relief (0-200: 50% Half | 201-400: 100u Free)", f"{scheme_relief:.2f}"),
                ("Net Energy Charge", f"{net_energy:.2f}"),
                ("Fixed Charge", f"{fixed_charge:.2f}"),
                ("Electricity Duty", f"{elec_duty:.2f}"),
                ("Cess", f"{cess:.2f}"),
                ("Other Charges", f"{other_charges:.2f}"),
                ("Arrears", f"{arrears:.2f}"),
                ("Adjustment", f"{adjustment:.2f}"),
                ("Gross Amount", f"{gross_amount:.2f}"),
                ("Less: Rebate", f"{rebate:.2f}"),
            ]
            c.setFillColor(colors.HexColor("#0F172A"))
            for label_txt, val_txt in calc_items:
                is_bold = label_txt in ("Net Energy Charge", "Gross Amount")
                c.setFont("Helvetica-Bold" if is_bold else "Helvetica", 8.5)
                c.drawString(left_x, y, str(label_txt))
                c.drawRightString(right_x - 3 * mm, y, str(val_txt))
                y -= 4.2 * mm

            y -= 1 * mm
            c.setFillColor(colors.HexColor("#DCFCE7"))
            c.rect(left_x, y - 2 * mm, right_x - left_x, 6.5 * mm, fill=1, stroke=0)
            c.setFillColor(colors.HexColor("#065F46"))
            c.setFont("Helvetica-Bold", 9)
            c.drawString(left_x + 2 * mm, y, "NET PAYABLE")
            c.drawRightString(right_x - 3 * mm, y, f"Rs. {net_payable:.2f}")
            y -= 8 * mm

            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont("Helvetica-Bold", 8.5)
            c.drawString(left_x, y, "SCAN TO PAY")
            y -= 3.5 * mm

            if saved_qr and os.path.exists(saved_qr):
                qr_size = 28 * mm
                c.drawImage(
                    ImageReader(saved_qr),
                    (page_w - qr_size) / 2.0,
                    y - qr_size,
                    width=qr_size,
                    height=qr_size,
                    preserveAspectRatio=True,
                    mask="auto",
                )
                y -= (qr_size + 3.5 * mm)

            c.setFont("Helvetica-Bold", 8)
            c.drawCentredString(page_w / 2.0, y, f"UPI ID: {UPI_ID}")
            y -= 3.5 * mm
            c.setFont("Helvetica", 7)
            c.drawCentredString(
                page_w / 2.0,
                y,
                "Scan with any UPI app and verify the payee and amount before paying.",
            )

            c.save()
            out_path = pdf_path
        else:
            txt_path = pdf_path.replace(".pdf", ".txt")
            with open(txt_path, "w", encoding="utf-8") as f:
                f.write("\n".join(detail_lines) + "\n")
            out_path = txt_path

        opened_info = self.open_file_externally(out_path)
        self.show_pdf_preview(batch, consumer_row, out_path, detail_lines, saved_qr, opened_info)

    def show_pdf_preview(self, batch, consumer_row, out_path, bill_lines, qr_path, opened_info):
        self.current_screen = "pdf_preview"
        self.clear_screen()
        consumer_no = consumer_row[0]

        if isinstance(opened_info, tuple):
            _ok, status_msg = opened_info
        else:
            status_msg = "PDF Viewer opened." if opened_info else "Saved on device:"

        page = BoxLayout(
            orientation="vertical",
            padding=[dp(16), dp(10), dp(16), dp(10)],
            spacing=dp(8),
        )
        page.add_widget(self.make_label("PDF BILL PREVIEW", 20, NAVY, dp(34), True))

        card = self.make_card()
        card.add_widget(self.make_label(f"{status_msg}\n{out_path}", 11, GREEN, dp(48), True))
        card.add_widget(self.make_logo(dp(75)))

        for line in bill_lines:
            card.add_widget(self.make_label(line, 11.5, TEXT_DARK, dp(24)))

        if qr_path and os.path.exists(qr_path):
            qr_box = BoxLayout(
                size_hint=(None, None),
                size=(dp(135), dp(135)),
                pos_hint={"center_x": 0.5},
            )
            qr_box.add_widget(Image(source=qr_path, fit_mode="contain"))
            card.add_widget(qr_box)

        card.add_widget(self.make_button(
            "SEND WHATSAPP",
            lambda btn, b=batch, row=consumer_row: self.share_bill_whatsapp(b, row),
            GREEN,
            dp(42),
        ))
        card.add_widget(self.make_button(
            "PRINT BILL",
            lambda btn, b=batch, row=consumer_row: self.generate_pdf_bill(b, row),
            NAVY,
            dp(42),
        ))

        scroll = ScrollView()
        scroll.add_widget(card)
        page.add_widget(scroll)
        page.add_widget(self.make_button(
            "BACK TO BATCH",
            lambda btn, b=batch, c=consumer_no: self.show_batch(b, selected_cno=c),
            BLUE,
            dp(42),
        ))
        self.root_box.add_widget(page)

    def show_ledger(self, batch):
        self.current_screen = "ledger"
        self.clear_screen()
        self.last_batch = batch
        rows = self.get_batch_rows(batch)

        total_units = 0.0
        total_amount = 0.0
        for row in rows:
            prev_r, new_r, units, amt = row[4], row[5], row[6], row[7]
            load_kw = row[8] if len(row) > 8 else 1.0
            prev_f = float(prev_r or 0.0)
            new_f = float(new_r if new_r is not None else prev_f)
            load_f = float(load_kw if load_kw is not None else 1.0)
            u_f = float(units if units is not None else max(0.0, new_f - prev_f))
            a_f = self.calculate_bill_breakdown(u_f, amt, load_kw=load_f)["net_payable"]
            total_units += u_f
            total_amount += a_f

        page = BoxLayout(
            orientation="vertical",
            padding=[dp(14), dp(10), dp(14), dp(10)],
            spacing=dp(8),
        )
        page.add_widget(self.make_label(f"BATCH {batch} LEDGER", 20, NAVY, dp(34), True))
        page.add_widget(self.make_label(
            f"Consumers: {len(rows)} | Units: {round(total_units, 2)} | Total: Rs. {round(total_amount, 2)}",
            13,
            GREEN,
            dp(28),
            True,
        ))

        card = self.make_card()
        if rows:
            for row in rows[:60]:
                c_no, c_name, _mob, _meter, prev_r, new_r, units, amt = row[:8]
                load_kw = row[8] if len(row) > 8 else 1.0
                prev_f = float(prev_r or 0.0)
                new_f = float(new_r if new_r is not None else prev_f)
                load_f = float(load_kw if load_kw is not None else 1.0)
                u_f = float(units if units is not None else max(0.0, new_f - prev_f))
                a_f = self.calculate_bill_breakdown(u_f, amt, load_kw=load_f)["net_payable"]
                card.add_widget(self.make_label(
                    f"{c_no} | {c_name} | U:{u_f} | Rs.{a_f:.2f}",
                    12,
                    TEXT_DARK,
                    dp(28),
                ))
        else:
            card.add_widget(self.make_label("No records in ledger for this batch.", 13, TEXT_MUTED, dp(36)))

        scroll = ScrollView()
        scroll.add_widget(card)
        page.add_widget(scroll)
        page.add_widget(self.make_button(
            "BACK TO BATCH",
            lambda btn, b=batch: self.show_batch(b),
            BLUE,
            dp(42),
        ))
        page.add_widget(self.make_button("BACK TO DASHBOARD", self.show_dashboard, SLATE, dp(40)))
        self.root_box.add_widget(page)

    def _encode_photo_base64(self, photo_path):
        if not photo_path or not os.path.exists(photo_path):
            return None
        try:
            if os.path.getsize(photo_path) > 2 * 1024 * 1024:
                return None
            with open(photo_path, "rb") as f:
                return base64.b64encode(f.read()).decode("ascii")
        except Exception:
            return None

    def sync_and_wipe(self, batch):
        if self.offline_mode or not self.token:
            self.show_message(
                f"Batch {batch} Sync Failed:\nPlease login online with 'pkpdcl2027' first."
            )
            return

        rows = self.get_batch_rows(batch)
        readings = []
        for row in rows:
            c_no, _name, _mob, _meter, prev_r, new_r, units, amt, load_kw, lat, lon, photo_p, loc_ts = row
            prev_f = float(prev_r or 0.0)
            new_f = float(new_r if new_r is not None else prev_f)
            load_f = float(load_kw or 1.0)
            u_f = float(units if units is not None else max(0.0, new_f - prev_f))
            a_f = self.calculate_bill_breakdown(u_f, amt, load_kw=load_f)["net_payable"]
            resolved_photo = photo_p or self.get_meter_photo_path(c_no)
            readings.append({
                "consumer_no": c_no,
                "previous_reading": prev_f,
                "new_reading": new_f,
                "load_kw": load_f,
                "units": u_f,
                "bill_amount": a_f,
                "latitude": lat,
                "longitude": lon,
                "location_captured_at": loc_ts,
                "meter_photo": resolved_photo,
                "meter_photo_base64": self._encode_photo_base64(resolved_photo),
            })

        status, res = self.api_request(
            "POST",
            "/reader/sync-batch",
            {
                "batch_round": batch,
                "billing_cycle": self.billing_cycle,
                "readings": readings,
            },
            use_auth=True,
        )

        if status == 200 and isinstance(res, dict) and (
            res.get("wipe_local_data")
            or res.get("status") in ("synced", "ok", "success", "completed")
        ):
            conn = sqlite3.connect(self.resolve_path(LOCAL_DB))
            cur = conn.cursor()
            cur.execute(
                "DELETE FROM batch_consumers WHERE batch_round = ? AND billing_cycle = ?",
                (batch, self.billing_cycle),
            )
            deleted_rows = cur.rowcount
            conn.commit()
            conn.close()
            self.show_message(
                f"Synced Batch {batch} to Server!\nSent: {len(readings)} | Wiped Rows: {deleted_rows}"
            )
        else:
            self.show_message(f"Sync Failed (HTTP {status}, Local data kept safe):\n{res}")

    def show_batch(self, batch, search_text="", selected_cno=None):
        self.current_screen = "batch"
        self.last_batch = batch
        self.clear_screen()
        all_rows = self.get_batch_rows(batch)
        filtered_rows = self.get_batch_rows(batch, search_text)
        readings_done = sum(1 for r in all_rows if r[5] is not None)

        selected = None
        if selected_cno:
            for r in all_rows:
                if r[0] == selected_cno:
                    selected = r
                    break
        if not selected and filtered_rows:
            selected = filtered_rows[0]
        elif not selected and all_rows:
            selected = all_rows[0]

        page = BoxLayout(
            orientation="vertical",
            padding=[dp(14), dp(10), dp(14), dp(10)],
            spacing=dp(6),
        )

        page.add_widget(self.make_label(f"BATCH {batch}", 20, NAVY, dp(32), True))

        card = self.make_card()
        card.add_widget(self.make_label(
            f"Total: {len(all_rows)}  |  Done: {readings_done}",
            14,
            BLUE,
            dp(28),
            True,
        ))
        card.add_widget(self.make_label("METER READING ENTRY", 15, NAVY, dp(28), True))

        reading_input = None
        save_btn = None
        read_status = None

        if selected:
            load_val = selected[8] if selected[8] is not None else 1.0
            unlocked, lock_msg = self.is_reading_unlocked(selected[0])
            card.add_widget(self.make_label(
                f"{selected[0]} ({selected[1]}) | Load: {load_val} kW | Amt: Rs.{selected[7]}",
                12,
                TEXT_DARK,
                dp(26),
            ))

            prev_row_box = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
            prev_input = self.make_input(
                "Previous Reading",
                text="" if selected[4] is None else str(selected[4]),
                height=dp(44),
                input_filter="float",
            )
            load_input = self.make_input(
                "Load (kW)",
                text=str(load_val),
                height=dp(44),
                input_filter="float",
            )
            prev_row_box.add_widget(prev_input)
            prev_row_box.add_widget(load_input)
            card.add_widget(prev_row_box)

            reading_input = self.make_input(
                "Enter New Reading (Photo + Location required)",
                text="",
                height=dp(44),
                input_filter="float",
                disabled=not unlocked,
            )
            card.add_widget(reading_input)

            read_status = self.make_label(
                lock_msg,
                11.5,
                GREEN if unlocked else RED,
                dp(36),
            )
            card.add_widget(read_status)

            save_btn = self.make_button(
                "SAVE READING",
                lambda btn: self.save_reading(
                    batch, selected[0], prev_input, load_input, reading_input, read_status
                ),
                BLUE,
                dp(42),
                disabled=not unlocked,
            )
            card.add_widget(save_btn)

            card.add_widget(self.make_button(
                "CONFIRM PHOTO",
                lambda btn, b=batch, cno=selected[0], ni=reading_input, sb=save_btn, lbl=read_status: self.confirm_meter_photo(
                    b, cno, ni, sb, lbl
                ),
                GREEN,
                dp(40),
            ))

            card.add_widget(self.make_button(
                "PRINT PDF",
                lambda btn, b=batch, row=selected: self.generate_pdf_bill(b, row),
                NAVY,
                dp(42),
            ))

            card.add_widget(self.make_button(
                "SEND WHATSAPP",
                lambda btn, b=batch, row=selected: self.share_bill_whatsapp(b, row),
                GREEN,
                dp(42),
            ))
        else:
            card.add_widget(self.make_label("No local consumers in this batch yet.", 13, TEXT_MUTED, dp(32)))

        card.add_widget(self.make_button(
            "OPEN LEDGER",
            lambda btn, b=batch: self.show_ledger(b),
            PURPLE,
            dp(42),
        ))

        search_box = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        search_input = self.make_input("Search Name / BP / Mobile", text=search_text, height=dp(44))
        search_box.add_widget(search_input)
        search_box.add_widget(self.make_button(
            "SEARCH",
            lambda btn: self.show_batch(
                batch,
                search_text=search_input.text,
                selected_cno=selected[0] if selected else None,
            ),
            BLUE,
            dp(44),
        ))
        card.add_widget(search_box)

        for r in filtered_rows[:25]:
            done_mark = " [DONE]" if r[5] is not None else ""
            btn_color = GREEN if r[5] is not None else BLUE
            card.add_widget(self.make_button(
                f"{r[0]} - {r[1]}{done_mark}",
                lambda btn, cno=r[0]: self.show_batch(
                    batch, search_text=search_input.text, selected_cno=cno
                ),
                btn_color,
                dp(40),
            ))

        card.add_widget(self.make_button(
            "DOWNLOAD BATCH",
            lambda btn, b=batch: self.download_batch(b),
            GREEN,
            dp(44),
        ))
        card.add_widget(self.make_button(
            "SYNC & WIPE BATCH",
            lambda btn, b=batch: self.sync_and_wipe(b),
            ORANGE,
            dp(44),
        ))

        scroll = ScrollView(size_hint=(1, 1))
        scroll.add_widget(card)
        page.add_widget(scroll)

        cam_status = self.make_label("Camera ready.", 11.5, TEXT_MUTED, dp(24))
        page.add_widget(cam_status)

        if selected and reading_input is not None and save_btn is not None:
            fixed_cam_btn = self.make_button(
                "CAMERA",
                lambda btn, b=batch, cno=selected[0], ni=reading_input, sb=save_btn, lbl=cam_status: self.capture_meter_photo(
                    b, cno, ni, sb, lbl
                ),
                PURPLE,
                dp(44),
            )
            fixed_cam_btn.bind(
                on_press=lambda _btn, lbl=cam_status: setattr(lbl, "text", "Opening camera...")
            )
            page.add_widget(fixed_cam_btn)

        page.add_widget(self.make_button("BACK TO DASHBOARD", self.show_dashboard, SLATE, dp(42)))
        self.root_box.add_widget(page)

    def show_consumer_list(self, *args):
        self.current_screen = "consumer_list"
        self.clear_screen()

        page = BoxLayout(
            orientation="vertical",
            padding=[dp(16), dp(10), dp(16), dp(10)],
            spacing=dp(8),
        )
        page.add_widget(self.make_label("CONSUMER LIST", 20, NAVY, dp(34), True))

        card = self.make_card()
        conn = sqlite3.connect(self.resolve_path(LOCAL_DB))
        cur = conn.cursor()
        cur.execute("""
            SELECT batch_round, consumer_no, consumer_name, units, bill_amount
            FROM batch_consumers
            WHERE billing_cycle = ?
            ORDER BY batch_round, id
        """, (self.billing_cycle,))
        rows = cur.fetchall()
        conn.close()

        if rows:
            for b_no, c_no, c_name, u, amt in rows[:50]:
                card.add_widget(self.make_label(
                    f"B{b_no} | {c_no} - {c_name} | U:{u} | Rs.{amt}",
                    12,
                    TEXT_DARK,
                    dp(28),
                ))
        else:
            card.add_widget(self.make_label("No consumers available yet.", 14, TEXT_MUTED, dp(40)))

        scroll = ScrollView()
        scroll.add_widget(card)
        page.add_widget(scroll)
        page.add_widget(self.make_button("BACK TO DASHBOARD", self.show_dashboard, SLATE, dp(42)))
        self.root_box.add_widget(page)

    def show_message(self, message):
        self.current_screen = "message"
        self.clear_screen()

        page = BoxLayout(
            orientation="vertical",
            padding=[dp(18), dp(14), dp(18), dp(14)],
            spacing=dp(10),
        )
        page.add_widget(self.make_label(message, 15, NAVY, dp(100), True))
        page.add_widget(self.make_button("BACK TO DASHBOARD", self.show_dashboard, BLUE))
        page.add_widget(Widget())
        self.root_box.add_widget(page)


if __name__ == "__main__":
    PKPDCLFullApp().run()
