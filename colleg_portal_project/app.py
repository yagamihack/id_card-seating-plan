from flask import Flask, render_template, request, send_file, url_for
import pdfkit
import os
from werkzeug.utils import secure_filename 
import qrcode
from datetime import datetime
import mysql.connector as sql
import pandas as pd
from collections import deque
import random

app = Flask(__name__)

# WKHTMLTOPDF Configuration
config = pdfkit.configuration(wkhtmltopdf="/usr/local/bin/wkhtmltopdf")
# config = pdfkit.configuration(wkhtmltopdf=r"C:\Program Files\wkhtmltopdf\bin\wkhtmltopdf.exe") # Windows users ke liye

def get_db_connection():
    return sql.connect(host='localhost', user='root', password='0208', database='college')

@app.route("/")
def home():
    return render_template("index.html")

# ==========================================
# MODULE 1: ID CARD GENERATOR
# ==========================================
@app.route("/generate-id-card", methods=["POST"])
def generate_id_card():
    data = request.form.to_dict()
    
    # 1. Database Save
    try:
        con = get_db_connection()
        cur = con.cursor()
        cur.execute("""
            INSERT INTO student 
            (name, father_name, mother_name, enrollment_no, branch, 
             contact_no, email_id, aadhar_no, address)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (data.get("name"), data.get("father"), data.get("mother"), data.get("enrollment"),
              data.get("branch"), data.get("contact"), data.get("email"), data.get("adhar"), data.get("address")))
        con.commit()
    except Exception as e:
        print(f"Database Error: {e}")
    finally:
        if 'cur' in locals(): cur.close()
        if 'con' in locals(): con.close()

    # 2. Photo Upload
    photo = request.files.get("photo")
    if photo and photo.filename != "":
        photo_filename = secure_filename(photo.filename)
        photo_path = os.path.join("static/uploads", photo_filename)
        os.makedirs("static/uploads", exist_ok=True)
        photo.save(photo_path)
        data['photo'] = "file:///" + os.path.abspath(photo_path).replace("\\", "/")
    else:
        data['photo'] = "file:///" + os.path.abspath("static/placeholder.png").replace("\\", "/")
        
    # 3. QR Code Generation (FIXED: Added 'f' string and removed extra spaces)
    qr_text = f"""STUDENT DETAILS:
---------------------
Name: {data.get('name', 'N/A')}
Father's Name: {data.get('father', 'N/A')}
Mother's Name: {data.get('mother', 'N/A')}
Enrollment No: {data.get('enrollment', 'N/A')}
Branch: {data.get('branch', 'N/A')}
Contact No: {data.get('contact', 'N/A')}
Email ID: {data.get('email', 'N/A')}
Aadhar No: {data.get('adhar', 'N/A')}
Address: {data.get('address', 'N/A')}
"""

    qr = qrcode.make(qr_text.strip())       
    os.makedirs("static/qr_codes", exist_ok=True)
    qr_path = os.path.join("static/qr_codes", data.get("enrollment", "student") + ".png")
    qr.save(qr_path)
    data['qr_code'] = "file:///" + os.path.abspath(qr_path).replace("\\", "/")
 
    # 4. PDF Generation
    data['valid_upto'] = datetime.now().year + 3
    filename = f"{data.get('enrollment', 'student')}_ID_Card.pdf"
    os.makedirs("static/saved_pdfs", exist_ok=True)
    output_path = os.path.join("static/saved_pdfs", filename)

    rendered = render_template("idcard_pdf.html", data=data)
    options = {'enable-local-file-access': None, 'page-size': 'A4', 'margin-top': '0mm', 'margin-right': '0mm', 'margin-bottom': '0mm', 'margin-left': '0mm', 'encoding': "UTF-8"}
    pdfkit.from_string(rendered, output_path, configuration=config, options=options)
    
    return send_file(output_path, as_attachment=True, download_name=filename)

# ==========================================
# MODULE 2: SEATING ARRANGEMENT LOGIC
# ==========================================
def generate_mock_data():
    branches, sems, students = ['CS', 'ET', 'AID', 'MOM', 'FT'], [1, 2, 3, 4, 5, 6], []
    for b in branches:
        for s in sems:
            for roll in range(1, 16):
                students.append({"Roll_Number": f"{b}-{s}-{roll:03d}", "Branch": b, "Semester": s})
    return pd.DataFrame(students)

@app.route("/generate-seating", methods=["POST"])
def generate_seating():
    # Get form data
    rooms = int(request.form.get("rooms", 5))
    benches = int(request.form.get("benches", 10))
    seats = int(request.form.get("seats", 5))
    
    # Handle CSV file
    csv_file = request.files.get("csvFile")
    if csv_file and csv_file.filename != "":
        csv_path = os.path.join("static/uploads", secure_filename(csv_file.filename))
        csv_file.save(csv_path)
        df = pd.read_csv(csv_path)
    else:
        df = generate_mock_data() # Mock data agar file nahi di

    # Algorithm setup
    branches = df['Branch'].unique().tolist()
    branch_queues = {}
    for b in branches:
        b_students = df[df['Branch'] == b].to_dict('records')
        random.shuffle(b_students) 
        branch_queues[b] = deque(b_students)
        
    base_pattern = [p for p in ['MOM', 'FT', 'CS', 'ET', 'AID'] if p in branches]
    final_allocation = []
    
    # Round Robin Allocation
    for room in range(1, rooms + 1):
        for bench in range(1, benches + 1):
            shift_index = (bench - 1) % len(base_pattern)
            current_pattern = base_pattern[shift_index:] + base_pattern[:shift_index]
            
            for seat in range(1, seats + 1):
                target_branch = current_pattern[(seat - 1) % len(current_pattern)]
                allocated_student = None
                
                if branch_queues[target_branch]:
                    allocated_student = branch_queues[target_branch].popleft()
                else:
                    for b in current_pattern:
                        if branch_queues[b]:
                            allocated_student = branch_queues[b].popleft()
                            break
                            
                if allocated_student:
                    allocated_student['Room'] = f"Room {room}"
                    allocated_student['Bench'] = f"Bench {bench}"
                    allocated_student['Seat'] = f"Seat {seat}"
                    final_allocation.append(allocated_student)

    # Convert Result to HTML Table
    result_df = pd.DataFrame(final_allocation)
    
    # Save CSV for download
    os.makedirs("static/uploads", exist_ok=True)
    result_csv_path = "static/uploads/Final_Seating_Arrangement.csv"
    result_df.to_csv(result_csv_path, index=False)
    
    # Generate HTML Table string from Pandas
    html_table = result_df.to_html(classes='data-table', index=False)

    return render_template("seating_result.html", table=html_table)

@app.route("/download-seating")
def download_seating():
    return send_file("static/uploads/Final_Seating_Arrangement.csv", as_attachment=True)

if __name__ == "__main__":
    app.run(debug=True)
