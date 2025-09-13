# app.py
import os
import io
import csv
import psycopg2
from flask import Flask, render_template, Response, jsonify
from flask_socketio import SocketIO, emit
from dotenv import load_dotenv
import threading
import cv2
import time

load_dotenv()

from vision_system.inspection_loop import start_inspection_loop

app = Flask(__name__)
app.config['SECRET_KEY'] = os.urandom(24)
socketio = SocketIO(app)

camera_frame = None

def get_db_connection():
    """Establishes a connection to the PostgreSQL database."""
    try:
        conn = psycopg2.connect(
            dbname=os.environ.get("DB_NAME"), user=os.environ.get("DB_USER"),
            password=os.environ.get("DB_PASSWORD"), host=os.environ.get("DB_HOST"),
            port=os.environ.get("DB_PORT")
        )
        return conn
    except Exception as e:
        print(f"Database connection error: {e}")
        return None

@socketio.on('connect')
def handle_connect():
    """This function is called automatically when a browser connects."""
    print("Client connected successfully.")
    emit('update_instruction', {'instruction': 'Please show the QR Code'})

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/stats')
def get_stats():
    """Queries the database and returns inspection stats for today."""
    stats = {'total_inspected': 0, 'total_passed': 0, 'total_failed': 0}
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT 
                    COUNT(*), 
                    COUNT(*) FILTER (WHERE status = 'PASS'), 
                    COUNT(*) FILTER (WHERE status = 'FAIL') 
                FROM inspections 
                WHERE DATE(inspection_time) = CURRENT_DATE;
            """)
            result = cursor.fetchone()
            if result:
                stats['total_inspected'], stats['total_passed'], stats['total_failed'] = result
            conn.close()
        except Exception as e:
            print(f"Error querying stats: {e}")
            if conn: conn.close()
    return jsonify(stats)

def generate_frames():
    """Generator function for video streaming."""
    global camera_frame
    while True:
        if camera_frame is not None:
            ret, buffer = cv2.imencode('.jpg', camera_frame)
            if ret:
                frame_bytes = buffer.tobytes()
                yield (b'--frame\r\n'
                       b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')
        else:
            time.sleep(0.1)

@app.route('/video_feed')
def video_feed():
    return Response(generate_frames(), mimetype='multipart/x-mixed-replace; boundary=frame')

@app.route('/download_csv')
def download_csv():
    """Fetches all inspection data and returns it as a cleanly formatted CSV file."""
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT part_id, inspection_time, status, failure_reason FROM inspections ORDER BY inspection_time DESC")
        data = cursor.fetchall()
        
        output = io.StringIO()
        writer = csv.writer(output)

        writer.writerow(['Part ID', 'Inspection Time', 'Status', 'Failure Reason'])
        
        # --- CORRECTED: Format the timestamp for each row ---
        for row in data:
            # row[1] is the inspection_time datetime object
            # Format it to a clean string like "2025-09-12 10:30:55"
            formatted_time = row[1].strftime('%Y-%m-%d %H:%M:%S')
            writer.writerow([row[0], formatted_time, row[2], row[3]])
        
        output.seek(0)

        return Response(
            output,
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment;filename=inspection_report.csv"}
        )
    except Exception as e:
        print(f"Error during CSV export: {e}")
        return str(e)
    finally:
        if conn:
            conn.close()

def update_frame(frame):
    global camera_frame
    camera_frame = frame

if __name__ == '__main__':
    inspection_thread = threading.Thread(target=start_inspection_loop, args=(socketio, update_frame))
    inspection_thread.daemon = True
    inspection_thread.start()
    socketio.run(app, host='0.0.0.0', port=5000)