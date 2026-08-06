import os
import json
import requests
import pandas as pd
from datetime import datetime
from flask import Flask, render_template, request, jsonify, redirect, url_for, flash
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from flask_bcrypt import Bcrypt

app = Flask(__name__)

# --- CREDENTIAL LOADER ---
if os.path.exists("config.json"):
    with open("config.json", "r") as f:
        config_data = json.load(f)
else:
    config_data = {}

app.secret_key = os.getenv("SECRET_KEY", config_data.get("SECRET_KEY", "default-fallback-key"))

SID = os.getenv("SID", config_data.get("SID", ""))
TOKEN = os.getenv("TOKEN", config_data.get("TOKEN", ""))
NIID_USER = os.getenv("NIID_USER", config_data.get("NIID_USER", ""))
NIID_PASS = os.getenv("NIID_PASS", config_data.get("NIID_PASS", ""))

# Admin User Setup
ADMIN_USER = os.getenv("ADMIN_USER", config_data.get("ADMIN_USER", "admin"))
ADMIN_PASS = os.getenv("ADMIN_PASS", config_data.get("ADMIN_PASS", "admin123"))

# Setup Flask-Login and Bcrypt
bcrypt = Bcrypt(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message_category = "info"

# Hash admin password for comparison
ADMIN_HASH = bcrypt.generate_password_hash(ADMIN_PASS).decode('utf-8')

# Endpoints
NAICOM_URL = "https://portal.naicom.gov.ng/api/v1/cp/policy/new"
NIID_URL = "https://restapi.niid.org/NIIDRESTService/MarineInsurancePush"
NAICOM_QUERY_URL = "https://portal.naicom.gov.ng/api/v1/cp/policy/query"

# User Class for Login Manager
class User(UserMixin):
    def __init__(self, id):
        self.id = id

@login_manager.user_loader
def load_user(user_id):
    if user_id == ADMIN_USER:
        return User(ADMIN_USER)
    return None

# ---------------- MAPPING DICTIONARY ---------------- #
MAPS = {
    "CustomerCategory": {"individual": 1, "corporate": 2, "government": 3},
    "Currency": {"naira": 1, "usd": 2, "gbp": 3, "euro": 4, "dollar": 2},
    "MarinePolicyType": {"single transit": 1, "open cover": 2, "time policy": 3},
    "CoverType": {"clause a": 1, "clause b": 2, "clause c": 3, "all risks": 1},
    "PackingType": {"crates": 1, "bags": 2, "containers": 3, "loose": 4},
    "Coinsurance": {"no": 0, "none": 0, "sole": 0, "yes": 1, "shared": 1, "0": 0, "1": 1},
    "NatureOfCargo": {
        "general goods": 1, "general": 1, "goods": 1,
        "plant": 2, "machinery": 2, "equipment": 2,
        "fragile": 3, "glass": 3,
        "motor": 4, "vehicle": 4, "cars": 4,
        "raw": 5, "materials": 5
    }
}

# ---------------- HELPERS ---------------- #
def clean(val):
    if pd.isna(val) or val is None:
        return ""
    return str(val).strip()

def to_id(val, category, default=1):
    if pd.isna(val) or str(val).strip() == "":
        return default
    val_str = str(val).strip().lower()
    if category in MAPS and val_str in MAPS[category]:
        return MAPS[category][val_str]
    try:
        return int(float(val_str))
    except:
        return default

def format_date(val):
    if pd.isna(val) or str(val).strip() == "":
        return ""
    try:
        if isinstance(val, datetime):
            return val.strftime("%Y-%m-%d")
        return datetime.strptime(str(val).strip(), "%d/%m/%Y").strftime("%Y-%m-%d")
    except:
        return str(val)

# ---------------- AUTH ROUTES ---------------- #

@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("home"))

    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")

        if username == ADMIN_USER and bcrypt.check_password_hash(ADMIN_HASH, password):
            user = User(ADMIN_USER)
            login_user(user)
            return redirect(url_for("home"))
        else:
            flash("Invalid credentials, please try again.", "danger")

    return render_template("login.html")

@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))

# ---------------- PROTECTED APPLICATION ROUTES ---------------- #

@app.route("/")
@login_required
def home():
    return render_template("index.html")

@app.route("/process_gateway", methods=["POST"])
@login_required
def process_gateway():
    try:
        form = request.form

        # 1. NAICOM SUBMISSION
        naicom_payload = {
            "SID": SID, 
            "Token": TOKEN, 
            "Type": "Marine",
            "DataGroup": [
                {
                    "GroupName": "Basic Info", "GroupTag": 0,
                    "AttArray": [
                        {"Name": "TypeID", "Value": "41"},
                        {"Name": "CoverageStartDate", "Value": form.get("start_date")},
                        {"Name": "CoverageEndDate", "Value": form.get("end_date")},
                        {"Name": "PolicyInternalID", "Value": form.get("policy_internalid")},
                        {"Name": "PolicyDescription", "Value": "Marine Policy Submission"},
                        {"Name": "RecorderType", "Value": "Company"},
                        {"Name": "Recorder", "Value": "Great Nigeria Insurance PLC"},
                        {"Name": "RecorderID", "Value": "18"},
                    ],
                },
                {
                    "GroupName": "Detail Info", "GroupTag": 1,
                    "AttArray": [
                        {"Name": "OwnerName", "Value": form.get("owner_name")},
                        {"Name": "AddressLine", "Value": form.get("address")},
                        {"Name": "CityLGA", "Value": form.get("city")},
                        {"Name": "PostCode", "Value": form.get("postcode")},
                        {"Name": "State", "Value": form.get("state")},
                        {"Name": "Phone", "Value": form.get("phone")},
                        {"Name": "Email", "Value": form.get("email")},
                        {"Name": "CoverageType", "Value": "General"},
                        {"Name": "InsuredValue", "Value": form.get("insured_value")},
                        {"Name": "Premium", "Value": form.get("premium")},
                    ],
                },
                {
                    "GroupName": "Insured Info", "GroupTag": 2,
                    "AttArray": [
                        {"Name": "InsuredNo", "Value": "1"},
                        {"Name": "VessleName", "Value": "TBA"},
                        {"Name": "VessleRegNo", "Value": "TBA"},
                        {"Name": "VessleType", "Value": "Any Approved"},
                        {"Name": "VessleInsuredValue", "Value": "50000000"},
                        {"Name": "VessleBuildYear", "Value": "2000"},
                        {"Name": "VessleMakeModel", "Value": "TBA"},
                        {"Name": "VesslePurchaseYear", "Value": "1999"},
                        {"Name": "VesslePurchaseValue", "Value": "30000000"},
                    ],
                },
            ],
        }

        n_res = requests.post(NAICOM_URL, json=naicom_payload, timeout=60).json()

        if not n_res.get("IsSucceed"):
            return jsonify({"status": "Failed @ NAICOM", "errors": n_res.get("ErrMsgs")})

        naicom_uid = n_res.get("PolicyUniqueID")

        # 2. NIID PROCESSING
        file = request.files.get('niid_excel')
        if not file:
            return jsonify({"status": "Success @ NAICOM", "naicom_id": naicom_uid, "niid": "No Excel uploaded"})

        df = pd.read_excel(file)
        niid_results = []

        for index, row in df.iterrows():
            try:
                niid_payload = {
                    "Username": NIID_USER,
                    "Password": NIID_PASS,
                    "NiaNaicomID": naicom_uid,
                    "PolicyNo": clean(row.get('PolicyNo')),
                    "ClientName": clean(row.get('ClientName')),
                    "ClientAddress": clean(row.get('ClientAddress')),
                    "ClientEmail": clean(row.get('ClientEmail')),
                    "ClientMobile": clean(row.get('ClientMobile')),
                    "SumInsured": clean(row.get('SumInsured')),
                    "Premium": clean(row.get('Premium')),
                    "InceptionDate": format_date(row.get('InceptionDate')),
                    "CargoDescription": clean(row.get('CargoDescription')),
                    "NatureOfCargo": to_id(row.get('NatureOfCargo'), "NatureOfCargo", 1),
                    "PackingTypeId": to_id(row.get('PackingType'), "PackingType", 1),
                    "CargoCurrencyTypeId": to_id(row.get('Currency'), "Currency", 1), 
                    "CoverTypeId": to_id(row.get('CoverType'), "CoverType", 1),
                    "MarinePolicyTypeId": to_id(row.get('MarinePolicyType'), "MarinePolicyType", 1),
                    "CustomerCategoryId": to_id(row.get('ClientCategory'), "CustomerCategory", 2),
                    "SailingFrom": clean(row.get('SailingFrom')),
                    "SailingTo": clean(row.get('SailingTo')),
                    "VesselName": clean(row.get('VesselName')),
                    "InvoicedValue": clean(row.get('InvoicedValue')),
                    "BasicRate": clean(row.get('BasicRate')),
                    "WarAndStrikeRate": clean(row.get('WarAndStrikeRate')),
                    "TotalRate": clean(row.get('Percentage')),
                    "Coinsurance": to_id(row.get('Coinsurance'), "Coinsurance", 0),
                    "Conditions": clean(row.get('Conditions')),
                    "BankName": clean(row.get('BankName')),
                    "ProformaInvoice": clean(row.get('ProformaInvoice')),
                    "CertificateNo": clean(row.get('CertificateNo')),
                    "TIN": clean(row.get('TIN'))
                }

                r = requests.post(NIID_URL, json=niid_payload, timeout=30).json()
                niid_results.append({
                    "row": index + 1,
                    "policy": niid_payload["PolicyNo"],
                    "status": r.get("ResponseMessage", "No Response")
                })

            except Exception as row_err:
                niid_results.append({"row": index + 1, "status": f"Error: {str(row_err)}"})

        return jsonify({"status": "Completed", "naicom_id": naicom_uid, "niid_results": niid_results})

    except Exception as e:
        return jsonify({"error": str(e)})

@app.route("/query_policy", methods=["POST"])
@login_required
def query_policy():
    try:
        policy_uid = request.json.get("PolicyUniqueID") if request.is_json else request.form.get("PolicyUniqueID")
        
        if not policy_uid:
            return jsonify({"status": "Error", "message": "Missing PolicyUniqueID"}), 400
            
        query_payload = {
            "SID": SID,
            "Token": TOKEN,
            "PolicyUniqueID": str(policy_uid).strip()
        }
        
        headers = {
            'Content-Type': 'application/json',
            'Accept': 'application/json'
        }
        
        s = requests.Session()
        req = requests.Request('GET', NAICOM_QUERY_URL, json=query_payload, headers=headers)
        prepared_request = s.prepare_request(req)
        response = s.send(prepared_request, timeout=30, verify=False)
        
        try:
            res_data = response.json()
            if isinstance(res_data, str) and "JSON ERROR" in res_data:
                raise ValueError("Encountered internal JSON parse exception string.")
            return jsonify(res_data)
            
        except:
            fallback_req = requests.Request('GET', NAICOM_QUERY_URL, data=json.dumps(query_payload), headers=headers)
            prep_fallback = s.prepare_request(fallback_req)
            fallback_response = s.send(prep_fallback, timeout=30, verify=False)
            
            try:
                if isinstance(fallback_response.json(), str):
                    return jsonify(json.loads(fallback_response.json()))
                return jsonify(fallback_response.json())
            except:
                return jsonify({"status": "Raw Response", "data": fallback_response.text})
        
    except Exception as e:
        return jsonify({"status": "Error", "message": str(e)}), 500

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)
