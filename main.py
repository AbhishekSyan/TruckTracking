import os
import json
import time
import random
import smtplib
import threading
import datetime
from zoneinfo import ZoneInfo
from datetime import datetime, timedelta
from datetime import datetime, timedelta, date
from contextlib import contextmanager
from email.message import EmailMessage
from typing import List, Optional
import pyodbc
import httpx
import aiofiles
from dotenv import load_dotenv
from itsdangerous import URLSafeTimedSerializer
from openai import OpenAI
from pydantic import BaseModel
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from fastapi import (
    FastAPI,
    Request,
    Response,
    Depends,
    Form,
    Query,
    UploadFile,
    File
)
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

app = FastAPI()


TESSERACT_PATH = r"C:\Users\PG212WN\AppData\Local\Programs\Tesseract-OCR\tesseract.exe"
POPPLER_PATH = r"C:\Users\PG212WN\Downloads\Release-25.12.0-0\poppler-25.12.0\Library\bin"

secret_key_app = os.getenv("SECRET_KEY")
# app.add_middleware(
#     SessionMiddleware,
#     secret_key=secret_key_app,
#     session_cookie="session_token",
#     max_age=60*60*2,
#     same_site="lax",
#     https_only=False
# )

app.mount("/static", StaticFiles(directory="templates/ai-template"), name="static")

templates = Jinja2Templates(directory="templates/ai-template")
def permission_checker(request: Request, perm: str):
    return perm in getattr(request.state, "permissions", [])
templates.env.globals["has_perm"] = permission_checker

serializer = URLSafeTimedSerializer(os.getenv("SECRET_KEY"))

server = os.getenv("SERVER")
database = os.getenv("DATABASE")
trusted_connection = os.getenv("Trusted_Connection", "yes")

database_url = (
f"DRIVER={{ODBC Driver 17 for SQL Server}};"
f"SERVER={server};"
f"DATABASE={database};"
f"Trusted_Connection={trusted_connection};"
)

def get_db():
    return pyodbc.connect(
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={os.getenv('SERVER')};"
        f"DATABASE={os.getenv('DATABASE')};"
        "Trusted_Connection=yes;"
    )

from fastapi import Request, HTTPException

@app.get("/403", response_class=HTMLResponse)
def forbidden_page(request: Request):
    return templates.TemplateResponse("403.html", {"request": request})

def require_module_access(module_name: str):
    """
    FastAPI dependency to protect an endpoint based on module access.
    Only raises 403 if the user does not have access.
    """
    async def checker(request: Request):
        token = request.cookies.get("session_token")
        if not token:
            raise HTTPException(status_code=401, detail="User not authenticated")

        conn = get_db()
        cursor = conn.cursor()

        # Get user_id from session
        cursor.execute("""
            SELECT user_id
            FROM dbo.user_sessions
            WHERE session_token = ?
              AND expires_at > GETDATE()
        """, token)
        row = cursor.fetchone()
        if not row:
            conn.close()
            raise HTTPException(status_code=401, detail="Session expired")
        user_id = row[0]

        # Check module access for THIS module only
        cursor.execute("""
            SELECT 1
            FROM dbo.user_roles ur
            JOIN dbo.module_access ma ON ma.role_id = ur.role_id
            WHERE ur.user_id = ?
              AND ma.module_name = ?
              AND ma.is_active = 1
        """, user_id, module_name)

        has_access = cursor.fetchone()
        conn.close()

        if not has_access:
            return RedirectResponse(url="/403")

    return checker




def get_user_modules(request: Request):
    """
    Returns all modules and their URLs accessible by the user for sidebar rendering.
    """
    token = request.cookies.get("session_token")
    if not token:
        return []

    MODULE_DEFAULT_URLS = {
        "ExitOffModule": "/exit-officer",
        "WeighBridge": "/weighing-bay",
        "User": "/user",
        "Role": "/role",
        "EntryGate": "/entry-gate",
        "Dashboard": "/dashboard",
        "EntryOfficer": "/entry-officer"
    }

    conn = get_db()
    cursor = conn.cursor()

    # Get user_id from session
    cursor.execute("""
        SELECT user_id
        FROM dbo.user_sessions
        WHERE session_token = ?
          AND expires_at > GETDATE()
    """, token)
    row = cursor.fetchone()
    if not row:
        conn.close()
        return []

    user_id = row[0]

    # Get all modules accessible by this user via roles
    cursor.execute("""
        SELECT DISTINCT ma.module_name, ap.url_pattern
        FROM dbo.user_roles ur
        JOIN dbo.module_access ma ON ma.role_id = ur.role_id
        LEFT JOIN dbo.api_permissions ap 
               ON ap.role_id = ur.role_id 
              AND ap.module_name = ma.module_name
              AND ap.is_active = 1
        WHERE ur.user_id = ?
          AND ma.is_active = 1
    """, user_id)

    modules = [
        {"module_name": r[0], "url": r[1] or MODULE_DEFAULT_URLS.get(r[0], f"/{r[0].lower()}")}
        for r in cursor.fetchall()
    ]

    conn.close()
    return modules

def send_otp_email(email, otp):
    from datetime import datetime
    system_name = os.getenv("SYSTEM_NAME", "Truck Tracking & Weighbridge Portal")
    support_email = os.getenv("SUPPORT_EMAIL", "support@company.com")

    msg = EmailMessage()
    msg["Subject"] = f"{system_name} - Login Verification OTP"
    msg["From"] = os.getenv("FROM_EMAIL")
    msg["To"] = email

    html_body = f"""
    <html>
    <body style="margin:0; padding:0; font-family:Arial, Helvetica, sans-serif; background-color:#f4f6f8;">
        <table width="100%" cellpadding="0" cellspacing="0" style="background-color:#f4f6f8; padding:20px;">
            <tr>
                <td align="center">

                    <table width="520" cellpadding="0" cellspacing="0" 
                        style="background:#ffffff; border-radius:8px; padding:25px; box-shadow:0 2px 8px rgba(0,0,0,0.08);">

                        <tr>
                            <td align="center" style="padding-bottom:15px;">
                                <h2 style="color:#1f4e79; margin:0;">🚚 {system_name}</h2>
                                <p style="color:#555; font-size:14px; margin-top:5px;">
                                    Secure Login Verification
                                </p>
                            </td>
                        </tr>

                        <tr>
                            <td style="color:#333; font-size:14px; line-height:1.6;">
                                Dear User,<br><br>
                                A login attempt was made to access the <b>Truck Tracking System</b>.
                                Please use the OTP below to continue:
                            </td>
                        </tr>

                        <tr>
                            <td align="center" style="padding:25px 0;">
                                <div style="
                                    font-size:34px;
                                    letter-spacing:6px;
                                    font-weight:bold;
                                    color:#ffffff;
                                    background:#28a745;
                                    padding:14px 24px;
                                    display:inline-block;
                                    border-radius:6px;">
                                    {otp}
                                </div>
                                <p style="margin-top:10px; color:#888; font-size:13px;">
                                    Valid for 5 minutes • One-time use only
                                </p>
                            </td>
                        </tr>

                        <tr>
                            <td style="color:#444; font-size:13px; line-height:1.7;">
                                <b>Security Notice:</b>
                                <ul style="padding-left:18px;">
                                    <li>Never share this OTP with anyone.</li>
                                    <li>System administrators will never ask for your OTP.</li>
                                    <li>If you did not request this login, simply ignore this email.</li>
                                </ul>
                            </td>
                        </tr>

                        <tr>
                            <td style="border-top:1px solid #e6e6e6; padding-top:15px; color:#666; font-size:12px;">
                                Access is restricted to authorized onboarded users based on assigned system roles
                                (Gate Entry, Weighbridge Operator, Exit Officer, Admin).
                                <br><br>
                                Need help? Contact:
                                <a href="mailto:{support_email}" style="color:#1f4e79;">{support_email}</a>
                            </td>
                        </tr>

                        <tr>
                            <td align="center" style="padding-top:20px; color:#999; font-size:11px;">
                                © {datetime.now().year} Truck Tracking System • Operations & Gate Control
                            </td>
                        </tr>

                    </table>
                </td>
            </tr>
        </table>
    </body>
    </html>
    """
    text_body = f"""
Truck Tracking & Weighbridge Portal Login

Your OTP is: {otp}
Valid for 5 minutes.

Do not share this OTP with anyone.
If you did not request this login, ignore this email.

Support: {support_email}
"""

    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")
    with smtplib.SMTP(os.getenv("SMTP_SERVER"), int(os.getenv("SMTP_PORT"))) as server:
        server.starttls()
        server.login(os.getenv("FROM_EMAIL"), os.getenv("EMAIL_CRED"))
        server.send_message(msg)

import secrets

def create_session(user_id: int, request: Request):
    token = secrets.token_urlsafe(48)
    from datetime import datetime
    expiry = datetime.now() + timedelta(hours=2)

    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("""
        INSERT INTO dbo.user_sessions
        (user_id, session_token, expires_at, ip_address, user_agent)
        VALUES (?, ?, ?, ?, ?)
    """,
        user_id,
        token,
        expiry,
        request.client.host,
        request.headers.get("user-agent")
    )

    conn.commit()
    conn.close()

    return token


def verify_session(token):
    user_id = serializer.loads(token, max_age=7200)
    return user_id

from fastapi import Request, HTTPException
from fastapi.responses import RedirectResponse

def require_permission(permission_key: str):
    """
    FastAPI dependency to check if current user has the given permission_key.
    Raises HTTP 403 if permission not granted, 401 if not logged in.
    """

    async def checker(request: Request):
        token = request.cookies.get("session_token")

        # 1️⃣ Not logged in
        if not token:
            raise HTTPException(status_code=401, detail="User not authenticated")

        conn = get_db()
        cursor = conn.cursor()

        # 2️⃣ Check session validity
        cursor.execute("""
            SELECT s.user_id
            FROM dbo.user_sessions s
            WHERE s.session_token = ?
              AND s.expires_at > GETDATE()
        """, token)
        row = cursor.fetchone()
        if not row:
            conn.close()
            raise HTTPException(status_code=401, detail="Session expired or invalid")

        user_id = row[0]

        # 3️⃣ Check permission based on roles
        cursor.execute("""
            SELECT 1
            FROM dbo.user_roles ur
            JOIN dbo.role_permissions rp ON rp.role_id = ur.role_id
            JOIN dbo.permissions p ON p.id = rp.permission_id
            WHERE ur.user_id = ?
              AND p.permission_key = ?
        """, user_id, permission_key)

        has_permission = cursor.fetchone()
        conn.close()

        if not has_permission:
            raise HTTPException(status_code=403, detail="Permission denied")

    return checker

@app.get("/users")
def users_page(request: Request):

    allowed = require_permission(request, "USER_MANAGEMENT")

    if allowed is None:
        return RedirectResponse("/login", status_code=302)

    if not allowed:
        return templates.TemplateResponse("403.html", {"request": request})

    return templates.TemplateResponse("users.html", {"request": request})

@app.get("/roles")
def roles_page(request: Request):

    allowed = require_permission(request, "ROLE_MANAGEMENT")

    if allowed is None:
        return RedirectResponse("/login", status_code=302)

    if not allowed:
        return templates.TemplateResponse("403.html", {"request": request})

    return templates.TemplateResponse("roles.html", {"request": request})

# --------------------------------------------------
# ROUTES
# --------------------------------------------------
from fastapi import Depends

from fastapi import Request, HTTPException, Depends
import datetime
def get_current_user(request: Request):
    token = request.cookies.get("session_token")
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")

    conn = get_db()
    cursor = conn.cursor()

    # Get user info AND role
    cursor.execute("""
        SELECT 
            s.user_id, 
            u.username, 
            u.email,
            r.role_name
        FROM dbo.user_sessions s
        JOIN dbo.users u ON u.id = s.user_id
        LEFT JOIN dbo.user_roles ur ON ur.user_id = u.id
        LEFT JOIN dbo.roles r ON r.id = ur.role_id
        WHERE s.session_token = ?
          AND s.expires_at > GETDATE()
    """, token)

    row = cursor.fetchone()
    conn.close()

    if not row:
        raise HTTPException(status_code=401, detail="Session expired")

    user_id, username, email, role_name = row
    return {
        "user_id": user_id,
        "username": username,
        "email": email,
        "role_name": role_name,
        "roles":role_name
    }



# @app.get("/dashboard")
# @app.get("/dashboard/")
# async def dashboard(
#     request: Request, 
#     current_user: dict = Depends(get_current_user)
# ):
#     user_modules = []

#     conn = get_db()
#     cursor = conn.cursor()

#     # Get all modules this user has access to
#     cursor.execute("""
#         SELECT DISTINCT ma.module_name, ap.url_pattern
#         FROM dbo.user_roles ur
#         JOIN dbo.module_access ma ON ma.role_id = ur.role_id
#         LEFT JOIN dbo.api_permissions ap 
#                ON ap.role_id = ur.role_id 
#               AND ap.module_name = ma.module_name
#               AND ap.is_active = 1
#         WHERE ur.user_id = ?
#           AND ma.is_active = 1
#     """, current_user["user_id"])

#     modules = cursor.fetchall()
#     MODULE_DEFAULT_URLS = {
#         "ExitOffModule": "/exit-officer",
#         "WeighBridge": "/weighing-bay",
#         "User": "/user",
#         "Role": "/role",
#         "EntryGate": "/entry-gate",
#         "Dashboard": "/dashboard",
#         "EntryOfficer": "/entry-officer"
#     }

#     for module_name, url_pattern in modules:
#         url = url_pattern or MODULE_DEFAULT_URLS.get(module_name, f"/{module_name.lower()}")
#         user_modules.append({"module_name": module_name, "url": url})

#     # Ensure Dashboard is always present
#     if not any(m['module_name'] == 'Dashboard' for m in user_modules):
#         user_modules.append({"module_name": "Dashboard", "url": "/dashboard"})

#     conn.close()

#     # Pass current_user to template
#     return templates.TemplateResponse(
#         "index.html",
#         {
#             "request": request,
#             "modules": user_modules,
#             "current_user": current_user
#         }
#     )

@app.get("/dashboard")
@app.get("/dashboard/")
async def dashboard(
    request: Request, 
    current_user: dict = Depends(get_current_user)
):
    user_modules = []

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT DISTINCT ma.module_name, ap.url_pattern
        FROM dbo.user_roles ur
        JOIN dbo.module_access ma ON ma.role_id = ur.role_id
        LEFT JOIN dbo.api_permissions ap 
               ON ap.role_id = ur.role_id 
              AND ap.module_name = ma.module_name 
              AND ap.is_active = 1
        WHERE ur.user_id = ?
          AND ma.is_active = 1
    """, current_user["user_id"])

    modules = cursor.fetchall()
    MODULE_DEFAULT_URLS = {
        "ExitOffModule": "/exit-officer",
        "WeighBridge": "/weighing-bay",
        "User": "/user",
        "Role": "/role",
        "EntryGate": "/entry-gate",
        "Dashboard": "/dashboard",
        "EntryOfficer": "/entry-officer"
    }

    for module_name, url_pattern in modules:
        url = url_pattern or MODULE_DEFAULT_URLS.get(module_name, f"/{module_name.lower()}")
        user_modules.append({"module_name": module_name, "url": url})

    user_modules1 = get_user_modules(request)

    # Ensure Dashboard is always present
    if not any(m['module_name'] == 'Dashboard' for m in user_modules):
        user_modules.append({"module_name": "Dashboard", "url": "/dashboard"})

    # ----------------------------
    # Role-based dashboard data
    # ----------------------------
    role = current_user.get("role_name", "Guest")
    dashboard_data = {"kpis": [], "charts": [], "map_center": [40.7128, -74.0060], "routes": []}

    # Plant filter for non-admin
    plant_filter = ""
    if role != "SuperAdmin":
        plant_id = current_user.get("plant_id", 0)
        plant_filter = f"AND v.plant_id = {plant_id}"

    # ----------------------------
    # ExitOfficer KPIs
    # ----------------------------
    if role == "ExitOfficer":
        # Vehicles info
        cursor.execute(f"""
            SELECT 
                COUNT(*) AS total_vehicles,
                AVG(DATEDIFF(MINUTE, entry_time, exit_time)) AS avg_exit_time,
                SUM(CASE WHEN exit_time IS NULL THEN 1 ELSE 0 END) AS pending_vehicles
            FROM vehicles AS v
            WHERE 1=1 {plant_filter}
        """)
        vehicles = cursor.fetchone() or [0, 0, 0]
        total_vehicles = vehicles[0] or 0
        avg_exit_time = vehicles[1] or 0
        pending_vehicles = vehicles[2] or 0

        # Payments
        cursor.execute(f"""
            SELECT SUM(actual_price) 
            FROM weighbridge_actual_prices wap
            JOIN vehicles v ON wap.vehicle_id = v.vehicle_id
            WHERE 1=1 {plant_filter}
        """)
        total_payments = cursor.fetchone()[0] or 0

        # KPIs
        dashboard_data["kpis"] = [
            {"title":"Total Payments","value":f"₹{total_payments}","icon":"💰","badge":"Paid","badge_class":"bg-success"},
            {"title":"Vehicles Exited","value":total_vehicles,"icon":"🚛"},
            {"title":"Avg Exit Time","value":f"{int(avg_exit_time)} min","icon":"🕒","progress":min(int(avg_exit_time*5),100)},
            {"title":"Pending Vehicles","value":pending_vehicles,"icon":"⚠","badge":"Alert","badge_class":"bg-danger"}
        ]

        # Charts
        dashboard_data["charts"] = [
            {
                "id":"vehiclesChart",
                "title":"Vehicles Exited Over Days",
                "type":"line",
                "labels":["Mon","Tue","Wed","Thu","Fri","Sat","Sun"],
                "data":[5,8,6,7,4,3,5],
                "label":"Vehicles Exited",
                "borderColor":"rgba(13,110,253,0.8)",
                "backgroundColor":"rgba(13,110,253,0.2)",
                "fill": True,
                "tension": 0.3,
                "showLegend": True
            },
            {
                "id":"paymentsChart",
                "title":"Payments Summary",
                "type":"doughnut",
                "labels":["Paid","Pending"],
                "data":[total_payments, 0],
                "backgroundColor":["#198754","#dc3545"],
                "showLegend": True
            }
        ]

    # ----------------------------
    # Accounts KPIs
    # ----------------------------
    elif role == "Accounts":
        cursor.execute(f"""
            SELECT 
                SUM(actual_price) AS total_collections,
                SUM(CASE WHEN customer_type='New' THEN 1 ELSE 0 END) AS new_customers,
                SUM(CASE WHEN customer_type='Regular' AND amount>0 THEN 1 ELSE 0 END) AS credit_customers
            FROM weighbridge_actual_prices wap
            JOIN vehicles v ON wap.vehicle_id = v.vehicle_id
            WHERE 1=1 {plant_filter}
        """)
        payments = cursor.fetchone() or [0, 0, 0]
        total_collections, new_customers, credit_customers = [p or 0 for p in payments]

        dashboard_data["kpis"] = [
            {"title":"Total Collections","value":f"₹{total_collections}","icon":"💵"},
            {"title":"New Customers","value":new_customers,"icon":"🆕"},
            {"title":"Credit Customers","value":credit_customers,"icon":"💳"}
        ]

        dashboard_data["charts"] = [
            {
                "id":"paymentsChart",
                "title":"Payments Collected",
                "type":"doughnut",
                "labels":["Cash","Cheque","Credit"],
                "data":[50000,30000,40000],
                "backgroundColor":["#198754","#0dcaf0","#ffc107"],
                "showLegend": True
            }
        ]

    # ----------------------------
    # SuperAdmin KPIs
    # ----------------------------
    elif role == "SuperAdmin":
        cursor.execute("SELECT COUNT(*) FROM plants")
        total_plants = cursor.fetchone()[0] or 0

        cursor.execute("SELECT SUM(actual_price) FROM weighbridge_actual_prices")
        total_payments = cursor.fetchone()[0] or 0

        cursor.execute("""
            SELECT CAST(SUM(CASE WHEN status='Present' THEN 1 ELSE 0 END) * 100.0 / COUNT(*) AS DECIMAL(5,2)) 
            FROM attendance
        """)
        attendance_percent = cursor.fetchone()[0] or 0

        dashboard_data["kpis"] = [
            {"title":"Total Payments","value":f"₹{total_payments}","icon":"💰"},
            {"title":"Active Plants","value":total_plants,"icon":"🏭"},
            {"title":"Attendance %","value":f"{attendance_percent}","icon":"📊","progress":attendance_percent}
        ]

        # Map for all plants
        cursor.execute("SELECT latitude, longitude FROM plants")
        plants = cursor.fetchall()
        if plants:
            dashboard_data["map_center"] = [plants[0][0], plants[0][1]]
            dashboard_data["routes"] = [[ [lat, lng] for lat, lng in plants ]]
        else:
            dashboard_data["routes"] = [ [[0,0],[1,1]] ]  # Default route

    conn.close()

    # ----------------------------
    # Return Template
    # ----------------------------
    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "modules": user_modules1,
            "current_user": current_user,
            "data": dashboard_data
        }
    )

@app.get("/api/weighbridge/trip")
def get_trip(vehicle_number: Optional[str] = None, trip_id: Optional[str] = None):
    conn = None
    cursor = None
    try:
        if not vehicle_number and not trip_id:
            return JSONResponse({"status":"error","message":"Provide vehicle_number or trip_id"}, status_code=400)

        conn = get_db()
        cursor = conn.cursor()

        query = """
            SELECT TOP 1 trip_id, vehicle_number, entry_type, tare_weight, gross_weight, net_weight, 
            operational_amount, accounting_amount, captured_at 
            FROM dbo.weighbridge_trip WHERE 1=1
        """
        params = []

        if vehicle_number:
            query += " AND vehicle_number=?"
            params.append(vehicle_number)
        if trip_id:
            query += " AND trip_id=?"
            params.append(trip_id)

        query += " ORDER BY captured_at DESC"

        cursor.execute(query, params)
        row = cursor.fetchone()

        if not row:
            return {"status":"error","message":"Trip not found"}

        data = {
            "trip_id": str(row.trip_id),
            "vehicle_number": row.vehicle_number,
            "entry_type": row.entry_type,
            "tare_weight": row.tare_weight,
            "gross_weight": row.gross_weight,
            "net_weight": row.net_weight,
            "operational_amount": row.operational_amount,
            "accounting_amount": row.accounting_amount,
            "captured_at": row.captured_at.isoformat()
        }

        return {"status":"success","data":data}

    except Exception as e:
        return JSONResponse({"status":"error","message":str(e)}, status_code=500)

    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


class PaymentDetail(BaseModel):
    account_id: int
    trip_ref: str
    vehicle_number: str
    vehicle_type: str
    vehicle_mode: str
    driver_name: str
    customer_id: Optional[str]
    payment_type: str
    entry_type: str
    is_erawanna: bool
    operational_amount: float
    accounting_amount: float
    created_at: str


class TripPayment(BaseModel):
    trip_ref: str
    vehicle_number: str
    customer_type: str
    payment_type: str
    is_erawanna: bool
    operational_amount: float
    accounting_amount: float
    captured_at: str
    entry_type: str
    payment_status: Optional[str] = None
    collected_by: Optional[str] = None
    collected_at: Optional[str] = None
    payment_received: Optional[float] = None
    payment_due: Optional[float] = None

@app.get("/api/payments", response_model=List[TripPayment])
def fetch_trips(
    customer_type: Optional[str] = Query(None, description="Filter by customer type"),
    payment_type: Optional[str] = Query(None, description="Filter by payment type"),
    is_erawanna: Optional[bool] = Query(None, description="Filter by E-Rawanna"),
):
    conn = get_db()
    cursor = conn.cursor()
    
    query = """
        SELECT t.trip_ref, t.vehicle_number, t.entry_type, t.payment_type, t.is_erawanna,
               t.operational_amount, t.accounting_amount, t.created_at,
               t.payment_status, t.collected_by, t.collected_at,
               t.payment_received, t.payment_due
        FROM dbo.trip_account_details t
        INNER JOIN dbo.weighbridge_trip w
            ON t.trip_ref = CAST(w.trip_id AS NVARCHAR(50))
        WHERE w.is_empty = 0
    """
    
    params = []
    if customer_type:
        query += " AND t.entry_type = ?"
        params.append(customer_type)
    if payment_type:
        query += " AND t.payment_type = ?"
        params.append(payment_type)
    if is_erawanna is not None:
        query += " AND t.is_erawanna = ?"
        params.append(int(is_erawanna))
    
    cursor.execute(query, params)
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    
    result = []
    for row in rows:
        result.append(TripPayment(
            trip_ref=row.trip_ref,
            vehicle_number=row.vehicle_number,
            entry_type=row.entry_type,
            payment_type=row.payment_type,
            is_erawanna=bool(row.is_erawanna),
            operational_amount=float(row.operational_amount),
            accounting_amount=float(row.accounting_amount),
            captured_at=row.created_at.isoformat(),
            customer_type=row.entry_type,
            payment_status=row.payment_status,
            collected_by=row.collected_by,
            collected_at=row.collected_at.isoformat() if row.collected_at else None,
            payment_received=float(row.payment_received) if row.payment_received is not None else 0,
            payment_due=float(row.payment_due) if row.payment_due is not None else 0
        ))

    return result

class BulkPayment(BaseModel):
    trip_refs: List[str]
    collected_amounts: List[float]  # Match order of trip_refs
    officer_id: str  # Optional, who collected
    payment_type: str  # Cash / Credit / Cheque

@app.post("/api/payments/collect")
def collect_bulk_payment(payment: BulkPayment):
    if len(payment.trip_refs) != len(payment.collected_amounts):
        raise HTTPException(status_code=400, detail="Mismatch in trip_refs and collected_amounts")
    
    conn = get_db()
    cursor = conn.cursor()
    
    for trip_ref, amount in zip(payment.trip_refs, payment.collected_amounts):
        cursor.execute("""
            UPDATE dbo.trip_account_details
            SET accounting_amount = accounting_amount - ?,
                collected_at = GETDATE()
            WHERE trip_ref = ?
        """, amount, trip_ref)
    
    conn.commit()
    cursor.close()
    conn.close()
    
    return {"status": "success", "message": f"Payments collected for {len(payment.trip_refs)} trips."}

@app.get("/api/weighbridge/trips-list")
def get_all_trips():
    conn = None
    cursor = None
    try:
        conn = get_db()  # Your DB connection function
        cursor = conn.cursor()

        query = """
            SELECT trip_id, vehicle_number, entry_type, tare_weight, tare_time, 
                   gross_weight, gross_time, net_weight, operational_amount, 
                   accounting_amount, captured_at
            FROM dbo.weighbridge_trip
            ORDER BY captured_at DESC
        """
        cursor.execute(query)
        rows = cursor.fetchall()

        data = []
        for row in rows:
            data.append({
                "trip_id": str(row.trip_id),
                "vehicle_number": row.vehicle_number,
                "entry_type": row.entry_type,
                "tare_weight": row.tare_weight,
                "tare_time": row.tare_time.isoformat() if row.tare_time else None,
                "gross_weight": row.gross_weight,
                "gross_time": row.gross_time.isoformat() if row.gross_time else None,
                "net_weight": row.net_weight,
                "operational_amount": row.operational_amount,
                "accounting_amount": row.accounting_amount,
                "captured_at": row.captured_at.isoformat() if row.captured_at else None
            })

        return {"status": "success", "data": data}

    except Exception as e:
        return JSONResponse({"status":"error", "message": str(e)}, status_code=500)

    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

# Request body
class CashCollection(BaseModel):
    trip_id: str
    vehicle_number: str
    customer_type: str
    due_amount: int
    collected_amount: int
    balance_amount: int
    payment_mode: Optional[str] = "CASH"

@app.post("/api/weighbridge/cash-collection")
def save_cash_collection(payload: CashCollection):
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO dbo.weighbridge_cash_collection
            (trip_id, vehicle_number, customer_type, due_amount, collected_amount, balance_amount, payment_mode)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (payload.trip_id, payload.vehicle_number, payload.customer_type,
              payload.due_amount, payload.collected_amount, payload.balance_amount, payload.payment_mode))
        conn.commit()
        return {"status": "success", "message": "Cash collection saved successfully"}
    except Exception as e:
        return {"status": "error", "message": str(e)}
    finally:
        try:
            cursor.close()
            conn.close()
        except:
            pass

@app.get("/entry-gate")
@app.get("/entry-gate/")
async def dashboard(request: Request):
    token = request.cookies.get("session_token")
    # user_modules = []

    if token:
        conn = get_db()
        cursor = conn.cursor()

        # Get user_id from session
        cursor.execute("""
            SELECT user_id
            FROM dbo.user_sessions
            WHERE session_token = ?
              AND expires_at > GETDATE()
        """, token)
        row = cursor.fetchone()

        user_modules = get_user_modules(request)
        print(f"user_modules {user_modules}")

        conn.close()

    return templates.TemplateResponse(
        "entry-officer.html",
        {
            "request": request,
            "modules": user_modules
        }
    )

from fastapi.responses import RedirectResponse
from fastapi import Request

@app.exception_handler(Exception)
async def auth_exception_handler(request: Request, exc: Exception):

    if str(exc) == "NO_SESSION":
        return RedirectResponse("/login")

    if str(exc) == "NO_PERMISSION":
        return templates.TemplateResponse(
            "403.html",
            {"request": request},
            status_code=403
        )

    raise exc


@app.get("/weighing-bay", response_class=HTMLResponse)
def home(request: Request,
    current_user: dict = Depends(get_current_user),
    access=Depends(require_module_access("SuperAdmin"))
    ):
    user_modules = get_user_modules(request)
    return templates.TemplateResponse("weight-bay.html",
        {
            "request": request,
            "modules": user_modules,
            "current_user": current_user
        }
    )

@app.get("/exit-officer", response_class=HTMLResponse)
def home(request: Request,
    current_user: dict = Depends(get_current_user),
    access=Depends(require_module_access("SuperAdmin"))
    ):
    user_modules = get_user_modules(request)
    return templates.TemplateResponse("exit-officer.html",
        {
            "request": request,
            "modules": user_modules,
            "current_user": current_user
        }
    )

# @app.get("/role", response_class=HTMLResponse)
# @app.get("/role/", response_class=HTMLResponse)
# async def role_page(
#     request: Request, 
#     current_user: dict = Depends(get_current_user),
#     access=Depends(require_module_access("SuperAdmin"))
#     ):
#     # Get DB connection
#     conn = get_db()
#     cursor = conn.cursor()

#     # ------------------------
#     # Fetch all roles
#     # ------------------------
#     cursor.execute("SELECT id, role_name, description FROM roles ORDER BY role_name")
#     roles = cursor.fetchall()  # List of tuples

#     # Convert to list of dicts for template
#     roles = [{"id": r[0], "role_name": r[1], "description": r[2]} for r in roles]

#     # ------------------------
#     # Fetch users with roles
#     # ------------------------
#     cursor.execute("""
#         SELECT u.id, u.username, u.email, u.phone, r.role_name, u.is_active
#         FROM users u
#         LEFT JOIN user_roles ur ON ur.user_id = u.id
#         LEFT JOIN roles r ON r.id = ur.role_id
#         ORDER BY u.username
#     """)
#     users = cursor.fetchall()
#     users = [
#         {
#             "id": u[0],
#             "username": u[1],
#             "email": u[2],
#             "phone": u[3],
#             "role_name": u[4] if u[4] else "N/A",
#             "is_active": u[5]
#         } for u in users
#     ]
#     user_modules = get_user_modules(request)
#     print

#     return templates.TemplateResponse(
#         "role.html",
#         {
#             "request": request,
#             "roles": roles,
#             "users": users,
#             "modules": user_modules,
#             "current_user":current_user
#         }
#     )


@app.get("/role", response_class=HTMLResponse)
@app.get("/role/", response_class=HTMLResponse)
async def role_page(
    request: Request,
    current_user: dict = Depends(get_current_user),
    access=Depends(require_module_access("SuperAdmin"))
):
    conn = get_db()
    cursor = conn.cursor()

    # ------------------------
    # Fetch all roles
    # ------------------------
    cursor.execute("SELECT id, role_name, description FROM dbo.roles ORDER BY role_name")
    roles = [{"id": r[0], "role_name": r[1], "description": r[2]} for r in cursor.fetchall()]

    # ------------------------
    # Fetch all modules
    # ------------------------
    cursor.execute("SELECT id, module_name, url_pattern, http_method FROM api_permissions ORDER BY module_name")
    module = [{"id": m[0], "module_name": m[1], "url_pattern": m[2], "http_method": m[3]} for m in cursor.fetchall()]

    # ------------------------
    # Fetch current module assignments for roles
    # ------------------------
    cursor.execute("""
        SELECT module_name, role_id
        FROM module_access
    """)
    module_access = cursor.fetchall()
    user_modules = get_user_modules(request)
    access_map = {}
    for m_name, role_id in module_access:
        if m_name not in access_map:
            access_map[m_name] = []
        access_map[m_name].append(role_id)

    conn.close()

    return templates.TemplateResponse(
        "role.html",
        {
            "request": request,
            "roles": roles,
            "module": module,
            "modules": user_modules,
            "access_map": access_map,
            "current_user": current_user
        }
    )

@app.post("/module-access/assign")
async def assign_module_access(
    role_id: int = Form(...),
    module_id: int = Form(...),
    current_user: dict = Depends(get_current_user),
    access=Depends(require_module_access("SuperAdmin"))
):
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute(
        "SELECT COUNT(1) FROM dbo.module_access WHERE role_id=? AND module_id=?",
        (role_id, module_id)
    )
    exists = cursor.fetchone()[0]

    if exists:
        conn.close()
        return RedirectResponse(url="/role", status_code=303)

    cursor.execute("SELECT module_name FROM dbo.module_access WHERE id=?", (module_id,))
    module_row = cursor.fetchone()

    if not module_row:
        conn.close()
        raise HTTPException(status_code=400, detail="Invalid module ID")

    module_name = module_row[0]

    random_module_id = random.randint(1000, 9999)
    cursor.execute(
        "INSERT INTO dbo.module_access (role_id, module_id, module_name) VALUES (?, ?, ?)",
        (role_id, random_module_id, module_name)
    )
    conn.commit()
    conn.close()

    return RedirectResponse(url="/role", status_code=303)

from fastapi import Form, Depends
from fastapi.responses import RedirectResponse
import datetime


from pydantic import BaseModel
from typing import Optional

class TripEntry(BaseModel):
    trip_id: str
    entry_time: str
    site: Optional[str]
    lane: Optional[str]
    entry_type: Optional[str]

    vehicle_number: str
    driver_name: Optional[str]
    driver_id_type: Optional[str]
    driver_id_number: Optional[str]

    driver_photo: Optional[str]
    created_by: Optional[str]

@app.post("/api/entry/create-trip")
async def create_trip(data: TripEntry):

    try:
        conn = get_db()
        cursor = conn.cursor()

        # convert time
        from datetime import datetime
        entry_time = datetime.strptime(data.entry_time, "%d/%m/%Y, %I:%M:%S %p")

        # optional: clean base64
        photo_base64 = None
        if data.driver_photo and "base64," in data.driver_photo:
            photo_base64 = data.driver_photo.split("base64,")[1]

        query = """
        INSERT INTO dbo.trip_entry (
            trip_id,
            entry_time,
            site,
            lane,
            entry_type,
            vehicle_number,
            driver_name,
            driver_id_type,
            driver_id_number,
            driver_photo_base64,
            created_by
        )
        VALUES (?,?,?,?,?,?,?,?,?,?,?)
        """

        cursor.execute(
            query,
            data.trip_id,
            entry_time,
            data.site,
            data.lane,
            data.entry_type,
            data.vehicle_number,
            data.driver_name,
            data.driver_id_type,
            data.driver_id_number,
            photo_base64,
            data.created_by
        )

        conn.commit()
        print(data.trip_id)

        return {
            "status": "success",
            "message": "Trip Entry Created",
            "trip_id": data.trip_id
        }

    except Exception as e:
        import traceback
        traceback.print_exc
        return {
            "status": "error",
            "message": str(e)
        }

    finally:
        cursor.close()
        conn.close()


class PriceRequest(BaseModel):
    customer_type: str
    is_erawanna: bool

class PriceResponse(BaseModel):
    customer_type: str
    price: int


@app.post("/get_price", response_model=PriceResponse)
def get_price(request: PriceRequest):
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT price_without_rawanna, price_with_rawanna
            FROM dbo.weighbridge_pricing
            WHERE customer_type = ?
        """, request.customer_type.upper())

        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Customer type not found")
        price = row.price_with_rawanna if request.is_erawanna else row.price_without_rawanna
        cursor.close()
        conn.close()
        print(request.customer_type.upper(), price)
        return {"customer_type": request.customer_type.upper(), "price": price}
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise e

class VehicleType(BaseModel):
    vehicle_type: str
    description: str
    rawan_capacity_tons: float

@app.get("/vehicle-types", response_model=List[VehicleType])
def get_vehicle_types():
    """
    Fetch all vehicle types and their rawan capacities.
    """
    conn = get_db()
    cursor = conn.cursor()
    
    query = "SELECT VehicleType, Description, RawanCapacityTons FROM VehicleTypeCapacityUP"
    cursor.execute(query)
    
    rows = cursor.fetchall()
    result = []
    for row in rows:
        result.append(VehicleType(
            vehicle_type=row.VehicleType,
            description=row.Description,
            rawan_capacity_tons=float(row.RawanCapacityTons)
        ))
    
    conn.close()
    return result

from datetime import datetime
from typing import Optional
from pydantic import BaseModel
class TripAccountDetails(BaseModel):
    trip_ref: str
    vehicle_number: str
    vehicle_type: str
    vehicle_mode: str
    driver_name: str
    customer_id: Optional[str] = None
    payment_type: str
    entry_type: str
    is_erawanna: bool
    operational_amount: float
    accounting_amount: float
    created_at: Optional[datetime] = None


# Save trip accounting details
@app.post("/api/account/save", response_model=dict)
def save_account_details(account: TripAccountDetails):
    conn = get_db()
    cursor = conn.cursor()
    
    try:
        # Check if record exists for the same trip_ref, vehicle_number and date
        cursor.execute("""
            SELECT accounting_amount 
            FROM dbo.trip_account_details
            WHERE trip_ref = ? 
              AND vehicle_number = ? 
              AND CAST(created_at AS DATE) = CAST(? AS DATE)
        """, account.trip_ref, account.vehicle_number, account.created_at or datetime.now())
        
        row = cursor.fetchone()
        
        if row:
            # Update existing record
            cursor.execute("""
                UPDATE dbo.trip_account_details
                SET vehicle_type = ?,
                    vehicle_mode = ?,
                    driver_name = ?,
                    customer_id = ?,
                    payment_type = ?,
                    entry_type = ?,
                    is_erawanna = ?,
                    operational_amount = ?,
                    accounting_amount = ?,
                    created_at = ?
                WHERE trip_ref = ? AND vehicle_number = ? AND CAST(created_at AS DATE) = CAST(? AS DATE)
            """,
            account.vehicle_type,
            account.vehicle_mode,
            account.driver_name,
            account.customer_id,
            account.payment_type,
            account.entry_type,
            int(account.is_erawanna),
            account.operational_amount,
            account.accounting_amount,
            account.created_at or datetime.now(),
            account.trip_ref,
            account.vehicle_number,
            account.created_at or datetime.now()
            )
            message = "Account details updated."
        else:
            # Insert new record
            cursor.execute("""
                INSERT INTO dbo.trip_account_details
                (trip_ref, vehicle_number, vehicle_type, vehicle_mode, driver_name,
                 customer_id, payment_type, entry_type, is_erawanna, operational_amount,
                 accounting_amount, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            account.trip_ref,
            account.vehicle_number,
            account.vehicle_type,
            account.vehicle_mode,
            account.driver_name,
            account.customer_id,
            account.payment_type,
            account.entry_type,
            int(account.is_erawanna),
            account.operational_amount,
            account.accounting_amount,
            account.created_at or datetime.now()
            )
            message = "Account details saved."
        
        conn.commit()
        return {"status": "success", "message": message}
    
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    
    finally:
        conn.close()

# List all trip accounting records
@app.get("/api/account/list", response_model=List[TripAccountDetails])
def list_account_details():
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT trip_ref, vehicle_number, vehicle_type, vehicle_mode, driver_name,
                   customer_id, payment_type, entry_type, is_erawanna,
                   operational_amount, accounting_amount, created_at
            FROM dbo.trip_account_details
            ORDER BY created_at DESC
        """)
        rows = cursor.fetchall()
        accounts = [
            TripAccountDetails(
                trip_ref=row.trip_ref,
                vehicle_number=row.vehicle_number,
                vehicle_type=row.vehicle_type,
                vehicle_mode=row.vehicle_mode,
                driver_name=row.driver_name,
                customer_id=row.customer_id,
                payment_type=row.payment_type,
                entry_type=row.entry_type,
                is_erawanna=bool(row.is_erawanna),
                operational_amount=float(row.operational_amount),
                accounting_amount=float(row.accounting_amount),
                created_at=row.created_at
            )
            for row in rows
        ]
        return accounts
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()


# @app.get("/entry/list")
# def get_all_entries():
#     try:
#         conn = get_db()
#         cursor = conn.cursor()
#         cursor.execute("""
#             SELECT 
#                 id,
#                 trip_id,
#                 vehicle_number,
#                 driver_name,
#                 entry_time,
#                 site,
#                 lane,
#                 entry_type,
#                 trip_status
#             FROM trip_entry
#             ORDER BY entry_time DESC
#         """)
#         rows = cursor.fetchall()
#         data = []
#         for r in rows:
#             data.append({
#                 "id": r.id,
#                 "request_id": str(r.trip_id),  # convert UNIQUEIDENTIFIER to string
#                 "vehicle_no": r.vehicle_number,
#                 "driver_name": r.driver_name,
#                 "entry_time": r.entry_time.strftime("%d-%m-%Y %H:%M:%S") if r.entry_time else None,
#                 "site": r.site,
#                 "lane": r.lane,
#                 "entry_type": r.entry_type,
#                 "status": r.trip_status
#             })
#         return JSONResponse(content={"status":"success","count":len(data),"data":data})

#     except Exception as e:
#         return JSONResponse(content={"status":"error","message":str(e)}, status_code=500)

#     finally:
#         cursor.close()
#         conn.close()


from fastapi.responses import JSONResponse

@app.get("/entry/list")
def get_all_entries():
    try:
        conn = get_db()
        cursor = conn.cursor()

        # Fetch only trips where empty weight is not yet captured
        cursor.execute("""
            SELECT 
                te.id,
                te.trip_id,
                te.vehicle_number,
                te.driver_name,
                te.entry_time,
                te.site,
                te.lane,
                te.entry_type,
                te.trip_status,
                wt.tare_weight,
                wt.gross_weight,
                wt.is_empty
            FROM trip_entry te
            LEFT JOIN weighbridge_trip wt 
                ON te.trip_id = wt.trip_id
            WHERE wt.is_empty IS NULL
                OR wt.is_empty = 1
            ORDER BY te.entry_time DESC
        """)

        rows = cursor.fetchall()
        data = []
        for r in rows:
            is_empty = 1 if r.is_empty is None else 0
            data.append({
                "id": r.id,
                "request_id": str(r.trip_id),
                "vehicle_no": r.vehicle_number,
                "driver_name": r.driver_name,
                "entry_time": r.entry_time.strftime("%d-%m-%Y %H:%M:%S") if r.entry_time else None,
                "site": r.site,
                "lane": r.lane,
                "entry_type": r.entry_type,
                "status": r.trip_status,
                "is_empty": is_empty   # all returned rows are eligible for empty weight capture
            })

        return JSONResponse(content={"status": "success", "count": len(data), "data": data})

    except Exception as e:
        return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)

    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


# @app.post("/api/weighbridge/save-trip")
# def save_weighbridge_trip(payload: dict):
#     try:
#         conn = get_db()
#         cursor = conn.cursor()
#         from datetime import datetime
#         time = datetime.now()

#         cursor.execute("""
#             INSERT INTO weighbridge_trip (
#                 trip_id,
#                 vehicle_number,
#                 entry_type,
#                 tare_weight,
#                 tare_time,
#                 gross_weight,
#                 gross_time,
#                 net_weight,
#                 operational_amount,
#                 accounting_amount,
#                 captured_at
#             ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
#         """, (
#             payload.get("trip_ref"),
#             payload.get("vehicle_number"),
#             payload.get("entry_type"),
#             payload.get("tare_weight"),
#             time,  # You can send tare_time if needed
#             payload.get("gross_weight"),
#             time,  # You can send gross_time if needed
#             payload.get("net_weight"),
#             payload.get("operational_amount"),
#             payload.get("accounting_amount"),
#             payload.get("captured_at")
#         ))

#         conn.commit()
#         return JSONResponse(content={"status": "success", "message": "Weighbridge trip saved."})

#     except Exception as e:
#         return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)

#     finally:
#         cursor.close()
#         conn.close()

@app.post("/api/weighbridge/save-trip")
def save_weighbridge_trip(payload: dict):
    conn = get_db()
    cursor = conn.cursor()
    from datetime import datetime
    try:
        trip_id = payload.get("trip_ref")
        vehicle_no = payload.get("vehicle_number")
        entry_type = payload.get("entry_type")
        tare_weight = payload.get("tare_weight")
        gross_weight = payload.get("gross_weight")
        net_weight = payload.get("net_weight")
        operational_amount = payload.get("operational_amount")
        accounting_amount = payload.get("accounting_amount")
        captured_at = payload.get("captured_at") or datetime.now()

        # Check if trip already exists
        cursor.execute("SELECT id, tare_weight, gross_weight FROM weighbridge_trip WHERE trip_id = ?", (trip_id,))
        row = cursor.fetchone()

        if row is None:
            # First entry - insert as empty
            cursor.execute("""
                INSERT INTO weighbridge_trip (
                    trip_id, vehicle_number, entry_type, tare_weight, tare_time,
                    gross_weight, gross_time, net_weight, operational_amount, accounting_amount,
                    captured_at, is_empty, entry_time, exit_time
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                trip_id,
                vehicle_no,
                entry_type,
                tare_weight,
                datetime.now(),
                gross_weight,
                datetime.now() if gross_weight else None,
                net_weight,
                operational_amount,
                accounting_amount,
                captured_at,
                1,                  # is_empty
                datetime.now(),     # entry_time
                datetime.now() if gross_weight else None  # exit_time if gross captured
            ))
        else:
            # Update existing trip with gross weight
            cursor.execute("""
                UPDATE weighbridge_trip
                SET gross_weight = ?,
                    gross_time = ?,
                    net_weight = ?,
                    operational_amount = ?,
                    accounting_amount = ?,
                    is_empty = 0,
                    exit_time = ?
                WHERE trip_id = ?
            """, (
                gross_weight,
                datetime.now(),
                net_weight,
                operational_amount,
                accounting_amount,
                datetime.now(),
                trip_id
            ))

        conn.commit()
        return JSONResponse(content={"status": "success", "message": "Weighbridge trip saved."})

    except Exception as e:
        return JSONResponse(content={"status": "error", "message": str(e)}, status_code=500)
    finally:
        cursor.close()
        conn.close()



class Customer(BaseModel):
    customer_id: str
    name: str
    payment_type: str
    rawanna_price: float
    e_rawanna_price: float
    created_at: datetime
    updated_at: datetime
    model_config = {
        "from_attributes": True,
        "arbitrary_types_allowed": True
    }

# ---------------- ROUTES ----------------

# Get all customers
@app.get("/api/customers", response_model=List[Customer])
def get_all_customers():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT customer_id, name, payment_type, rawanna_price, e_rawanna_price, created_at, updated_at FROM customer_master")
    rows = cursor.fetchall()
    conn.close()

    customers = [
        Customer(
            customer_id=row.customer_id,
            name=row.name,
            payment_type=row.payment_type,
            rawanna_price=float(row.rawanna_price),
            e_rawanna_price=float(row.e_rawanna_price),
            created_at=row.created_at,
            updated_at=row.updated_at
        )
        for row in rows
    ]
    return customers

# Get single customer by customer_id
@app.get("/api/customers/{customer_id}", response_model=Customer)
def get_customer(customer_id: str):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT customer_id, name, payment_type, rawanna_price, e_rawanna_price, created_at, updated_at "
        "FROM customer_master WHERE customer_id = ?", customer_id
    )
    row = cursor.fetchone()
    conn.close()

    if not row:
        raise HTTPException(status_code=404, detail="Customer not found")

    return Customer(
        customer_id=row.customer_id,
        name=row.name,
        payment_type=row.payment_type,
        rawanna_price=float(row.rawanna_price),
        e_rawanna_price=float(row.e_rawanna_price),
        created_at=row.created_at,
        updated_at=row.updated_at
    )

# ------------------- GET ENTRY DETAILS BY TRIP ID -------------------
@app.get("/entry/details/{trip_id}")
def get_entry_details(trip_id: str):
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT 
                te.id,
                te.trip_id,
                te.entry_time,
                te.site,
                te.lane,
                te.entry_type,
                te.vehicle_number,
                te.driver_name,
                te.driver_id_type,
                te.driver_id_number,
                te.driver_photo_base64,
                te.trip_status,
                te.created_by,
                te.created_at,
                wt.tare_weight,
                wt.gross_weight,
                wt.is_empty
            FROM trip_entry te
            LEFT JOIN weighbridge_trip wt 
                ON te.trip_id = wt.trip_id
            WHERE te.trip_id = ?
        """, (trip_id,))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Request ID not found")
        
        # Determine is_empty
        # If weighbridge record does not exist OR is_empty is NULL or 1 -> allow empty capture
        is_empty = 1 if (row.is_empty is None or row.is_empty == 1) else 0
        tare_weight = 0 if row.tare_weight is None else row.tare_weight
        gross_weight = 0 if row.gross_weight is None else row.gross_weight

        data = {
            "id": row.id,
            "request_id": str(row.trip_id),
            "entry_time": row.entry_time.strftime("%d-%m-%Y %H:%M:%S") if row.entry_time else None,
            "site": row.site,
            "lane": row.lane,
            "entry_type": row.entry_type,
            "vehicle_number": row.vehicle_number,
            "driver_name": row.driver_name,
            "driver_id_type": row.driver_id_type,
            "driver_id_number": row.driver_id_number,
            "driver_photo": f"data:image/png;base64,{row.driver_photo_base64}" if row.driver_photo_base64 else None,
            "trip_status": row.trip_status,
            "created_by": row.created_by,
            "created_at": row.created_at.strftime("%d-%m-%Y %H:%M:%S") if row.created_at else None,
            "tare_weight": tare_weight,
            "gross_weight": gross_weight,
            "is_empty": is_empty  # frontend will use this to enable/disable buttons
        }

        return JSONResponse(content={"status": "success", "data": data})

    except Exception as e:
        return JSONResponse(content={"status":"error","message":str(e)}, status_code=500)

    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

@app.post("/user/create")
def user_create(
    username: str = Form(...),
    email: str = Form(None),
    phone: str = Form(None),
    role_id: int = Form(...),
    current_user: dict = Depends(get_current_user)
):
    print(current_user)
    otp_password = "OTP_AUTH_NO_PASSWORD"
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            INSERT INTO dbo.users
            (username, password_hash, email, phone, created_by, created_at)
            OUTPUT INSERTED.id
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            username,
            otp_password,
            email,
            phone,
            current_user['user_id'],
            datetime.datetime.now()
        ))
        user_id = cursor.fetchone()[0]
        cursor.execute("""
            INSERT INTO dbo.user_roles
            (user_id, role_id, assigned_at)
            VALUES (?, ?, ?)
        """, (
            user_id,
            role_id,
            datetime.datetime.now()
        ))

        conn.commit()
    except Exception as e:
        conn.rollback()
        raise e

    finally:
        conn.close()

    return RedirectResponse(url="/user", status_code=303)



@app.get("/user", response_class=HTMLResponse)
def user_list(request: Request, current_user: dict = Depends(get_current_user)):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT u.id, u.username, u.email, u.phone, u.is_active, r.role_name
        FROM dbo.users u
        LEFT JOIN dbo.roles r ON r.id = u.created_by
    """)
    user_modules = get_user_modules(request)
    users = [dict(zip([column[0] for column in cursor.description], row)) for row in cursor.fetchall()]
    
    cursor.execute("SELECT id, role_name FROM dbo.roles")
    roles = [dict(zip([column[0] for column in cursor.description], row)) for row in cursor.fetchall()]

    conn.close()
    return templates.TemplateResponse("user.html", {"request": request, "users": users, "roles": roles, "modules": user_modules})

@app.get("/notification-management", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse("notification.html", {"request": request})


class Notification(BaseModel):
    title: str
    start_date: str
    end_date: str
    attachment_type: str
    employees: List[str]

notifications = []

@app.get("/notifications/")
def get_notifications():
    return notifications

@app.post("/notifications/")
def add_notification(notification: Notification):
    notifications.append(notification)
    return {"message": "Notification added successfully", "notification": notification}

@app.get("/.well-known/appspecific/com.chrome.devtools.json")
def chrome_devtools():
    return {}

@app.get("/case-studies", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse("casestudies.html", {"request": request})

@app.get("/", response_class=HTMLResponse)
def login(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})

@app.get("/signup", response_class=HTMLResponse)
def signup(request: Request):
    return templates.TemplateResponse("signup.html", {"request": request})

@app.get("/network-outage", response_class=HTMLResponse)
def network_outage_overview(request: Request):
    return templates.TemplateResponse(
        "case-network-outage.html",
        {"request": request}
    )

@app.get("/system-performance-report", response_class=HTMLResponse)
def network_outage_overview(request: Request):
    return templates.TemplateResponse(
        "system-performance-report.html",
        {"request": request}
    )



import os
import smtplib
from email.message import EmailMessage
from email.utils import formatdate
from pathlib import Path

import os
import smtplib
from email.message import EmailMessage
from email.utils import formatdate

def send_notification_email(
    to_email: str,
    title: str,
    message: str,
    start_date: str,
    end_date: str,
    emp_name :str,
    attachment_type: str = None,
    attachment_path: str = None,
    notification_id: int = None
):
    """
    Sends a styled HTML email notification with optional attachment.

    Parameters:
        to_email (str): Recipient's email address.
        title (str): Notification title.
        message (str): Notification message/body.
        start_date (str): Notification start date.
        end_date (str): Notification end date.
        attachment_type (str, optional): "FILE" if sending a file.
        attachment_path (str, optional): Path to the attachment file.
        notification_id (int, optional): ID of the notification for reference.
    """

    # ---------------- CREATE EMAIL ----------------
    msg = EmailMessage()
    msg["Subject"] = f"Notification #{notification_id}: {title}"
    msg["From"] = os.getenv("FROM_EMAIL")
    msg["To"] = to_email
    msg["Date"] = formatdate(localtime=True)

   # ---------------- PLAIN TEXT FALLBACK ----------------
    plain_body = (
        f"Dear {emp_name},\n\n"
        f"This is to formally inform you of the following notification issued by "
        f"GA Infraprojects Ltd.\n\n"
        f"{message}\n\n"
        f"Notification Details:\n"
        f"Notification ID: {notification_id}\n"
        f"Start Date: {start_date}\n"
        f"End Date: {end_date}\n\n"
        f"Please refer to the attachment or provided link for further details.\n\n"
        f"Regards,\n"
        f"GA Infraprojects Ltd.\n"
        f"(This is an automated message. Please do not reply.)"
    )
    msg.set_content(plain_body)

    # ---------------- HTML BODY ----------------
    html_body = f"""
    <html>
    <head>
        <style>
            body {{
                font-family: Arial, sans-serif;
                background-color: #f9f9f9;
                color: #333;
                margin: 0;
                padding: 0;
            }}
            .container {{
                background-color: #ffffff;
                padding: 20px;
                border-radius: 10px;
                border: 1px solid #ddd;
                max-width: 600px;
                margin: 20px auto;
            }}
            h2 {{
                color: #2e7d32;
                margin-bottom: 10px;
            }}
            p {{
                font-size: 14px;
                line-height: 1.6;
                margin: 8px 0;
            }}
            .footer {{
                font-size: 12px;
                color: #777;
                margin-top: 20px;
                text-align: center;
            }}
            .highlight {{
                color: #1b5e20;
                font-weight: bold;
            }}
            .details {{
                background-color: #f1f8e9;
                padding: 12px;
                border-radius: 5px;
                margin-top: 12px;
            }}
            a.button {{
                display: inline-block;
                padding: 10px 15px;
                margin-top: 10px;
                background-color: #2e7d32;
                color: #ffffff !important;
                text-decoration: none;
                border-radius: 5px;
                font-size: 13px;
            }}
        </style>
    </head>

    <body>
        <div class="container">
            <h2>📢 {title}</h2>

            <p>Dear {emp_name},</p>

            <p>
                This is to formally inform you of the following notification issued by
                <strong>GA Infraprojects Ltd.</strong>
            </p>

            <p>{message}</p>

            <div class="details">
                <p><span class="highlight">Notification ID:</span> {notification_id}</p>
                <p><span class="highlight">Start Date:</span> {start_date}</p>
                <p><span class="highlight">End Date:</span> {end_date}</p>
            </div>

            {f'''
            <p>
                Attachment:
                <a href="file://{attachment_path}" class="button">
                    {os.path.basename(attachment_path)}
                </a>
            </p>
            ''' if attachment_type == "FILE" and attachment_path else ""}

            <p>
                Please review the above details carefully and take any necessary action
                within the specified timeframe.
            </p>

            <p>Thank you for your cooperation.</p>

            <p class="footer">
                This is an automated message from GA Infraprojects Ltd.<br>
                Please do not reply to this email.
            </p>
        </div>
    </body>
    </html>
    """

    msg.add_alternative(html_body, subtype="html")


    # ---------------- ATTACH FILE ----------------
    if attachment_type == "FILE" and attachment_path:
        try:
            with open(attachment_path, "rb") as f:
                file_data = f.read()
                file_name = os.path.basename(attachment_path)
                msg.add_attachment(
                    file_data,
                    maintype="application",
                    subtype="octet-stream",
                    filename=file_name
                )
        except Exception as e:
            print(f"[Warning] Failed to attach file: {e}")

    # ---------------- SEND EMAIL ----------------
    try:
        smtp_server = os.getenv("SMTP_SERVER")
        smtp_port = int(os.getenv("SMTP_PORT"))
        from_email = os.getenv("FROM_EMAIL")
        email_password = os.getenv("EMAIL_CRED")

        with smtplib.SMTP(smtp_server, smtp_port) as server:
            server.starttls()
            server.login(from_email, email_password)
            server.send_message(msg)

        print(f"[Success] Email sent to {to_email} (Notification #{notification_id})")

    except Exception as e:
        print(f"[Error] Failed to send email to {to_email}: {e}")
        raise e


UPLOAD_DIR = "templates/ai-template/uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

import os
import os

# ---------------- HELPERS ----------------
def format_phone(phone: str, country_code: str = "91") -> str:
    """Format local number to international format for WhatsApp"""
    phone = phone.strip()
    if phone.startswith("0"):
        phone = phone[1:]
    if not phone.startswith("+"):
        phone = f"+{country_code}{phone}"
    return phone


@contextmanager
def get_cursor():
    conn = get_db()
    try:
        cursor = conn.cursor()
        yield cursor
        conn.commit()
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        cursor.close()
        conn.close()

# -----------------------------
# Fetch all helper function
# -----------------------------
def fetch_all(query: str, params: list = None):
    results = []
    with get_cursor() as cursor:
        if params:
            cursor.execute(query, params)
        else:
            cursor.execute(query)
        columns = [column[0] for column in cursor.description]
        for row in cursor.fetchall():
            results.append(dict(zip(columns, row)))
    return results

@app.get("/contact", response_class=HTMLResponse)
def geo_analytics(request: Request):
    return templates.TemplateResponse(
        "contact.html",
        {"request": request}
    )

# @app.post("/send-otp")
# def send_otp(email: str = Form(...)):
#     conn = get_db()
#     cursor = conn.cursor()

#     cursor.execute("""
#         SELECT u.id
#         FROM dbo.users u
#         WHERE u.email = ?
#           AND u.is_active = 1
#           AND u.is_deleted = 0
#           AND u.is_locked = 0
#           AND EXISTS (
#                 SELECT 1
#                 FROM dbo.user_roles ur
#                 WHERE ur.user_id = u.id
#           )
#     """, email)

#     user = cursor.fetchone()

#     # IMPORTANT: same response for both cases
#     if not user:
#         conn.close()
#         return JSONResponse({
#             "success": True,
#             "message": "If this email is registered, an OTP has been sent."
#         })

#     user_id = user[0]

#     # prevent spamming (30 sec rule)
#     cursor.execute("""
#         SELECT created_at 
#         FROM dbo.otp_store 
#         WHERE user_id = ?
#           AND created_at > DATEADD(SECOND, -30, GETDATE())
#     """, user_id)

#     recent = cursor.fetchone()
#     if recent:
#         conn.close()
#         return JSONResponse({
#             "success": True,
#             "message": "OTP already sent. Please wait 30 seconds."
#         })

#     # otp = str(random.randint(100000, 999999))
#     otp = str(123456)
#     expiry = datetime.datetime.now() + timedelta(minutes=5)

#     cursor.execute("DELETE FROM dbo.otp_store WHERE user_id = ?", user_id)

#     cursor.execute("""
#         INSERT INTO dbo.otp_store (user_id, email, otp, expires_at)
#         VALUES (?, ?, ?, ?)
#     """, user_id, email, otp, expiry)

#     conn.commit()
#     conn.close()

#     send_otp_email(email, otp)

#     return JSONResponse({
#         "success": True,
#         "message": "OTP sent successfully"
#     })



@app.post("/send-otp")
def send_otp(email: str = Form(...)):
    from datetime import datetime
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT u.id
        FROM dbo.users u
        WHERE u.email = ?
          AND u.is_active = 1
          AND u.is_deleted = 0
          AND u.is_locked = 0
          AND EXISTS (
                SELECT 1
                FROM dbo.user_roles ur
                WHERE ur.user_id = u.id
          )
    """, (email,))
    user = cursor.fetchone()
    if not user:
        conn.close()
        return JSONResponse({
            "success": True,
            "message": "If this email is registered, an OTP has been sent."
        })

    user_id = user[0]
    cursor.execute("""
        SELECT created_at
        FROM dbo.otp_store
        WHERE user_id = ?
          AND created_at > DATEADD(SECOND, -30, GETDATE())
    """, (user_id,))
    recent = cursor.fetchone()
    if recent:
        conn.close()
        return JSONResponse({
            "success": True,
            "message": "OTP already sent. Please wait 30 seconds."
        })
    ist_now = datetime.now(ZoneInfo("Asia/Kolkata"))
    expiry = ist_now + timedelta(minutes=5)
    otp = 123456
    cursor.execute("DELETE FROM dbo.otp_store WHERE user_id = ?", (user_id,))
    cursor.execute("""
        INSERT INTO dbo.otp_store (user_id, email, otp, expires_at, created_at)
        VALUES (?, ?, ?, ?, ?)
    """, (user_id, email, otp, expiry, ist_now))

    conn.commit()
    conn.close()
    send_otp_email(email, otp)

    return JSONResponse({
        "success": True,
        "message": "OTP sent successfully"
    })


from fastapi import Request

def get_user_permissions(request: Request):
    """
    Returns a list of permission_keys for the currently logged-in user.
    Returns [] if not logged in or session expired.
    """
    token = request.cookies.get("session_token")
    if not token:
        return []

    conn = get_db()
    cursor = conn.cursor()

    # 1️⃣ Get valid session
    cursor.execute("""
        SELECT user_id
        FROM dbo.user_sessions
        WHERE session_token = ?
          AND expires_at > GETDATE()
    """, token)
    row = cursor.fetchone()
    if not row:
        conn.close()
        return []

    user_id = row[0]

    # 2️⃣ Get all permissions via roles
    cursor.execute("""
        SELECT DISTINCT p.permission_key
        FROM dbo.user_roles ur
        JOIN dbo.role_permissions rp ON rp.role_id = ur.role_id
        JOIN dbo.permissions p ON p.id = rp.permission_id
        WHERE ur.user_id = ?
    """, user_id)

    permissions = [r[0] for r in cursor.fetchall()]
    conn.close()

    return permissions

@app.middleware("http")
async def inject_user_permissions(request: Request, call_next):
    request.state.permissions = get_user_permissions(request)
    response = await call_next(request)
    return response

@app.post("/verify-otp")
def verify_otp(request: Request, email: str = Form(...), otp: str = Form(...)):
    try:
        conn = get_db()
        cursor = conn.cursor()
        from datetime import datetime

        cursor.execute("""
            SELECT TOP 1 u.id, u.username, u.email, r.role_name
            FROM dbo.otp_store o
            JOIN dbo.users u ON u.id = o.user_id
            LEFT JOIN dbo.user_roles ur ON ur.user_id = u.id
            LEFT JOIN dbo.roles r ON r.id = ur.role_id
            WHERE o.email = ?
            AND o.otp = ?
            AND o.expires_at > GETDATE()
            AND o.is_used = 0
            AND u.is_active = 1
            AND u.is_deleted = 0
            AND u.is_locked = 0
        """, email, otp)

        rows = cursor.fetchall()

        if not rows:
            conn.close()
            return JSONResponse({"success": False, "message": "Invalid OTP"}, status_code=400)

        user_id = rows[0][0]
        username = rows[0][1]

        cursor.execute("""
            UPDATE dbo.otp_store
            SET is_used = 1
            WHERE email = ? AND otp = ?
        """, email, otp)

        conn.commit()
        conn.close()
        token = create_session(user_id, request)
        response = JSONResponse({"success": True})
        token1 = serializer.dumps(user_id)
        response.set_cookie(
            key="session_token",
            value=token,
            httponly=True,
            samesite="lax",
            secure=False,
            path="/",
            max_age=7200
        )
        response.set_cookie(
            key="session_token_verify",
            value=token1,
            httponly=True,
            samesite="lax",
            secure=False,
            path="/",
            max_age=7200
        )

        return response

    except Exception as e:
        import traceback
        traceback.print_exc()
        return JSONResponse({"success": False}, status_code=500)



@app.get("/me", include_in_schema=False)
@app.get("/me/")
def get_current_user(request: Request):
    print("\n========== /me API HIT ==========")

    try:
        # STEP 1 — Check Cookie
        token = request.cookies.get("session_token")
        print("Cookie token:", token)

        if not token:
            print("❌ No session_token cookie received from browser")
            return JSONResponse({"authenticated": False}, status_code=401)

        # STEP 2 — DB Connection
        try:
            conn = get_db()
            cursor = conn.cursor()
            print("✅ Database connected")
        except Exception as db_err:
            print("❌ Database connection failed:", db_err)
            raise db_err

        # STEP 3 — Session Lookup
        print("Checking session in user_sessions table...")
        cursor.execute("""
            SELECT 
                s.user_id,
                s.expires_at
            FROM dbo.user_sessions s
            WHERE s.session_token = ?
        """, token)

        session = cursor.fetchone()

        if not session:
            print("❌ Session token NOT found in user_sessions")
            conn.close()
            return JSONResponse({"authenticated": False}, status_code=401)

        print("✅ Session found:", session)

        # STEP 4 — Expiry Check
        print("Session expiry:", session[1])

        # STEP 5 — User + Role Fetch
        print("Fetching user + roles...")
        cursor.execute("""
            SELECT 
                u.id,
                u.username,
                u.email,
                r.role_name,
                u.is_active
            FROM dbo.user_sessions s
            JOIN dbo.users u ON u.id = s.user_id
            LEFT JOIN dbo.user_roles ur ON ur.user_id = u.id
            LEFT JOIN dbo.roles r ON r.id = ur.role_id
            WHERE s.session_token = ?
            AND s.expires_at > GETDATE()
        """, token)

        rows = cursor.fetchall()
        print("Query rows:", rows)

        conn.close()
        print("DB connection closed")

        if not rows:
            print("❌ Session exists but expired OR user inactive")
            return JSONResponse({"authenticated": False}, status_code=401)

        # STEP 6 — Build Response
        user_info = {
            "authenticated": True,
            "id": rows[0][0],
            "username": rows[0][1],
            "email": rows[0][2],
            "roles": [r[3] for r in rows if r[3] is not None]
        }

        print("✅ AUTH SUCCESS")
        print("User Info:", user_info)
        print("========== /me END ==========\n")

        return JSONResponse(user_info)

    except Exception as e:
        import traceback
        print("🔥 EXCEPTION OCCURRED IN /me")
        traceback.print_exc()
        return JSONResponse({"authenticated": False, "error": str(e)}, status_code=500)


from fastapi import FastAPI, UploadFile, File, Form, HTTPException
import httpx
import json

# ---------- EY CONFIG ----------
EY_AUTH_URL = "https://einvoicesyncapi.eyasp.in/einvoiceapi/v2.0/authenticate"
EY_OCR_URL = "https://einvoicesyncapi.eyasp.in/epdf/v1.0/process-file"

EY_HEADERS_AUTH = {
    "username": "irppdf@ey.eyasp.in",
    "password": "SW50Z2RpZ2lnc3QjMQ==",
    "apiaccesskey": "f55b23a0-67ba-46fc-93da-034f65e28a03",
    "Content-Type": "application/x-www-form-urlencoded"
}

EY_API_ACCESS_KEY = "f55b23a0-67ba-46fc-93da-034f65e28a03"


# ---------- HELPER: GET ACCESS TOKEN ----------
async def get_access_token() -> str:
    async with httpx.AsyncClient(timeout=30, verify=False) as client:
        response = await client.post(EY_AUTH_URL, headers=EY_HEADERS_AUTH)

    if response.status_code != 200:
        raise HTTPException(status_code=500, detail="EY Auth API failed")

    data = response.json()
    if data.get("status") != 1:
        raise HTTPException(status_code=500, detail="Invalid auth response from EY")

    return data["accessToken"]

from fastapi import HTTPException

from pydantic import BaseModel

class OCRDetailsRequest(BaseModel):
    request_id: str


from fastapi import Form

@app.post("/api/ocr/details")
def get_ocr_details_post(request_id: str = Form(...)):

    conn = get_db()
    cursor = conn.cursor()

    try:
        # 🔹 OCR REQUEST (MASTER)
        cursor.execute("""
            SELECT request_id, status, created_at
            FROM dbo.ocr_request
            WHERE request_id = ?
        """, request_id)
        req = cursor.fetchone()
        if not req:
            raise HTTPException(status_code=404, detail="Request ID not found")

        request_data = {
            "request_id": req.request_id,
            "status": req.status,
            "created_at": req.created_at
        }

        # 🔹 OCR VIN
        cursor.execute("""
            SELECT company, vin_number, model_number, type, color, engine_number,
                   created_at, updated_at
            FROM dbo.ocr_vin
            WHERE request_id = ?
        """, request_id)
        vin = cursor.fetchone()
        vin_data = None
        if vin:
            vin_data = {
                "company": vin.company,
                "vin_number": vin.vin_number,
                "model_number": vin.model_number,
                "type": vin.type,
                "color": vin.color,
                "engine_number": vin.engine_number,
                "created_at": vin.created_at,
                "updated_at": vin.updated_at
            }

        # 🔹 OCR CHASSIS
        cursor.execute("""
            SELECT chassis_number, created_at, updated_at
            FROM dbo.ocr_chassis
            WHERE request_id = ?
        """, request_id)
        chassis = cursor.fetchone()
        chassis_data = None
        if chassis:
            chassis_data = {
                "chassis_number": chassis.chassis_number,
                "created_at": chassis.created_at,
                "updated_at": chassis.updated_at
            }

        # 🔹 OCR ENGINE
        cursor.execute("""
            SELECT engine_number, created_at, updated_at
            FROM dbo.ocr_engine
            WHERE request_id = ?
        """, request_id)
        engine = cursor.fetchone()
        engine_data = None
        if engine:
            engine_data = {
                "engine_number": engine.engine_number,
                "created_at": engine.created_at,
                "updated_at": engine.updated_at
            }

        # 🔹 OCR CVIC (New Table)
        cursor.execute("""
            SELECT id, request_id, company_name, frame_number, frame_model, frame_model_type,
                   frame_model_option, frame_model_exterior_color, frame_model_exterior_interior,
                   engine_number, engine_model, engine_type, engine_option,
                   created_at, updated_at
            FROM dbo.ocr_cvic
            WHERE request_id = ?
        """, request_id)
        cvic = cursor.fetchone()
        cvic_data = None
        if cvic:
            cvic_data = {
                "id": cvic.id,
                "request_id": cvic.request_id,
                "company_name": cvic.company_name,
                "frame_number": cvic.frame_number,
                "frame_model": cvic.frame_model,
                "frame_model_type": cvic.frame_model_type,
                "frame_model_option": cvic.frame_model_option,
                "frame_model_exterior_color": cvic.frame_model_exterior_color,
                "frame_model_exterior_interior": cvic.frame_model_exterior_interior,
                "engine_number": cvic.engine_number,
                "engine_model": cvic.engine_model,
                "engine_type": cvic.engine_type,
                "engine_option": cvic.engine_option,
                "created_at": cvic.created_at,
                "updated_at": cvic.updated_at
            }

        return {
            "request_id": request_id,
            "request": request_data,
            "vin": vin_data,
            "chassis": chassis_data,
            "engine": engine_data,
            "cvic": cvic_data
        }

    finally:
        cursor.close()
        conn.close()



# @app.post("/api/ocr/all-records")
# def get_all_ocr_records():
#     conn = get_db()
#     cursor = conn.cursor()
#     try:
#         # 🔹 OCR REQUEST (MASTER) — all requests
#         cursor.execute("""
#             SELECT request_id, status, created_at
#             FROM dbo.ocr_request
#         """)
#         req_records = cursor.fetchall()
#         requests_list = [
#             {"request_id": r.request_id, "status": r.status, "created_at": r.created_at}
#             for r in req_records
#         ]

#         # 🔹 OCR VIN — all VINs
#         cursor.execute("""
#             SELECT company, vin_number, model_number, type, color, engine_number,
#                    created_at, updated_at, request_id
#             FROM dbo.ocr_vin
#         """)
#         vin_records = cursor.fetchall()
#         vin_list = [
#             {
#                 "company": v.company,
#                 "vin_number": v.vin_number,
#                 "model_number": v.model_number,
#                 "type": v.type,
#                 "color": v.color,
#                 "engine_number": v.engine_number,
#                 "created_at": v.created_at,
#                 "updated_at": v.updated_at,
#                 "request_id": v.request_id
#             } for v in vin_records
#         ]

#         # 🔹 OCR CHASSIS — all
#         cursor.execute("""
#             SELECT chassis_number, created_at, updated_at, request_id
#             FROM dbo.ocr_chassis
#         """)
#         chassis_list = [
#             {"chassis_number": c.chassis_number, "created_at": c.created_at, "updated_at": c.updated_at, "request_id": c.request_id}
#             for c in cursor.fetchall()
#         ]

#         # 🔹 OCR ENGINE — all
#         cursor.execute("""
#             SELECT engine_number, created_at, updated_at, request_id
#             FROM dbo.ocr_engine
#         """)
#         engine_list = [
#             {"engine_number": e.engine_number, "created_at": e.created_at, "updated_at": e.updated_at, "request_id": e.request_id}
#             for e in cursor.fetchall()
#         ]

#         # 🔹 OCR CVIC — all
#         cursor.execute("""
#             SELECT id, request_id, company_name, frame_number, frame_model, frame_model_type,
#                    frame_model_option, frame_model_exterior_color, frame_model_exterior_interior,
#                    engine_number, engine_model, engine_type, engine_option,
#                    created_at, updated_at
#             FROM dbo.ocr_cvic
#         """)
#         cvic_list = [
#             {
#                 "id": c.id,
#                 "request_id": c.request_id,
#                 "company_name": c.company_name,
#                 "frame_number": c.frame_number,
#                 "frame_model": c.frame_model,
#                 "frame_model_type": c.frame_model_type,
#                 "frame_model_option": c.frame_model_option,
#                 "frame_model_exterior_color": c.frame_model_exterior_color,
#                 "frame_model_exterior_interior": c.frame_model_exterior_interior,
#                 "engine_number": c.engine_number,
#                 "engine_model": c.engine_model,
#                 "engine_type": c.engine_type,
#                 "engine_option": c.engine_option,
#                 "created_at": c.created_at,
#                 "updated_at": c.updated_at
#             } for c in cursor.fetchall()
#         ]

#         return {
#             "requests": requests_list,
#             "vin": vin_list,
#             "chassis": chassis_list,
#             "engine": engine_list,
#             "cvic": cvic_list
#         }

#     finally:
#         cursor.close()
#         conn.close()

@app.post("/api/ocr/all-records")
def get_all_ocr_records():
    conn = get_db()
    cursor = conn.cursor()
    try:
        # 🔹 OCR REQUEST (MASTER) — newest first
        cursor.execute("""
            SELECT request_id, status, created_at
            FROM dbo.ocr_request
            ORDER BY created_at DESC
        """)
        req_records = cursor.fetchall()
        requests_list = [
            {
                "request_id": r.request_id,
                "status": r.status,
                "created_at": r.created_at
            }
            for r in req_records
        ]

        # 🔹 OCR VIN — newest first
        cursor.execute("""
            SELECT company, vin_number, model_number, type, color, engine_number,
                   created_at, updated_at, request_id
            FROM dbo.ocr_vin
            ORDER BY created_at DESC
        """)
        vin_records = cursor.fetchall()
        vin_list = [
            {
                "company": v.company,
                "vin_number": v.vin_number,
                "model_number": v.model_number,
                "type": v.type,
                "color": v.color,
                "engine_number": v.engine_number,
                "created_at": v.created_at,
                "updated_at": v.updated_at,
                "request_id": v.request_id
            }
            for v in vin_records
        ]

        # 🔹 OCR CHASSIS — newest first
        cursor.execute("""
            SELECT chassis_number, created_at, updated_at, request_id
            FROM dbo.ocr_chassis
            ORDER BY created_at DESC
        """)
        chassis_list = [
            {
                "chassis_number": c.chassis_number,
                "created_at": c.created_at,
                "updated_at": c.updated_at,
                "request_id": c.request_id
            }
            for c in cursor.fetchall()
        ]

        # 🔹 OCR ENGINE — newest first
        cursor.execute("""
            SELECT engine_number, created_at, updated_at, request_id
            FROM dbo.ocr_engine
            ORDER BY created_at DESC
        """)
        engine_list = [
            {
                "engine_number": e.engine_number,
                "created_at": e.created_at,
                "updated_at": e.updated_at,
                "request_id": e.request_id
            }
            for e in cursor.fetchall()
        ]

        # 🔹 OCR CVIC — newest first
        cursor.execute("""
            SELECT id, request_id, company_name, frame_number, frame_model, frame_model_type,
                   frame_model_option, frame_model_exterior_color, frame_model_exterior_interior,
                   engine_number, engine_model, engine_type, engine_option,
                   created_at, updated_at
            FROM dbo.ocr_cvic
            ORDER BY created_at DESC
        """)
        cvic_list = [
            {
                "id": c.id,
                "request_id": c.request_id,
                "company_name": c.company_name,
                "frame_number": c.frame_number,
                "frame_model": c.frame_model,
                "frame_model_type": c.frame_model_type,
                "frame_model_option": c.frame_model_option,
                "frame_model_exterior_color": c.frame_model_exterior_color,
                "frame_model_exterior_interior": c.frame_model_exterior_interior,
                "engine_number": c.engine_number,
                "engine_model": c.engine_model,
                "engine_type": c.engine_type,
                "engine_option": c.engine_option,
                "created_at": c.created_at,
                "updated_at": c.updated_at
            }
            for c in cursor.fetchall()
        ]

        return {
            "requests": requests_list,
            "vin": vin_list,
            "chassis": chassis_list,
            "engine": engine_list,
            "cvic": cvic_list
        }

    finally:
        cursor.close()
        conn.close()



# ---------- MAIN API ----------
@app.post("/api/process-vehicle-document")
async def process_vehicle_document(
    file: UploadFile = File(...),
    with_ocr: bool = Form(False),
    pages: str = Form(""),
    request_id: str = Form(""),
    gpt_version: str = Form("")
):
    """
    User uploads file + params
    Internally:
      1. Authenticate with EY
      2. Call OCR API
      3. Return extracted data
    """
    try:
        params_list = ["Company Name","Frame Number", "Frame Model", "Frame Model Type", "Frame Model Option", "Frame Model Exterior Color", "Frame Model Exterior Interior", "Engine Number", "Engine Model", "Engine Type", "Engine Option"]
        # params_list = json.loads(params)
    except Exception:
        raise HTTPException(status_code=400, detail="params must be valid JSON list")

    # Step 1: Get token
    access_token = await get_access_token()

    # Step 2: Prepare OCR request
    headers = {
        "accesstoken": access_token,
        "apiaccesskey": EY_API_ACCESS_KEY
    }

    files = {
        "input_file": (file.filename, await file.read(), file.content_type)
    }

    form_data = {
        "params": json.dumps(params_list),
        "with_ocr": str(with_ocr).lower(),
        "pages": pages,
        "gpt-version": gpt_version
    }

    async with httpx.AsyncClient(
        timeout=120,
        verify=False 
    ) as client:
        response = await client.post(
            EY_OCR_URL,
            headers=headers,
            files=files,
            data=form_data
        )

    if response.status_code != 200:
        raise HTTPException(status_code=500, detail="EY OCR API failed")
    
    ocr_response = response.json()
    ocr_data = ocr_response.get("data", {})

    # 4️⃣ Save to DB
    conn = get_db()
    cursor = conn.cursor()

    try:
        # Insert request
        cursor.execute("""
            INSERT INTO dbo.ocr_request
            (request_id, file_name, document_type, status)
            VALUES (?, ?, ?, ?)
        """, request_id, file.filename, "CVIC", "SUCCESS")

        # Insert CVIC data
        cursor.execute("""
            INSERT INTO dbo.ocr_cvic (
                request_id,
                company_name,
                frame_number,
                frame_model,
                frame_model_type,
                frame_model_option,
                frame_model_exterior_color,
                frame_model_exterior_interior,
                engine_number,
                engine_model,
                engine_type,
                engine_option
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        request_id,
        ocr_data.get("Company Name"),
        ocr_data.get("Frame Number"),
        ocr_data.get("Frame Model"),
        ocr_data.get("Frame Model Type"),
        ocr_data.get("Frame Model Option"),
        ocr_data.get("Frame Model Exterior Color"),
        ocr_data.get("Frame Model Exterior Interior"),
        ocr_data.get("Engine Number"),
        ocr_data.get("Engine Model"),
        ocr_data.get("Engine Type"),
        ocr_data.get("Engine Option")
        )

        conn.commit()

    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))

    finally:
        cursor.close()
        conn.close()

    return response.json()



# ---------- MAIN API ----------
@app.post("/api/process-chasis")
async def process_chasis_document(
    file: UploadFile = File(...),
    with_ocr: bool = Form(False),
    pages: str = Form(""),
    request_id: str = Form(""),
    gpt_version: str = Form("")
):
    """
    User uploads file + params
    Internally:
      1. Authenticate with EY
      2. Call OCR API
      3. Return extracted data
    """
    try:
        params_list = ["Chassis Number"]
    except Exception:
        import traceback 
        traceback.print_exc()
        raise HTTPException(status_code=400, detail="params must be valid JSON list")

    # Step 1: Get token
    access_token = await get_access_token()

    # Step 2: Prepare OCR request
    headers = {
        "accesstoken": access_token,
        "apiaccesskey": EY_API_ACCESS_KEY
    }

    files = {
        "input_file": (file.filename, await file.read(), file.content_type)
    }

    form_data = {
        "params": json.dumps(params_list),
        "with_ocr": str(with_ocr).lower(),
        "gpt-version": gpt_version
    }

    async with httpx.AsyncClient(
        timeout=120,
        verify=False 
    ) as client:
        response = await client.post(
            EY_OCR_URL,
            headers=headers,
            files=files,
            data=form_data
        )

    result = response.json()
    data = result.get("data", {})
    insert_chasis_data(request_id, data)

    if response.status_code != 200:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="EY OCR API failed")

    return response.json()

# ---------- MAIN API ----------
@app.post("/api/process-vin")
async def process_vin_document(
    file: UploadFile = File(...),
    with_ocr: bool = Form(False),
    pages: str = Form(""),
    request_id: str = Form(""),
    gpt_version: str = Form("")
):
    try:
        """
        User uploads file + params
        Internally:
        1. Authenticate with EY
        2. Call OCR API
        3. Return extracted data
        """
        try:
            params_list = ["Company","VIN Number","Model Number","Type","Color","Engine Number"]
            # params_list = json.loads(params)
        except Exception:
            raise HTTPException(status_code=400, detail="params must be valid JSON list")

        access_token = await get_access_token()
        

        headers = {
            "accesstoken": access_token,
            "apiaccesskey": EY_API_ACCESS_KEY
        }

        files = {
            "input_file": (file.filename, await file.read(), file.content_type)
        }

        form_data = {
            "params": json.dumps(params_list),
            "with_ocr": str(with_ocr).lower(),
            "gpt-version": gpt_version
        }

        async with httpx.AsyncClient(
            timeout=120,
            verify=False 
        ) as client:
            response = await client.post(
                EY_OCR_URL,
                headers=headers,
                files=files,
                data=form_data
            )

        if response.status_code != 200:
            raise HTTPException(status_code=500, detail="EY OCR API failed")
        
        result = response.json()
        data = result.get("data", {})
        insert_vin_data(request_id, data)

        return response.json()
    except Exception as e:
        raise e


def insert_vin_data(request_id: str, data: dict):
    conn = get_db()
    cursor = conn.cursor()

    query = """
    INSERT INTO dbo.ocr_vin (
        request_id,
        company,
        vin_number,
        model_number,
        type,
        color,
        engine_number
    )
    VALUES (?, ?, ?, ?, ?, ?, ?)
    """

    cursor.execute(
        query,
        request_id,
        data.get("Company"),
        data.get("VIN Number"),
        data.get("Model Number"),
        data.get("Type"),
        data.get("Color"),
        data.get("Engine Number")
    )

    conn.commit()
    cursor.close()
    conn.close()


@app.post("/api/process-engine")
async def process_vin_document(
    file: UploadFile = File(...),
    with_ocr: bool = Form(False),
    pages: str = Form(""),
    request_id: str = Form(""),
    gpt_version: str = Form("")
):
    try:
        """
        User uploads file + params
        Internally:
        1. Authenticate with EY
        2. Call OCR API
        3. Return extracted data
        """
        try:
            params_list = ["Engine Number"]
        except Exception:
            raise HTTPException(status_code=400, detail="params must be valid JSON list")

        access_token = await get_access_token()
        

        headers = {
            "accesstoken": access_token,
            "apiaccesskey": EY_API_ACCESS_KEY
        }

        files = {
            "input_file": (file.filename, await file.read(), file.content_type)
        }

        form_data = {
            "params": json.dumps(params_list),
            "with_ocr": str(with_ocr).lower(),
            "gpt-version": gpt_version
        }

        async with httpx.AsyncClient(
            timeout=120,
            verify=False 
        ) as client:
            response = await client.post(
                EY_OCR_URL,
                headers=headers,
                files=files,
                data=form_data
            )

        if response.status_code != 200:
            raise HTTPException(status_code=500, detail="EY OCR API failed")
        
        result = response.json()
        data = result.get("data", {})
        insert_engine_data(request_id, data)

        return response.json()
    except Exception as e:
        raise e


def insert_chasis_data(request_id: str, data: dict):
    conn = get_db()
    cursor = conn.cursor()

    query = """
    INSERT INTO dbo.ocr_chassis (
        request_id,
        chassis_number
    )
    VALUES (?, ?)
    """

    cursor.execute(
        query,
        request_id,
        data.get("Chassis Number")
    )

    conn.commit()
    cursor.close()
    conn.close()


def insert_engine_data(request_id: str, data: dict):
    conn = get_db()
    cursor = conn.cursor()

    query = """
    INSERT INTO dbo.ocr_engine (
        request_id,
        engine_number
    )
    VALUES (?, ?)
    """

    cursor.execute(
        query,
        request_id,
        data.get("Engine Number")
    )

    conn.commit()
    cursor.close()
    conn.close()



import os
import re
import io
import json
import threading
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import JSONResponse
from PIL import Image
import pytesseract
import httpx
from openai import OpenAI

client = OpenAI(
    base_url="https://router.huggingface.co/v1",
    api_key=os.getenv("HF_TOKEN"),
    http_client=httpx.Client(
        verify=False,
        timeout=60,
        follow_redirects=True
    )
)

active_models = []
active_models_lock = threading.Lock()

def llm_init(model_name):
    with active_models_lock:
        active_models.clear()
        active_models.append({
            "model": model_name,
            "api_key": os.getenv("HF_TOKEN")
        })
    return active_models

def extract_json_from_text(text):
    if not text or not text.strip():
        return None
    try:
        match = re.search(r'(\{.*\}|\[.*\])', text, re.DOTALL)
        if match:
            return json.loads(match.group(1))
    except Exception:
        return None
    return None

# -----------------------------
# LLM Extraction Function
# -----------------------------
def gorq_ai(user_input, data, file_name):
    model_name = "Qwen/Qwen3-VL-30B-A3B-Instruct:novita"

    if not active_models:
        llm_init(model_name)

    for model_entry in active_models:
        try:
            prompt = f"""
You are an advanced data extraction AI. Your task is to extract vehicle numbers from OCR text.

OCR Text:
{data}

Instruction:
Extract the vehicle number(s) only. Return as a JSON object with key "vehicle_number". 
If multiple numbers, return as a list. Use null if nothing is found.

File name: {file_name}
"""
            completion = client.chat.completions.create(
                model=model_name,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.0,
            )

            content = completion.choices[0].message.content
            return extract_json_from_text(content)

        except Exception as e:
            print("[ERROR] HF LLM Generation Failed:", e)
            return None
        
pytesseract.pytesseract.tesseract_cmd = TESSERACT_PATH

@app.post("/api/extract_vehicle_number")
async def extract_vehicle_number(file: UploadFile = File(...)):
    """
    Accepts an image file, extracts OCR text, sends it to LLM for processing,
    and returns only the vehicle number from the extracted data.
    """
    try:
        # Read uploaded image
        image_bytes = await file.read()
        image = Image.open(io.BytesIO(image_bytes))

        # OCR using pytesseract
        ocr_text = pytesseract.image_to_string(image)

        # Call LLM to extract vehicle number
        extracted_json = gorq_ai(
            user_input="Extract vehicle number",
            data=ocr_text,
            file_name=file.filename
        )

        if not extracted_json:
            raise HTTPException(status_code=400, detail="No data extracted from image.")

        # Get vehicle number
        vehicle_number = extracted_json.get("vehicle_number")
        if not vehicle_number:
            raise HTTPException(status_code=404, detail="Vehicle number not found.")

        return JSONResponse({"vehicle_number": vehicle_number})

    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"detail": f"Error processing image: {str(e)}"}
        )

# --------------------------------------------------
# AUTH MIDDLEWARE
# --------------------------------------------------
from fastapi import Request
from fastapi.responses import RedirectResponse
import logging

logger = logging.getLogger("uvicorn.error")

@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    try:
        open_paths = (
            "/login",
            "/me",
            "/signup",
            "/send-otp",
            "/verify-otp",
            "/static",
            "/favicon.ico",
            # "/dashboard",  # note: single entry covers /dashboard and /dashboard/...
        )

        path = request.url.path
        logger.info(f"[Middleware] Incoming request path: {path}")

        # Check if the path is allowed without auth
        if path == "/" or any(path.startswith(p) for p in open_paths):
            logger.info(f"[Middleware] Path '{path}' is open. Proceeding without auth.")
            return await call_next(request)

        token = request.cookies.get("session_token_verify")
        if not token:
            logger.warning(f"[Middleware] No session token found for path '{path}'. Redirecting to '/'.")
            return RedirectResponse("/")

        try:
            user_id  = verify_session(token)
            logger.info(f"[Middleware] Session token verified for path '{path}' : {user_id}")
        except Exception as e:
            import traceback
            traceback.print_exc()
            logger.warning(f"[Middleware] Session token verification failed for path '{path}': {e}")
            return RedirectResponse("/")

        return await call_next(request)
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise e
