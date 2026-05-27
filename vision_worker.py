import cv2
import time
import requests
from ultralytics import YOLO

# 1. INITIALIZE YOLOv8 MODEL

model = YOLO('yolov8n.pt') 

# 2. CONFIGURATION FOR BACKEND API
API_URL = "http://127.0.0.1:5000/api/inbound"


cap = cv2.VideoCapture(0)

print("=== YOLOv8 Live Detection Worker Started ===")
print("Manatili sa tapat ng camera para mag-detect ng mga bagay...")


last_detected_time = {}
cooldown_seconds = 5  

while cap.isOpened():
    ret, frame = cap.read()
    if not ret:
        print("Hindi mabuksan ang camera feed.")
        break

   
    results = model(frame, stream=True)

    for r in results:
        boxes = r.boxes
        for box in boxes:
           
            class_id = int(box.cls[0])
            label = model.names[class_id].lower()
            confidence = float(box.conf[0])

            
            if confidence > 0.60:
                # --- MOCK CLASSIFICATION BASE SA COCO DATASET KEYWORDS ---
                
                package_id = f"SKU-YOLO-{class_id:03d}"
                package_name = ""
                status_action = "INBOUND"

                
                if label in ["cup", "bowl"]:
                    package_name = "Premium Brewed Coffee Bottle" 
                elif label in ["book", "box", "suitcase"]:
                    package_name = "Premium Coffee Beans Box"      
                elif label in ["bottle"]:
                    package_name = "Iced Coffee Brew Bottle"       
                else:
                    package_name = f"AI {label.capitalize()} Pack" # Default fallback
                
                current_time = time.time()
                
                if label not in last_detected_time or (current_time - last_detected_time[label] > cooldown_seconds):
                    last_detected_time[label] = current_time
                    
                    
                    payload = {
                        "package_id": package_id,
                        "package_name": package_name,
                        "status": status_action
                    }
                    
                    
                    try:
                        response = requests.post(API_URL, json=payload)
                        if response.status_code == 200:
                            print(f"[AI SUCCESS] Detected: {label} ({confidence:.2f}) -> Recorded as {package_name}")
                        else:
                            print(f"[API ERROR] {response.json().get('message')}")
                    except Exception as e:
                        print(f"[CONNECTION ERROR] Hindi makakonekta sa Flask: {e}")

           
            x1, y1, x2, y2 = map(int, box.xyxy[0])
            cv2.rectangle(frame, (x1, y1), (x2, y2), (59, 130, 246), 2)
            cv2.putText(frame, f"{label} {confidence:.2f}", (x1, y1 - 10), 
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (59, 130, 246), 2)

    
    cv2.imshow("SmartWare AI Vision Engine - Live Tracking", frame)

    
    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()
print("=== YOLOv8 Live Detection Worker Stopped ===")