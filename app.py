import os
import cv2
import time
import random
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, session, jsonify, flash, Response
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from ultralytics import YOLO

app = Flask(__name__)
app.secret_key = 'smartware_ai_capstone_secret_key'

# --- 1. MYSQL CONNECTION CONFIGURATION (XAMPP) ---
app.config['SQLALCHEMY_DATABASE_URI'] = 'mysql+mysqlconnector://root:@localhost/smartware_db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

# --- 2. DATABASE MODELS ---

# Table para sa mga Users (Login/Registration)
class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False) 
    role = db.Column(db.String(20), nullable=False)      


class InventoryLog(db.Model):
    __tablename__ = 'inventory_logs'
    id = db.Column(db.Integer, primary_key=True)
    package_id = db.Column(db.String(50), nullable=False)   # E.g., SKU-1023, PKG-9921
    package_name = db.Column(db.String(100), nullable=False) # E.g., Electronics Box, Raw Materials
    status = db.Column(db.String(20), nullable=False)       # 'INBOUND' o 'OUTBOUND'
    timestamp = db.Column(db.DateTime, default=datetime.now) 


with app.app_context():
    db.create_all()


# --- 3. AUTHENTICATION ROUTES (LOGIN, REGISTER, LOGOUT) ---

@app.route('/')
def root():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user_input = request.form.get('username')
        pass_input = request.form.get('password')
        
        user = User.query.filter_by(username=user_input).first()
        
        if user and check_password_hash(user.password, pass_input):
            session['user_id'] = user.id
            session['username'] = user.username
            session['user_role'] = user.role
            return redirect(url_for('dashboard'))
        else:
            flash('Incorrect Username or Password!', 'error')
            return redirect(url_for('login')) 

    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        role = request.form.get('role')
        
        existing_user = User.query.filter_by(username=username).first()
        if existing_user:
            flash('Username has already been taken', 'error')
            return redirect(url_for('register'))

        hashed_password = generate_password_hash(password, method='pbkdf2:sha256')
        
        new_user = User(username=username, password=hashed_password, role=role)
        db.session.add(new_user)
        db.session.commit()
        
        flash('Account successfully created!', 'success')
        return redirect(url_for('login'))
        
    return render_template('register.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))


# --- 4. CORE APPLICATION ROUTES ---

@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    
    all_users = User.query.all()
    
    
    return render_template('index.html', current_user_role=session.get('user_role'), all_users=all_users)


# --- 5. REAL-TIME WAREHOUSE DATA & HARDWARE API ENDPOINTS ---

@app.route('/admin/register-item', methods=['POST'])
def admin_register_item():
    """
    BAGO: Endpoint para sa manual Inventory Entry Form sa dashboard.
    Nagpapasok ng log direkta sa database mula sa admin panel.
    """
    if 'user_id' not in session:
        return redirect(url_for('login'))
        
    pkg_id = request.form.get('package_id')
    pkg_name = request.form.get('package_name')
    category = request.form.get('category') # Magagamit sa pangalan o analytics
    
    if not pkg_id or not pkg_name:
        flash('Please fill up all inventory fields!', 'error')
        return redirect(url_for('dashboard'))
        
    
    full_pkg_name = f"{pkg_name} ({category})"
    
    # Default na 'INBOUND' ang manual registration ng bagong item sa storage
    new_log = InventoryLog(package_id=pkg_id, package_name=full_pkg_name, status='INBOUND')
    db.session.add(new_log)
    db.session.commit()
    
    flash(f'Successfully registered {pkg_id} to warehouse stock!', 'success')
    return redirect(url_for('dashboard'))


@app.route('/api/inbound', methods=['POST'])
def add_inbound():
    data = request.get_json() if request.is_json else request.form
    
    pkg_id = data.get('package_id')
    pkg_name = data.get('package_name')
    action = data.get('status', 'INBOUND').upper() 
    
    if not pkg_id or not pkg_name:
        return jsonify({"status": "failed", "message": "Kulang ang package details!"}), 400
    
    new_log = InventoryLog(package_id=pkg_id, package_name=pkg_name, status=action)
    db.session.add(new_log)
    db.session.commit()
    
    return jsonify({
        "status": "success",
        "message": f"Package {pkg_id} successfully recorded as {action}!"
    })

@app.route('/api/logs', methods=['GET'])
def get_logs():
    raw_logs = InventoryLog.query.order_by(InventoryLog.timestamp.desc()).limit(10).all()
    
    formatted_logs = []
    for log in raw_logs:
        formatted_logs.append({
            "id": log.id,
            "package_id": log.package_id,
            "package_name": log.package_name,
            "status": log.status,
            "timestamp": log.timestamp.strftime('%Y-%m-%d %I:%M:%S %p')
        })

    today = datetime.now().date()
    
    inbound_today_count = InventoryLog.query.filter(
        db.func.date(InventoryLog.timestamp) == today, 
        InventoryLog.status == 'INBOUND'
    ).count()
    
    outbound_today_count = InventoryLog.query.filter(
        db.func.date(InventoryLog.timestamp) == today, 
        InventoryLog.status == 'OUTBOUND'
    ).count()

    all_transactions = InventoryLog.query.all()
    sku_stocks = {}
    
    for trans in all_transactions:
        sku = trans.package_id
        if sku not in sku_stocks:
            sku_stocks[sku] = 0
            
        if trans.status == 'INBOUND':
            sku_stocks[sku] += 1
        elif trans.status == 'OUTBOUND':
            sku_stocks[sku] -= 1

    low_stock_threshold = 2
    low_stock_count = 0
    for sku, current_stock in sku_stocks.items():
        if current_stock <= low_stock_threshold:
            low_stock_count += 1

    raw_count = 0
    finished_count = 0
    packaging_count = 0
    
    for sku, current_stock in sku_stocks.items():
        if current_stock > 0: 
            actual_log = InventoryLog.query.filter_by(package_id=sku).order_by(InventoryLog.timestamp.desc()).first()
            
            if actual_log:
                pkg_name = actual_log.package_name.lower()
                
                if "raw" in pkg_name or "material" in pkg_name or "beans" in pkg_name or "bag" in pkg_name:
                    raw_count += current_stock
                elif "box" in pkg_name or "pack" in pkg_name or "tray" in pkg_name or "packaging" in pkg_name:
                    packaging_count += current_stock
                elif "bottle" in pkg_name or "brew" in pkg_name or "finished" in pkg_name or "product" in pkg_name:
                    finished_count += current_stock
                else:
                    finished_count += current_stock

    if raw_count == 0 and finished_count == 0 and packaging_count == 0:
        raw_count, finished_count, packaging_count = 30, 50, 20

    return jsonify({
        "logs": formatted_logs,
        "counters": {
            "total_inventory": len(sku_stocks), 
            "inbound_today": inbound_today_count,
            "outbound_today": outbound_today_count,
            "low_stock_alerts": low_stock_count
        },
        "distribution": [raw_count, finished_count, packaging_count]
    })

@app.route('/api/system-status', methods=['GET'])
def system_status():
    try:
        if os.name != 'nt':
            with open("/sys/class/thermal/thermal_zone0/temp", "r") as f:
                temp = float(f.read()) / 1000.0
                cpu_temp = f"{temp:.1f}°C"
        else:
            cpu_temp = f"{random.uniform(42.5, 48.2):.1f}°C"
    except Exception:
        cpu_temp = "45.0°C"

    return jsonify({
        "status": "Active",
        "cpu_temp": cpu_temp,
        "engine": "YOLOv8 Running"
    })


# --- 6. INTEGRATED CENTRALIZED LIVE CAMERA & YOLOv8 DETECTION ---

try:
    vision_model = YOLO('yolov8n.pt') 
except Exception as e:
    print(f"YOLO Model Load Error: {e}")
    vision_model = None

def gen_frames():
    camera = cv2.VideoCapture(0)
    last_detected_time = {}
    cooldown_seconds = 5

    while True:
        success, frame = camera.read()
        if not success:
            break
        else:
            if vision_model:
                results = vision_model(frame, stream=True, verbose=False)
                for r in results:
                    boxes = r.boxes
                    for box in boxes:
                        class_id = int(box.cls[0])
                        label = vision_model.names[class_id].lower()
                        confidence = float(box.conf[0])

                        if confidence > 0.60:
                            package_id = f"SKU-YOLO-{class_id:03d}"
                            status_action = "INBOUND"
                            
                            if label in ["cup", "bowl"]:
                                package_name = "Premium Brewed Coffee Bottle"
                            elif label in ["book", "box", "suitcase"]:
                                package_name = "Premium Coffee Beans Box"
                            elif label in ["bottle"]:
                                package_name = "Iced Coffee Brew Bottle"
                            else:
                                package_name = f"AI {label.capitalize()} Pack"

                            current_time = time.time()
                            if label not in last_detected_time or (current_time - last_detected_time[label] > cooldown_seconds):
                                last_detected_time[label] = current_time
                                
                                try:
                                    with app.app_context():
                                        new_log = InventoryLog(package_id=package_id, package_name=package_name, status=status_action)
                                        db.session.add(new_log)
                                        db.session.commit()
                                        print(f"[AI AUTO-LOG] Successfully recorded: {package_name}")
                                except Exception as db_err:
                                    print(f"Database Auto Log Error: {db_err}")

                            x1, y1, x2, y2 = map(int, box.xyxy[0])
                            cv2.rectangle(frame, (x1, y1), (x2, y2), (59, 130, 246), 2)
                            cv2.putText(frame, f"{label} {confidence:.2f}", (x1, y1 - 10), 
                                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (59, 130, 246), 2)

            cv2.putText(frame, "SmartWare AI - Vision Active", (15, 30), 
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (16, 185, 129), 2)
            
            ret, buffer = cv2.imencode('.jpg', frame)
            frame = buffer.tobytes()
            
            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + frame + b'\r\n')

@app.route('/api/video_feed')
def video_feed():
    return Response(gen_frames(), mimetype='multipart/x-mixed-replace; boundary=frame')


if __name__ == '__main__':
    app.run(host= '0.0.0.0', debug=True, port=5000)