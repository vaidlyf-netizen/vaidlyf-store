import os
import io
import csv
import json
import sqlite3
from datetime import datetime
from flask import Flask, request, jsonify, render_template, Response
from flask_cors import CORS
import requests

app = Flask(__name__)
CORS(app)

DB_PATH = os.environ.get("VAIDLYF_DB_PATH", "vaidlyf.db")
# Primary Owner Credentials (Full Command)
PRIMARY_USER = os.environ.get("PRIMARY_ADMIN_USER", "owner")
PRIMARY_PASS = os.environ.get("ADMIN_PIN", "1234")
# Master Recovery Key for Forgot Username/Password
MASTER_RECOVERY_KEY = os.environ.get("MASTER_RECOVERY_KEY", "VAIDLYF-MASTER-2026")

ADMIN_WHATSAPP = os.environ.get("ADMIN_WHATSAPP", "919876543210")
WATI_API_URL = os.environ.get("WATI_API_URL", "")
WATI_API_TOKEN = os.environ.get("WATI_API_TOKEN", "")


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS admin_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)

    defaults = [
        ("primary_user", PRIMARY_USER),
        ("primary_pass", PRIMARY_PASS),
        ("secondary_user", "manager"),
        ("secondary_pass", "vaidlyf@123"),
        ("secondary_active", "1")
    ]
    for k, v in defaults:
        cur.execute("INSERT OR IGNORE INTO admin_settings (key, value) VALUES (?, ?)", (k, v))

    cur.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            badge TEXT,
            price INTEGER NOT NULL,
            mrp INTEGER NOT NULL,
            stock INTEGER NOT NULL DEFAULT 0,
            show_price INTEGER NOT NULL DEFAULT 1,
            icon TEXT,
            image_url TEXT DEFAULT '',
            video_url TEXT DEFAULT '',
            short_desc TEXT,
            bio_actives_json TEXT,
            how_to_use_json TEXT,
            faqs_json TEXT
        )
    """)

    cols = [r[1] for r in cur.execute("PRAGMA table_info(products)").fetchall()]
    if "show_price" not in cols:
        cur.execute("ALTER TABLE products ADD COLUMN show_price INTEGER NOT NULL DEFAULT 1")
    if "image_url" not in cols:
        cur.execute("ALTER TABLE products ADD COLUMN image_url TEXT DEFAULT ''")
    if "video_url" not in cols:
        cur.execute("ALTER TABLE products ADD COLUMN video_url TEXT DEFAULT ''")

    cur.execute("""
        CREATE TABLE IF NOT EXISTS coupons (
            code TEXT PRIMARY KEY,
            type TEXT NOT NULL,
            value INTEGER NOT NULL,
            min_order INTEGER NOT NULL DEFAULT 0,
            below_min_percent INTEGER NOT NULL DEFAULT 10,
            desc TEXT,
            active INTEGER NOT NULL DEFAULT 1
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id TEXT PRIMARY KEY,
            order_date TEXT NOT NULL,
            customer_name TEXT NOT NULL,
            customer_phone TEXT NOT NULL,
            customer_pincode TEXT NOT NULL,
            customer_address TEXT NOT NULL,
            items_json TEXT NOT NULL,
            subtotal INTEGER NOT NULL,
            discount INTEGER NOT NULL,
            total INTEGER NOT NULL,
            payment_method TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Confirmed',
            awb TEXT DEFAULT 'Processing Dispatch',
            return_note TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    order_cols = [r[1] for r in cur.execute("PRAGMA table_info(orders)").fetchall()]
    if "return_note" not in order_cols:
        cur.execute("ALTER TABLE orders ADD COLUMN return_note TEXT DEFAULT ''")

    cur.execute("""
        CREATE TABLE IF NOT EXISTS dealers (
            id TEXT PRIMARY KEY,
            applied_date TEXT NOT NULL,
            name TEXT NOT NULL,
            business TEXT NOT NULL,
            phone TEXT NOT NULL,
            city TEXT NOT NULL,
            gst TEXT,
            qty TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    if cur.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
        default_products = [
            ("kit-4step", "Complete 4-Step Hair Revival Kit", "kit", "Bestseller", 1999, 3499, 48, 1, "fa-layer-group", "", "",
             "Spray + Night Serum + Daytime Hair Oil + Cold-Pressed Edible Blend (30-Day Protocol).",
             json.dumps(["1,8-Cineole & 2% EGCG (Scalp Spray)", "Phyto-Lipid & DHT-Block Matrix (Night Serum)", "Micro-Circulation Herbal Complex (Day Oil)", "Cold-Pressed Essential Fatty Acid Blend (Edible)"]),
             json.dumps(["Morning: Apply Bio-Active Scalp Spray on clean roots.", "Daytime: Apply 6-8 drops of Cellular Hair Oil.", "Night: Apply Night Root Repair Serum before sleep.", "Internal: Take 1 tsp Cold-Pressed Edible Blend daily."]),
             json.dumps([{"q": "कितने दिन में असर दिखता है?", "a": "15-21 दिनों में बाल झड़ना कम होता है और 60-90 दिनों में नई जड़ों की मजबूती दिखती है।"}])),
            ("combo-90day", "90-Day Intensive Transformation Combo (2 Kits)", "combo", "Save ₹800", 3699, 6998, 25, 1, "fa-crown", "", "",
             "2 Complete 4-Step Kits for uninterrupted 60-90 day cellular cycle repair.",
             json.dumps(["Full 2-Month Bio-Active Supply", "Priority AI Diet & Gap Tracking", "Free Shipping + Bonus Consultation"]),
             json.dumps(["Follow the 4-Step Daily Ritual consistently for 60-90 days without gaps."]),
             json.dumps([{"q": "2 किट कॉम्बो क्यों लें?", "a": "फॉलिकल साइकिल को पूरा होने में 60-90 दिन लगते हैं।"}])),
            ("prod-spray", "Bio-Active Scalp Spray (100 ml)", "single", "Step 01", 599, 899, 80, 1, "fa-spray-can-sparkles", "", "",
             "Water-based non-greasy follicle stimulator with 1,8-Cineole & 2% Green Tea EGCG.",
             json.dumps(["Rosemary Hydrosol Base", "2% Standardized Green Tea Extract (EGCG)", "500-Dalton Rapid Penetration"]),
             json.dumps(["Spray directly onto scalp parting morning and evening. Do not rinse."]),
             json.dumps([{"q": "क्या इससे बाल चिपचिपे होते हैं?", "a": "नहीं, यह वाटर-बेस्ड हाइड्रोसोल है।"}])),
            ("prod-serum", "Night Root Repair Serum (50 ml)", "single", "Step 02", 699, 999, 62, 1, "fa-droplet", "", "",
             "Concentrated nocturnal scalp serum designed for DHT blockade and root recovery.",
             json.dumps(["Phytosterol Complex", "Cooling Menthol & Natural Thymol", "Lightweight Non-Comedogenic Base"]),
             json.dumps(["Apply 1 ml across thinning zones at night and massage gently."]),
             json.dumps([{"q": "क्या रात भर लगा छोड़ सकते हैं?", "a": "हाँ, यह नाइट रिपेयर के लिए ही बना है।"}])),
            ("prod-edible", "Cold-Pressed Internal Hair Blend (100 ml)", "single", "Step 04", 649, 949, 40, 1, "fa-bottle-droplet", "", "",
             "Pure cold-pressed internal lipid nutrition for systemic follicle strength.",
             json.dumps(["100% Cold-Pressed Botanical Oils", "Rich in Omega-3, Zinc & Antioxidants", "Zero Preservatives"]),
             json.dumps(["Consume 1 teaspoon (5 ml) once daily after meal."]),
             json.dumps([{"q": "क्या इसे खाने में मिला सकते हैं?", "a": "हाँ, सीधे या गुनगुने पानी के साथ लें।"}])),
            ("prod-future", "vaidlyf Peptide Scalp Cleanser (Coming Soon)", "upcoming", "Future Launch", 749, 999, 0, 1, "fa-flask", "", "",
             "Sulfate-free microbiome balancing cleanser. Pre-register on WhatsApp for launch discount.",
             json.dumps(["Amino-Peptide Surfactants", "pH 5.5 Balanced", "Zero SLS / Parabens"]),
             json.dumps(["Launching Q1 2027. Join the priority waitlist."]),
             json.dumps([{"q": "कब लॉन्च होगा?", "a": "जल्द आ रहा है।"}]))
        ]
        cur.executemany("""
            INSERT INTO products VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, default_products)

    if cur.execute("SELECT COUNT(*) FROM coupons").fetchone()[0] == 0:
        default_coupons = [
            ("VAID10", "percent", 10, 0, 10, "10% Off on All Orders (No Minimum)", 1),
            ("FIRST200", "flat", 200, 1500, 10, "Flat ₹200 Off on ₹1,500+ (Below ₹1,500: 10% Off)", 1),
            ("REFERRAL15", "percent", 15, 1500, 10, "15% Off on ₹1,500+ (Below ₹1,500: 10% Off)", 1)
        ]
        cur.executemany("INSERT INTO coupons VALUES (?,?,?,?,?,?,?)", default_coupons)

    conn.commit()
    conn.close()


init_db()


def get_settings_dict(conn):
    rows = conn.execute("SELECT key, value FROM admin_settings").fetchall()
    return {r["key"]: r["value"] for r in rows}


def verify_admin_role(conn, username, password, require_primary=False):
    s = get_settings_dict(conn)
    u = str(username or "").strip()
    p = str(password or "").strip()

    if (u == s.get("primary_user") and p == s.get("primary_pass")) or (u == PRIMARY_USER and p == PRIMARY_PASS):
        return "primary"
    if not require_primary and s.get("secondary_active") == "1":
        if u == s.get("secondary_user") and p == s.get("secondary_pass"):
            return "secondary"
    return None


def get_local_diet(pincode):
    prefix = str(pincode)[:2]
    diets = {
        "38": ("Gujarat", "छाछ (Buttermilk), मेथी दाना और अंकुरित मूंग — बालों की जड़ों को ठंडक और पोषण देता है।"),
        "39": ("South Gujarat / Surat", "छाछ (Buttermilk), भीगे हुए बादाम, मेथी दाना और अंकुरित मूंग लें।"),
        "40": ("Maharashtra", "कच्चा नारियल और करी पत्ता रोज़ के भोजन में शामिल करें।"),
        "11": ("Delhi NCR", "पालक सूप और भुने हुए कद्दू के बीज (Pumpkin Seeds) लें।")
    }
    return diets.get(prefix, ("India", "रोज़ाना 7-8 भीगे हुए बादाम, कद्दू के बीज और ताज़ा आंवला लें।"))


def send_whatsapp_message(phone, message):
    if not WATI_API_URL or not WATI_API_TOKEN:
        return False
    try:
        requests.post(
            WATI_API_URL,
            json={"whatsappNumber": phone, "text": message},
            headers={"Authorization": f"Bearer {WATI_API_TOKEN}"},
            timeout=5
        )
        return True
    except Exception:
        return False


@app.route("/")
def home():
    return render_template("index.html")


# ==================== ADMIN LOGIN, RECOVERY & ROLE SETTINGS APIs ====================
@app.route("/api/admin/login", methods=["POST"])
def admin_login():
    data = request.json or {}
    conn = get_db()
    role = verify_admin_role(conn, data.get("username"), data.get("password"), require_primary=False)
    if not role:
        conn.close()
        return jsonify({"error": "Invalid Username/Password or Secondary Access Disabled"}), 403
    s = get_settings_dict(conn)
    conn.close()
    res = {"status": "ok", "role": role}
    if role == "primary":
        res["settings"] = {
            "primaryUser": s.get("primary_user"),
            "primaryPass": s.get("primary_pass"),
            "secondaryUser": s.get("secondary_user"),
            "secondaryPass": s.get("secondary_pass"),
            "secondaryActive": s.get("secondary_active") == "1"
        }
    return jsonify(res)


@app.route("/api/admin/recover", methods=["POST"])
def recover_admin():
    data = request.json or {}
    key = str(data.get("recoveryKey") or "").strip()
    new_user = str(data.get("newUser") or "").strip()
    new_pass = str(data.get("newPass") or "").strip()

    if key != MASTER_RECOVERY_KEY:
        return jsonify({"error": "गलत Master Recovery Key!"}), 403
    if not new_user or not new_pass:
        return jsonify({"error": "नया Username और Password दोनों भरें।"}), 400

    conn = get_db()
    cur = conn.cursor()
    cur.execute("INSERT OR REPLACE INTO admin_settings (key, value) VALUES ('primary_user', ?)", (new_user,))
    cur.execute("INSERT OR REPLACE INTO admin_settings (key, value) VALUES ('primary_pass', ?)", (new_pass,))
    conn.commit()
    s = get_settings_dict(conn)
    conn.close()

    return jsonify({
        "status": "recovered",
        "settings": {
            "primaryUser": s.get("primary_user"),
            "primaryPass": s.get("primary_pass"),
            "secondaryUser": s.get("secondary_user"),
            "secondaryPass": s.get("secondary_pass"),
            "secondaryActive": s.get("secondary_active") == "1"
        }
    })


@app.route("/api/admin/settings", methods=["PUT"])
def update_admin_settings():
    data = request.json or {}
    conn = get_db()
    role = verify_admin_role(conn, data.get("authUser"), data.get("authPass"), require_primary=True)
    if role != "primary":
        conn.close()
        return jsonify({"error": "Only Primary Owner can modify Admin credentials"}), 403

    cur = conn.cursor()
    if data.get("primaryUser"):
        cur.execute("INSERT OR REPLACE INTO admin_settings (key, value) VALUES ('primary_user', ?)", (data["primaryUser"].strip(),))
    if data.get("primaryPass"):
        cur.execute("INSERT OR REPLACE INTO admin_settings (key, value) VALUES ('primary_pass', ?)", (data["primaryPass"].strip(),))
    if "secondaryUser" in data and data["secondaryUser"].strip():
        cur.execute("INSERT OR REPLACE INTO admin_settings (key, value) VALUES ('secondary_user', ?)", (data["secondaryUser"].strip(),))
    if "secondaryPass" in data and data["secondaryPass"].strip():
        cur.execute("INSERT OR REPLACE INTO admin_settings (key, value) VALUES ('secondary_pass', ?)", (data["secondaryPass"].strip(),))
    if "secondaryActive" in data:
        cur.execute("INSERT OR REPLACE INTO admin_settings (key, value) VALUES ('secondary_active', ?)", ("1" if data["secondaryActive"] else "0",))

    conn.commit()
    s = get_settings_dict(conn)
    conn.close()
    return jsonify({
        "status": "updated",
        "settings": {
            "primaryUser": s.get("primary_user"),
            "primaryPass": s.get("primary_pass"),
            "secondaryUser": s.get("secondary_user"),
            "secondaryPass": s.get("secondary_pass"),
            "secondaryActive": s.get("secondary_active") == "1"
        }
    })


@app.route("/api/bootstrap", methods=["GET"])
def bootstrap():
    conn = get_db()
    prods = [
        {
            "id": r["id"], "name": r["name"], "category": r["category"], "badge": r["badge"],
            "price": r["price"], "mrp": r["mrp"], "stock": r["stock"],
            "showPrice": bool(r["show_price"]) if "show_price" in r.keys() and r["show_price"] is not None else True,
            "icon": r["icon"],
            "imageUrl": r["image_url"] or "",
            "videoUrl": r["video_url"] or "",
            "shortDesc": r["short_desc"],
            "bioActives": json.loads(r["bio_actives_json"]),
            "howToUse": json.loads(r["how_to_use_json"]),
            "faqs": json.loads(r["faqs_json"])
        }
        for r in conn.execute("SELECT * FROM products").fetchall()
    ]
    coups = [
        {
            "code": r["code"], "type": r["type"], "value": r["value"],
            "minOrder": r["min_order"], "belowMinPercent": r["below_min_percent"],
            "desc": r["desc"], "active": bool(r["active"])
        }
        for r in conn.execute("SELECT * FROM coupons").fetchall()
    ]
    ords = [
        {
            "id": r["id"], "date": r["order_date"],
            "customer": {
                "name": r["customer_name"], "phone": r["customer_phone"],
                "pincode": r["customer_pincode"], "address": r["customer_address"]
            },
            "items": json.loads(r["items_json"]),
            "subtotal": r["subtotal"], "discount": r["discount"], "total": r["total"],
            "payment": r["payment_method"], "status": r["status"], "awb": r["awb"],
            "returnNote": r["return_note"] if "return_note" in r.keys() and r["return_note"] else ""
        }
        for r in conn.execute("SELECT * FROM orders ORDER BY order_date DESC, created_at DESC").fetchall()
    ]
    dlrs = [
        {
            "id": r["id"], "date": r["applied_date"], "name": r["name"],
            "business": r["business"], "phone": r["phone"], "city": r["city"],
            "gst": r["gst"], "qty": r["qty"]
        }
        for r in conn.execute("SELECT * FROM dealers ORDER BY created_at DESC").fetchall()
    ]
    conn.close()
    return jsonify({"products": prods, "coupons": coups, "orders": ords, "dealers": dlrs})


@app.route("/api/orders", methods=["POST"])
def create_order():
    data = request.json
    cust = data["customer"]
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        INSERT OR REPLACE INTO orders
        (id, order_date, customer_name, customer_phone, customer_pincode, customer_address,
         items_json, subtotal, discount, total, payment_method, status, awb, return_note)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, (
        data["id"], data["date"], cust["name"], cust["phone"], cust["pincode"], cust["address"],
        json.dumps(data["items"]), data["subtotal"], data["discount"], data["total"],
        data["payment"], data.get("status", "Confirmed"), data.get("awb", "Processing Dispatch"),
        data.get("returnNote", "")
    ))
    for item in data["items"]:
        cur.execute("UPDATE products SET stock = MAX(0, stock - ?) WHERE id = ?", (item["qty"], item["id"]))
    conn.commit()
    conn.close()

    region, diet = get_local_diet(cust["pincode"])
    cust_msg = f"Namaste {cust['name']}! Your vaidlyf Order {data['id']} (₹{data['total']}) is Confirmed.\n\n🌿 *Local Diet Tip ({region}):* {diet}"
    owner_msg = (
        f"🚨 NEW VAIDLYF ORDER!\n"
        f"Order ID: {data['id']}\n"
        f"Customer: {cust['name']} ({cust['phone']})\n"
        f"Pincode: {cust['pincode']}\n"
        f"Amount: ₹{data['total']} ({data['payment']})"
    )
    send_whatsapp_message(cust["phone"], cust_msg)
    send_whatsapp_message(ADMIN_WHATSAPP, owner_msg)

    return jsonify({"status": "success", "order_id": data["id"]})


@app.route("/api/orders/<order_id>/status", methods=["PUT"])
def update_order_status(order_id):
    data = request.json or {}
    conn = get_db()
    role = verify_admin_role(conn, data.get("authUser"), data.get("authPass"), require_primary=False)
    if not role:
        conn.close()
        return jsonify({"error": "Unauthorized"}), 403

    cur = conn.cursor()
    if "address" in data and data["address"] is not None:
        cur.execute(
            "UPDATE orders SET customer_address = ?, customer_pincode = ? WHERE id = ?",
            (data["address"].strip(), str(data.get("pincode", "")).strip(), order_id)
        )
    cur.execute(
        "UPDATE orders SET status = ?, awb = ?, return_note = ? WHERE id = ?",
        (data["status"], data.get("awb", ""), data.get("returnNote", ""), order_id)
    )
    conn.commit()
    conn.close()
    return jsonify({"status": "updated"})


@app.route("/api/products/<product_id>", methods=["PUT"])
def update_product(product_id):
    data = request.json or {}
    conn = get_db()
    role = verify_admin_role(conn, data.get("authUser"), data.get("authPass"), require_primary=False)
    if not role:
        conn.close()
        return jsonify({"error": "Unauthorized"}), 403

    if role == "primary":
        show_price_val = 1 if data.get("showPrice", True) else 0
        conn.execute(
            "UPDATE products SET price = ?, stock = ?, show_price = ?, image_url = ?, video_url = ? WHERE id = ?",
            (data["price"], data["stock"], show_price_val, data.get("imageUrl", ""), data.get("videoUrl", ""), product_id)
        )
    else:
        conn.execute(
            "UPDATE products SET stock = ?, image_url = ?, video_url = ? WHERE id = ?",
            (data["stock"], data.get("imageUrl", ""), data.get("videoUrl", ""), product_id)
        )
    conn.commit()
    conn.close()
    return jsonify({"status": "updated"})


@app.route("/api/coupons/<code>", methods=["PUT"])
def update_coupon(code):
    data = request.json or {}
    conn = get_db()
    role = verify_admin_role(conn, data.get("authUser"), data.get("authPass"), require_primary=True)
    if role != "primary":
        conn.close()
        return jsonify({"error": "Only Primary Owner can edit coupons"}), 403
    conn.execute("UPDATE coupons SET active = ?, min_order = ? WHERE code = ?", (1 if data["active"] else 0, data["minOrder"], code))
    conn.commit()
    conn.close()
    return jsonify({"status": "updated"})


@app.route("/api/dealers", methods=["POST"])
def create_dealer():
    d = request.json
    conn = get_db()
    conn.execute("""
        INSERT OR REPLACE INTO dealers (id, applied_date, name, business, phone, city, gst, qty)
        VALUES (?,?,?,?,?,?,?,?)
    """, (d["id"], d["date"], d["name"], d["business"], d["phone"], d["city"], d.get("gst", "N/A"), d["qty"]))
    conn.commit()
    conn.close()
    owner_msg = (
        f"🤝 NEW DEALER ENQUIRY ({d['id']})\n"
        f"Firm: {d['business']} ({d['name']})\n"
        f"City: {d['city']} | Phone: {d['phone']}\n"
        f"Bulk Qty: {d['qty']}"
    )
    send_whatsapp_message(ADMIN_WHATSAPP, owner_msg)
    return jsonify({"status": "saved"})


@app.route("/api/admin/export/orders.csv", methods=["GET"])
def export_orders_csv():
    conn = get_db()
    role = verify_admin_role(conn, request.args.get("u"), request.args.get("p"), require_primary=False)
    if not role:
        conn.close()
        return jsonify({"error": "Unauthorized"}), 403
    rows = conn.execute("SELECT * FROM orders ORDER BY order_date DESC, created_at DESC").fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Order ID", "Date", "Customer Name", "Phone", "Pincode", "Address",
        "Address Status", "Items", "Subtotal", "Discount", "Total", "Payment",
        "Order Status", "AWB", "Return Note"
    ])
    for r in rows:
        items_str = "; ".join([f"{i['name']} x{i['qty']}" for i in json.loads(r["items_json"])])
        addr = (r["customer_address"] or "").strip()
        pin = (r["customer_pincode"] or "").strip()
        addr_flag = "MISSING/INCOMPLETE" if (len(addr) < 10 or len(pin) != 6 or not pin.isdigit()) else "OK"
        ret_note = r["return_note"] if "return_note" in r.keys() and r["return_note"] else ""
        writer.writerow([
            r["id"], r["order_date"], r["customer_name"], r["customer_phone"],
            pin, addr, addr_flag, items_str, r["subtotal"], r["discount"],
            r["total"], r["payment_method"], r["status"], r["awb"], ret_note
        ])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=vaidlyf_orders.csv"}
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)
