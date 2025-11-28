from flask import Flask, render_template, request, redirect, url_for, session, jsonify
import sqlite3
import os
from datetime import datetime

app = Flask(__name__)
app.secret_key = "secret123"

DB_PATH = "farm_connect.db"

# ------------------ HELPERS ------------------
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    return conn

def column_exists(conn, table, column):
    c = conn.cursor()
    c.execute(f"PRAGMA table_info({table})")
    cols = c.fetchall()
    return any(col[1] == column for col in cols)

# ------------------ DATABASE INIT & MIGRATION ------------------
def init_db():
    conn = get_conn()
    c = conn.cursor()
    # Farmers
    c.execute("""CREATE TABLE IF NOT EXISTS farmers (
                    farmer_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT,
                    phone TEXT,
                    location TEXT,
                    password TEXT)""")
    # Buyers
    c.execute("""CREATE TABLE IF NOT EXISTS buyers (
                    buyer_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT,
                    phone TEXT,
                    location TEXT,
                    password TEXT)""")
    # Crops
    c.execute("""CREATE TABLE IF NOT EXISTS crops (
                    crop_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    farmer_id INTEGER,
                    crop_name TEXT,
                    price_per_kg REAL,
                    quantity REAL)""")
    # Orders
    c.execute("""CREATE TABLE IF NOT EXISTS orders (
                    order_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    buyer_id INTEGER,
                    crop_id INTEGER,
                    quantity REAL,
                    total_price REAL)""")
    # Carts
    c.execute("""CREATE TABLE IF NOT EXISTS cart_items (
                    cart_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    buyer_id INTEGER,
                    crop_id INTEGER,
                    quantity REAL)""")
    conn.commit()

    # Add new columns if missing (status, timestamps, seen flags)
    if not column_exists(conn, "orders", "status"):
        c.execute("ALTER TABLE orders ADD COLUMN status TEXT DEFAULT 'Pending'")
    if not column_exists(conn, "orders", "created_at"):
        c.execute("ALTER TABLE orders ADD COLUMN created_at TEXT")
    if not column_exists(conn, "orders", "farmer_seen"):
        c.execute("ALTER TABLE orders ADD COLUMN farmer_seen INTEGER DEFAULT 0")
    if not column_exists(conn, "orders", "buyer_seen"):
        c.execute("ALTER TABLE orders ADD COLUMN buyer_seen INTEGER DEFAULT 0")

    # Delivery fields: type, address, fee
    if not column_exists(conn, "orders", "delivery_type"):
        c.execute("ALTER TABLE orders ADD COLUMN delivery_type TEXT DEFAULT 'home'")
    if not column_exists(conn, "orders", "delivery_address"):
        c.execute("ALTER TABLE orders ADD COLUMN delivery_address TEXT")
    if not column_exists(conn, "orders", "delivery_fee"):
        c.execute("ALTER TABLE orders ADD COLUMN delivery_fee REAL DEFAULT 0")

    conn.commit()
    conn.close()

# ------------------ HOME PAGE ------------------
@app.route("/")
def index():
    return render_template("index.html")

# ------------------ FARMER SECTION ------------------
@app.route('/register_farmer', methods=['GET', 'POST'])
def register_farmer():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        phone = request.form.get('phone', '').strip()
        location = request.form.get('location', '').strip()
        password = request.form.get('password', '').strip()

        # Validation
        if len(name) < 2:
            return "பெயர் குறைந்தது 2 எழுத்துகள் இருக்க வேண்டும்.", 400

        if not phone.isdigit() or len(phone) != 10:
            return "மொபைல் எண் 10 இலக்கங்கள் இருக்க வேண்டும்.", 400

        if not location:
            return "இருப்பிடம் உள்ளிடவும்.", 400

        if not password:
            return "கடவுச்சொல்லை உள்ளிடவும்.", 400

        # Save into DB
        conn = get_conn()
        c = conn.cursor()
        c.execute("INSERT INTO farmers (name, phone, location, password) VALUES (?, ?, ?, ?)",
                  (name, phone, location, password))
        conn.commit()
        conn.close()

        return "பதிவு வெற்றிகரமாக முடிந்தது!"

    return render_template('register_farmer.html')



@app.route('/login_farmer', methods=['GET', 'POST'])
def login_farmer():
    if request.method == "POST":
        phone = request.form["phone"].strip()
        password = request.form["password"].strip()

        conn = get_conn()
        c = conn.cursor()
        c.execute("SELECT * FROM farmers WHERE phone=? AND password=?", (phone, password))
        farmer = c.fetchone()
        conn.close()

        if farmer:
            session["farmer_id"] = farmer[0]
            return redirect(url_for("farmer_dashboard"))
        else:
            return "❌ தவறான உள்நுழைவு. மீண்டும் முயற்சிக்கவும்."

    # GET request → show login page
    return render_template("login_farmer.html")


@app.route("/farmer_dashboard")
def farmer_dashboard():
    if "farmer_id" not in session:
        return redirect(url_for("login_farmer"))

    farmer_id = session["farmer_id"]
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM crops WHERE farmer_id=?", (farmer_id,))
    total_crops = c.fetchone()[0]

    c.execute("""SELECT COUNT(*) FROM orders
                 JOIN crops ON orders.crop_id = crops.crop_id
                 WHERE crops.farmer_id=? AND orders.status='Pending'""", (farmer_id,))
    pending_orders = c.fetchone()[0]

    c.execute("""SELECT COUNT(*) FROM orders
                 JOIN crops ON orders.crop_id = crops.crop_id
                 WHERE crops.farmer_id=? AND orders.farmer_seen=0""", (farmer_id,))
    unseen_count = c.fetchone()[0]

    # IMPORTANT: include crop_id so template can link to edit_crop
    c.execute("""SELECT crop_id, crop_name, price_per_kg, quantity 
                 FROM crops WHERE farmer_id=?""", (farmer_id,))
    my_crops = c.fetchall()

    conn.close()
    return render_template("farmer_dashboard.html",
                           total_crops=total_crops,
                           pending_orders=pending_orders,
                           unseen_count=unseen_count,
                           my_crops=my_crops)

# Add crop route (was missing previously)
@app.route("/add_crop", methods=["GET", "POST"])
def add_crop():
    if "farmer_id" not in session:
        return redirect(url_for("login_farmer"))

    if request.method == "POST":
        crop_name = request.form.get("crop_name", "").strip()
        try:
            price = float(request.form.get("price", "0") or 0)
            quantity = float(request.form.get("quantity", "0") or 0)
        except:
            return "Invalid input", 400

        conn = get_conn()
        c = conn.cursor()
        c.execute("INSERT INTO crops (farmer_id, crop_name, price_per_kg, quantity) VALUES (?, ?, ?, ?)",
                  (session["farmer_id"], crop_name, price, quantity))
        conn.commit()
        conn.close()
        return redirect(url_for("farmer_dashboard"))

    return render_template("add_crop.html")

# Edit a crop (farmer can change name, price, quantity)
@app.route("/edit_crop/<int:crop_id>", methods=["GET", "POST"])
def edit_crop(crop_id):
    # ensure farmer is logged in
    if "farmer_id" not in session:
        return redirect(url_for("login_farmer"))

    farmer_id = session["farmer_id"]
    conn = get_conn()
    conn.row_factory = sqlite3.Row
    c = conn.cursor()

    # verify crop belongs to logged-in farmer
    c.execute("SELECT crop_id, farmer_id, crop_name, price_per_kg, quantity FROM crops WHERE crop_id=?", (crop_id,))
    row = c.fetchone()
    if not row:
        conn.close()
        return "❌ Crop not found."

    row = dict(row)
    if int(row["farmer_id"]) != int(farmer_id):
        conn.close()
        return "❌ You are not allowed to edit this crop.", 403

    if request.method == "POST":
        # read submitted values
        new_name = request.form.get("crop_name", row["crop_name"]).strip()
        try:
            new_price = float(request.form.get("price_per_kg", row["price_per_kg"]))
        except:
            conn.close()
            return "❌ Invalid price."

        try:
            new_qty = float(request.form.get("quantity", row["quantity"]))
        except:
            conn.close()
            return "❌ Invalid quantity."

        # update DB
        c.execute("UPDATE crops SET crop_name=?, price_per_kg=?, quantity=? WHERE crop_id=?",
                  (new_name, new_price, new_qty, crop_id))
        conn.commit()
        conn.close()
        return redirect(url_for("farmer_dashboard"))

    conn.close()
    # render form with current values
    return render_template("edit_crop.html", crop=row)

@app.route("/delete_crop/<int:crop_id>", methods=["POST"])
def delete_crop(crop_id):
    if "farmer_id" not in session:
        return redirect(url_for("login_farmer"))

    farmer_id = session["farmer_id"]

    conn = get_conn()
    c = conn.cursor()

    # Check crop belongs to farmer
    c.execute("SELECT farmer_id FROM crops WHERE crop_id=?", (crop_id,))
    row = c.fetchone()

    if not row:
        conn.close()
        return "❌ பயிர் கிடைக்கவில்லை."

    if row[0] != farmer_id:
        conn.close()
        return "❌ இந்த பயிரை நீக்க உங்களுக்கு அனுமதி இல்லை.", 403

    # Delete crop
    c.execute("DELETE FROM crops WHERE crop_id=?", (crop_id,))
    conn.commit()
    conn.close()

    return redirect(url_for("farmer_dashboard"))


@app.route("/farmer_orders")
def farmer_orders():
    if "farmer_id" not in session:
        return redirect(url_for("login_farmer"))

    farmer_id = session["farmer_id"]
    conn = get_conn()
    # return rows with column names
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("""SELECT orders.order_id, crops.crop_name, orders.quantity, orders.total_price,
                        orders.status, orders.created_at, orders.farmer_seen,
                        buyers.name AS buyer_name, buyers.phone AS buyer_phone, buyers.location AS buyer_location,
                        orders.delivery_type, orders.delivery_address, orders.delivery_fee
                 FROM orders
                 JOIN crops ON orders.crop_id = crops.crop_id
                 JOIN buyers ON orders.buyer_id = buyers.buyer_id
                 WHERE crops.farmer_id=?
                 ORDER BY orders.created_at DESC""", (farmer_id,))
    rows = c.fetchall()
    conn.close()

    # Convert Row -> dict so template can use dot-notation: order.order_id
    orders = [dict(r) for r in rows]

    return render_template("farmer_orders.html", orders=orders)

@app.route("/update_order_status/<int:order_id>", methods=["POST"])
def update_order_status(order_id):
    if "farmer_id" not in session:
        return redirect(url_for("login_farmer"))

    new_status = request.form.get("status")
    if new_status not in ["Pending", "Accepted", "Declined", "Completed"]:
        return "Invalid status", 400

    conn = get_conn()
    c = conn.cursor()
    c.execute("UPDATE orders SET status=?, farmer_seen=1, buyer_seen=0 WHERE order_id=?", (new_status, order_id))
    conn.commit()
    conn.close()
    return redirect(url_for("farmer_orders"))

@app.route("/edit_order/<int:order_id>", methods=["GET", "POST"])
def edit_order(order_id):
    if "farmer_id" not in session:
        return redirect(url_for("login_farmer"))

    conn = get_conn()
    c = conn.cursor()
    c.execute("""SELECT orders.order_id, crops.crop_name, orders.quantity, orders.total_price,
                        crops.price_per_kg
                 FROM orders
                 JOIN crops ON orders.crop_id=crops.crop_id
                 WHERE orders.order_id=?""", (order_id,))
    order = c.fetchone()

    if not order:
        conn.close()
        return "❌ Order not found"

    if request.method == "POST":
        crop_name = request.form["crop_name"]
        qty = float(request.form["quantity"])
        price = float(request.form["price"])

        c.execute("UPDATE crops SET crop_name=?, price_per_kg=?, quantity=? WHERE crop_id=(SELECT crop_id FROM orders WHERE order_id=?)",
                  (crop_name, price, qty, order_id))

        total_price = qty * price
        c.execute("UPDATE orders SET quantity=?, total_price=?, status='Pending', buyer_seen=0 WHERE order_id=?",
                  (qty, total_price, order_id))

        conn.commit()
        conn.close()
        return redirect(url_for("farmer_orders"))

    conn.close()
    return render_template("edit_order.html", order=order)

@app.route("/mark_orders_seen", methods=["POST"])
def mark_orders_seen():
    if "farmer_id" not in session:
        return redirect(url_for("login_farmer"))

    farmer_id = session["farmer_id"]
    conn = get_conn()
    c = conn.cursor()
    c.execute("""UPDATE orders SET farmer_seen=1
                 WHERE order_id IN (
                     SELECT orders.order_id FROM orders 
                     JOIN crops ON orders.crop_id=crops.crop_id 
                     WHERE crops.farmer_id=?
                 )""", (farmer_id,))
    conn.commit()
    conn.close()
    return redirect(url_for("farmer_orders"))

@app.route("/farmer_unseen_count")
def farmer_unseen_count():
    if "farmer_id" not in session:
        return jsonify({"count": 0})
    farmer_id = session["farmer_id"]
    conn = get_conn()
    c = conn.cursor()
    c.execute("""SELECT COUNT(*) FROM orders JOIN crops ON orders.crop_id=crops.crop_id
                 WHERE crops.farmer_id=? AND orders.farmer_seen=0""", (farmer_id,))
    cnt = c.fetchone()[0]
    conn.close()
    return jsonify({"count": cnt})

# ------------------ BUYER SECTION ------------------
@app.route("/register_buyer", methods=["GET", "POST"])
def register_buyer():
    if request.method == "POST":
        name = request.form["name"]
        phone = request.form["phone"]
        location = request.form["location"]
        password = request.form["password"]

        conn = get_conn()
        c = conn.cursor()
        c.execute("INSERT INTO buyers (name, phone, location, password) VALUES (?, ?, ?, ?)",
                  (name, phone, location, password))
        conn.commit()
        conn.close()
        return redirect(url_for("index"))
    return render_template("register_buyer.html")

@app.route("/login_buyer", methods=["GET", "POST"])
def login_buyer():
    if request.method == "POST":
        phone = request.form["phone"]
        password = request.form["password"]

        conn = get_conn()
        c = conn.cursor()
        c.execute("SELECT * FROM buyers WHERE phone=? AND password=?", (phone, password))
        buyer = c.fetchone()
        conn.close()

        if buyer:
            session["buyer_id"] = buyer[0]
            return redirect(url_for("view_crops"))
        else:
            return "❌ தவறான உள்நுழைவு. மீண்டும் முயற்சிக்கவும்."
    return render_template("login_buyer.html")

@app.route("/view_crops", methods=["GET", "POST"])
def view_crops():
    if "buyer_id" not in session:
        return redirect(url_for("login_buyer"))

    q_name = request.values.get("q_name", "").strip()
    q_location = request.values.get("q_location", "").strip()
    q_min = request.values.get("q_min", "").strip()
    q_max = request.values.get("q_max", "").strip()

    sql = """SELECT crops.crop_id, crops.crop_name, crops.price_per_kg, crops.quantity,
                    farmers.name, farmers.location
             FROM crops JOIN farmers ON crops.farmer_id=farmers.farmer_id"""
    params = []
    filters = []
    if q_name:
        filters.append("LOWER(crops.crop_name) LIKE ?")
        params.append(f"%{q_name.lower()}%")
    if q_location:
        filters.append("LOWER(farmers.location) LIKE ?")
        params.append(f"%{q_location.lower()}%")
    if q_min:
        try:
            float(q_min); filters.append("crops.price_per_kg >= ?"); params.append(q_min)
        except: pass
    if q_max:
        try:
            float(q_max); filters.append("crops.price_per_kg <= ?"); params.append(q_max)
        except: pass
    if filters:
        sql += " WHERE " + " AND ".join(filters)

    conn = get_conn()
    c = conn.cursor()
    c.execute(sql, params)
    crops = c.fetchall()
    conn.close()

    return render_template("view_crops.html", crops=crops,
                           q_name=q_name, q_location=q_location, q_min=q_min, q_max=q_max)

@app.route("/buy_crop/<int:crop_id>", methods=["GET", "POST"])
def buy_crop(crop_id):
    if "buyer_id" not in session:
        return redirect(url_for("login_buyer"))

    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT crop_name, price_per_kg, quantity, farmer_id FROM crops WHERE crop_id=?", (crop_id,))
    crop = c.fetchone()
    if not crop:
        conn.close()
        return "❌ பயிர் கிடைக்கவில்லை"

    if request.method == "POST":
        try:
            qty = float(request.form["quantity"])
        except:
            conn.close()
            return "❌ தவறான அளவு."

        # read delivery fields from form (if present)
        delivery_type = request.form.get("delivery_type", "home")
        delivery_address = request.form.get("delivery_address", "").strip()
        # simple validation
        if delivery_type == "home" and delivery_address == "":
            conn.close()
            return "Please provide delivery address for home delivery.", 400

        if qty <= 0 or qty > crop[2]:
            conn.close()
            return "❌ தவறான அளவு அல்லது போதுமான இருப்பு இல்லை."

        total_price = qty * crop[1]
        now = datetime.utcnow().isoformat()
        # compute a simple delivery fee rule
        delivery_fee = 0.0
        if delivery_type == "home":
            delivery_fee = 30.0 if total_price < 500 else 0.0

        c.execute("""INSERT INTO orders (buyer_id, crop_id, quantity, total_price, status, created_at, farmer_seen, buyer_seen,
                                        delivery_type, delivery_address, delivery_fee)
                     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                  (session["buyer_id"], crop_id, qty, total_price, "Pending", now, 0, 0,
                   delivery_type, delivery_address if delivery_type == "home" else None, delivery_fee))
        c.execute("UPDATE crops SET quantity = quantity - ? WHERE crop_id=?", (qty, crop_id))
        conn.commit()
        conn.close()
        return redirect(url_for("my_orders"))

    conn.close()
    return render_template("buy_crop.html", crop=crop)

# ------------------ MY ORDERS ------------------
@app.route("/my_orders")
def my_orders():
    if "buyer_id" not in session:
        return redirect(url_for("login_buyer"))

    buyer_id = session["buyer_id"]
    conn = get_conn()
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("""SELECT orders.order_id, crops.crop_name, orders.quantity, orders.total_price,
                        orders.status, orders.created_at, farmers.name, farmers.phone, farmers.location,
                        orders.buyer_seen, orders.delivery_type, orders.delivery_address, orders.delivery_fee
                 FROM orders
                 JOIN crops ON orders.crop_id=crops.crop_id
                 JOIN farmers ON crops.farmer_id=farmers.farmer_id
                 WHERE orders.buyer_id=?
                 ORDER BY orders.created_at DESC""", (buyer_id,))
    rows = c.fetchall()

    conn.close()

    orders = [dict(r) for r in rows]
    # Count unseen orders
    unseen_count = sum(1 for order in orders if order.get("buyer_seen") == 0)

    return render_template("my_orders.html", orders=orders, unseen_count=unseen_count)

# ------------------ CART SYSTEM ------------------
@app.route("/add_to_cart/<int:crop_id>", methods=["POST"])
def add_to_cart(crop_id):
    if "buyer_id" not in session:
        return redirect(url_for("login_buyer"))

    qty = request.form.get("quantity")
    try:
        qty = float(qty)
        if qty <= 0:
            raise ValueError()
    except:
        return "❌ தவறான அளவு."

    buyer_id = session["buyer_id"]
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT cart_id, quantity FROM cart_items WHERE buyer_id=? AND crop_id=?", (buyer_id, crop_id))
    row = c.fetchone()
    if row:
        new_qty = row[1] + qty
        c.execute("UPDATE cart_items SET quantity=? WHERE cart_id=?", (new_qty, row[0]))
    else:
        c.execute("INSERT INTO cart_items (buyer_id, crop_id, quantity) VALUES (?, ?, ?)", (buyer_id, crop_id, qty))
    conn.commit()
    conn.close()
    return redirect(url_for("view_cart"))

@app.route("/view_cart")
def view_cart():
    if "buyer_id" not in session:
        return redirect(url_for("login_buyer"))
    buyer_id = session["buyer_id"]
    conn = get_conn()
    c = conn.cursor()
    c.execute("""SELECT cart_items.cart_id, crops.crop_id, crops.crop_name, cart_items.quantity, crops.price_per_kg, (cart_items.quantity*crops.price_per_kg) as total
                 FROM cart_items JOIN crops ON cart_items.crop_id=crops.crop_id
                 WHERE cart_items.buyer_id=?""", (buyer_id,))
    items = c.fetchall()
    conn.close()
    return render_template("cart.html", items=items)

@app.route("/remove_cart/<int:cart_id>", methods=["POST"])
def remove_cart(cart_id):
    if "buyer_id" not in session:
        return redirect(url_for("login_buyer"))
    conn = get_conn()
    c = conn.cursor()
    c.execute("DELETE FROM cart_items WHERE cart_id=?", (cart_id,))
    conn.commit()
    conn.close()
    return redirect(url_for("view_cart"))

@app.route("/checkout", methods=["POST"])
def checkout():
    if "buyer_id" not in session:
        return redirect(url_for("login_buyer"))
    buyer_id = session["buyer_id"]
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT cart_id, crop_id, quantity FROM cart_items WHERE buyer_id=?", (buyer_id,))
    cart = c.fetchall()
    if not cart:
        conn.close()
        return "Cart is empty."

    # read delivery fields from the posted form (default to 'home')
    delivery_type = request.form.get("delivery_type", "home")
    delivery_address = request.form.get("delivery_address", "").strip()

    # if home delivery, require address
    if delivery_type == "home" and delivery_address == "":
        conn.close()
        return "Please provide delivery address for home delivery.", 400

    now = datetime.utcnow().isoformat()

    # compute subtotal to decide fee (optional)
    subtotal = 0.0
    for cart_id, crop_id, qty in cart:
        c.execute("SELECT price_per_kg FROM crops WHERE crop_id=?", (crop_id,))
        price_row = c.fetchone()
        if price_row:
            subtotal += price_row[0] * qty

    # simple delivery fee rule: flat 30 if subtotal<500, else 0
    delivery_fee = 0.0
    if delivery_type == "home":
        delivery_fee = 30.0 if subtotal < 500 else 0.0

    for cart_id, crop_id, qty in cart:
        c.execute("SELECT quantity, price_per_kg FROM crops WHERE crop_id=?", (crop_id,))
        row = c.fetchone()
        if not row:
            continue
        stock, price = row
        if qty > stock:
            continue
        total_price = qty * price
        c.execute("""INSERT INTO orders (buyer_id, crop_id, quantity, total_price, status, created_at, farmer_seen, buyer_seen,
                                         delivery_type, delivery_address, delivery_fee)
                     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                  (buyer_id, crop_id, qty, total_price, "Pending", now, 0, 0,
                   delivery_type, delivery_address if delivery_type == "home" else None, delivery_fee))
        c.execute("UPDATE crops SET quantity = quantity - ? WHERE crop_id=?", (qty, crop_id))
        c.execute("DELETE FROM cart_items WHERE cart_id=?", (cart_id,))
    conn.commit()
    conn.close()
    return redirect(url_for("my_orders"))

# ------------------ BUYER ORDERS ------------------
@app.route("/order_detail/<int:order_id>")
def order_detail(order_id):
    if "buyer_id" not in session:
        return redirect(url_for("login_buyer"))

    buyer_id = session["buyer_id"]
    conn = get_conn()
    conn.row_factory = sqlite3.Row
    c = conn.cursor()

    c.execute("""
        SELECT 
            orders.order_id, 
            crops.crop_name, 
            orders.quantity, 
            crops.price_per_kg,
            orders.total_price,

            farmers.name AS farmer_name, 
            farmers.phone AS farmer_phone, 
            farmers.location AS farmer_location,

            buyers.name AS buyer_name, 
            buyers.phone AS buyer_phone, 
            buyers.location AS buyer_location,

            orders.status, 
            orders.created_at,
            orders.delivery_type,
            orders.delivery_address,
            orders.delivery_fee

        FROM orders
        JOIN crops ON orders.crop_id = crops.crop_id
        JOIN farmers ON crops.farmer_id = farmers.farmer_id
        JOIN buyers ON orders.buyer_id = buyers.buyer_id
        WHERE orders.order_id = ? AND orders.buyer_id = ?
    """, (order_id, buyer_id))

    row = c.fetchone()
    conn.close()

    if not row:
        return "❌ Order not found."

    order = dict(row)
    return render_template("order_detail.html", order=order)

@app.route("/cancel_order/<int:order_id>", methods=["POST"])
def cancel_order(order_id):
    if "buyer_id" not in session:
        return redirect(url_for("login_buyer"))

    buyer_id = session["buyer_id"]
    conn = get_conn()
    c = conn.cursor()

    c.execute("SELECT crop_id, quantity, status FROM orders WHERE order_id=? AND buyer_id=?", (order_id, buyer_id))
    row = c.fetchone()
    if not row:
        conn.close()
        return "❌ ஆர்டர் கிடைக்கவில்லை"
    crop_id, qty, status = row

    if status != "Pending":
        conn.close()
        return "❌ ரத்து செய்ய இயலாது."

    c.execute("UPDATE crops SET quantity = quantity + ? WHERE crop_id=?", (qty, crop_id))
    c.execute("UPDATE orders SET status='Cancelled', buyer_seen=0 WHERE order_id=?", (order_id,))
    conn.commit()
    conn.close()

    return redirect(url_for("my_orders"))

@app.route("/buyer_unseen_count")
def buyer_unseen_count():
    if "buyer_id" not in session:
        return jsonify({"count": 0})
    buyer_id = session["buyer_id"]
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM orders WHERE buyer_id=? AND buyer_seen=0", (buyer_id,))
    cnt = c.fetchone()[0]
    conn.close()
    return jsonify({"count": cnt})

@app.route("/mark_buyer_seen", methods=["POST"])
def mark_buyer_seen():
    if "buyer_id" not in session:
        return redirect(url_for("login_buyer"))
    buyer_id = session["buyer_id"]
    conn = get_conn()
    c = conn.cursor()
    c.execute("UPDATE orders SET buyer_seen=1 WHERE buyer_id=?", (buyer_id,))
    conn.commit()
    conn.close()
    return redirect(url_for("my_orders"))

# ------------------ MAIN ------------------
if __name__ == "__main__":
    init_db()
    app.run(debug=True)
