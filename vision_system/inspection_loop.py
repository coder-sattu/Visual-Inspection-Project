# vision_system/inspection_loop.py
import cv2
import time
import datetime
import os
import psycopg2
import threading 
from .gemini_client import analyze_image_with_prompt

def setup_database():
    """Sets up the PostgreSQL connection and creates the table if it doesn't exist."""
    try:
        conn = psycopg2.connect(
            dbname=os.environ.get("DB_NAME"), user=os.environ.get("DB_USER"),
            password=os.environ.get("DB_PASSWORD"), host=os.environ.get("DB_HOST"),
            port=os.environ.get("DB_PORT")
        )
        print("Successfully connected to PostgreSQL database.")
    except Exception as e:
        print(f"Error: Could not connect to PostgreSQL database. Check .env settings.")
        print(f"Details: {e}")
        return None, None
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS inspections (
            id SERIAL PRIMARY KEY, 
            part_id TEXT NOT NULL, 
            inspection_time TIMESTAMPTZ NOT NULL,
            status TEXT NOT NULL, 
            failure_reason TEXT
        )
    ''')
    conn.commit()
    return conn, cursor

def log_to_database(cursor, conn, part_id, status, reason=""):
    """Logs an inspection result to the PostgreSQL database."""
    timestamp = datetime.datetime.now()
    sql = "INSERT INTO inspections (part_id, inspection_time, status, failure_reason) VALUES (%s, %s, %s, %s)"
    cursor.execute(sql, (part_id, timestamp, status, reason))
    conn.commit()
    print(f"Logged to DB: {part_id}, {status}")

def scan_qr_code(frame):
    """Scans for a QR code using OpenCV's built-in detector."""
    try:
        detector = cv2.QRCodeDetector()
        data, _, _ = detector.detectAndDecode(frame)
        if data:
            return data
    except Exception as e:
        print(f"QR Code detection error: {e}")
    return None

def call_gemini_in_background(app_state, inspection_data, frame, prompt, result_key, next_state, next_instruction):
    """
    Worker function to handle a single, blocking Gemini API call without freezing the main loop.
    """
    print(f"Starting Gemini analysis for: {result_key}")
    response = analyze_image_with_prompt(frame, prompt)
    print(f"Gemini response for {result_key}: {response}")
    
    inspection_data[result_key] = response
    app_state['current'] = next_state
    
    if next_instruction:
        app_state['socketio'].emit('update_instruction', {'instruction': next_instruction})

def start_inspection_loop(socketio, frame_callback):
    """The main continuous loop, optimized for fast camera startup."""
    cap = cv2.VideoCapture(1) # Make sure this is your correct camera index (e.g., 0, 1)
    if not cap.isOpened():
        print("Error: Cannot open camera.")
        return

    app_state = {
        'current': 'AWAITING_QR',
        'socketio': socketio
    }
    inspection_data = {}
    last_processed_part_id = None
    db_conn, db_cursor = None, None # Start with no DB connection

    print("Inspection loop started. Video feed is active.")
    
    while True:
        ret, frame = cap.read()
        if not ret:
            time.sleep(0.1)
            continue
        
        # Send the frame to the dashboard IMMEDIATELY
        frame_for_display = frame.copy()
        frame_callback(frame_for_display)

        # Connect to the DB only after the camera is running
        if db_conn is None:
            db_conn, db_cursor = setup_database()
            if db_conn is None:
                print("Database setup failed. Inspection logic will not run.")
                time.sleep(2)
                continue
            else:
                print("System is fully operational.")

        # The inspection logic now only runs if the database is connected
        if db_conn:
            if app_state['current'] == "AWAITING_QR":
                part_id = scan_qr_code(frame)
                if part_id and part_id != last_processed_part_id:
                    print(f"QR Code Scanned: {part_id}")
                    inspection_data = {'part_id': part_id}
                    socketio.emit('qr_scanned', {'part_id': part_id})
                    app_state['current'] = "AWAITING_HOLES"
                    socketio.emit('update_instruction', {'instruction': 'Show Top View for Hole Count'})
                    time.sleep(1)

            elif app_state['current'] == "AWAITING_HOLES":
                socketio.emit('update_instruction', {'instruction': 'Analyzing Holes...'})
                
                # --- FULL, ENHANCED PROMPT FOR HOLE COUNT ---
                hole_prompt = """
                You are a quality control inspector.
                Analyze the provided image of a circular metal flange.
                Your task is to count the number of large, drilled bolt holes on the flat, outer ring of the flange.
                Ignore any small markings or the central bore.
                The correct number of holes is 6.
                Respond with only a single integer number and nothing else.
                """
                
                thread = threading.Thread(
                    target=call_gemini_in_background,
                    args=(app_state, inspection_data, frame.copy(), hole_prompt, 'hole_response', 'AWAITING_SURFACE', 'Show Back Side for Surface Check')
                )
                thread.start()
                app_state['current'] = "WAITING_FOR_HOLE_RESULT"

            elif app_state['current'] == "AWAITING_SURFACE":
                socketio.emit('update_instruction', {'instruction': 'Analyzing Surface...'})

                # --- FULL, ENHANCED PROMPT FOR SURFACE ANALYSIS ---
                surface_prompt = """
                You are a quality control inspector for machined metal parts.
                Analyze the provided image of a metal surface.
                Your task is to determine if the surface is clean and free of significant manufacturing defects.
                Look for anomalies like deep scratches, dark stains, corrosion, or porosity (small pits).
                Minor, uniform machine lines are acceptable.
                If the surface is clean and free of significant defects, respond with only the word 'PASS'.
                If you find any significant defects, respond with only the word 'FAIL'.
                Do not provide any explanation.
                """
                
                thread = threading.Thread(
                    target=call_gemini_in_background,
                    args=(app_state, inspection_data, frame.copy(), surface_prompt, 'surface_response', 'PROCESSING', 'Processing... Please wait.')
                )
                thread.start()
                app_state['current'] = "WAITING_FOR_SURFACE_RESULT"
            
            elif app_state['current'] == "PROCESSING":
                final_verdict = "PASS"
                failure_reason = ""
                try:
                    hole_response_text = inspection_data.get('hole_response', '0')
                    numbers_in_response = [s for s in hole_response_text.split() if s.isdigit()]
                    hole_count = int(numbers_in_response[0]) if numbers_in_response else 0
                    if hole_count != 6:
                        final_verdict = "FAIL"
                        failure_reason = f"Incorrect hole count ({hole_count})"
                except (ValueError, TypeError, IndexError):
                    final_verdict = "FAIL"
                    failure_reason = "Invalid API response for hole count"
                
                if "FAIL" in inspection_data.get('surface_response', 'PASS').upper():
                    final_verdict = "FAIL"
                    failure_reason = (failure_reason + " & Surface Anomaly").strip(" &")

                log_to_database(db_cursor, db_conn, inspection_data['part_id'], final_verdict, failure_reason)
                socketio.emit('verdict', {'part_id': inspection_data['part_id'], 'verdict': final_verdict})
                print(f"Verdict for {inspection_data['part_id']}: {final_verdict}")

                last_processed_part_id = inspection_data['part_id']
                time.sleep(5)
                app_state['current'] = "AWAITING_QR"
                socketio.emit('update_instruction', {'instruction': 'Please show the QR Code'})
                socketio.emit('reset_part')
        
        time.sleep(0.05)

    cap.release()
    if db_conn:
        db_conn.close()