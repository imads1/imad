import os
import json
import ast
import requests
import time
import ssl
import random
import socket
import threading
import base64
import struct
import re
import urllib3
from flask import Flask, request, jsonify
from Crypto.Util.Padding import pad, unpad
from Crypto.Cipher import AES
from protobuf_decoder.protobuf_decoder import Parser
import asyncio
import login_engine

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

app = Flask(__name__)

xK, xV = b'Yg&tc%DEuh6%Zc^8', b'6oyZDr22E3ychjM%'
HEARTBEAT_INTERVAL = 8.0
KEEPALIVE_PACKET = bytes.fromhex("0215")

GENERATOR_API_URL = os.environ.get("GENERATOR_API_URL", "http://93.113.180.248:7783/api/accounts")
GENERATOR_REGION = "ME"
ACCOUNTS_PER_CYCLE = 80
CYCLE_INTERVAL = 5 * 60 * 60
RETRY_DELAY = 5 * 60
EMPTY_RETRY_DELAY = 60
ROTATE_INTERVAL = 60
ACCOUNTS_FILE = "accounts.json"
SPM_FILE = "spm.json"
STATUS_FILE = "status.json"
STATUS_CLEAR_INTERVAL = 6 * 60 * 60
WATCH_INTERVAL = 2
TEAM_CYCLE = 60

STATUS_TIMEOUT = 5.0    


active_accounts = []     

targets = {}            

stopped_uids = set()
rotation_offset = 0
state_lock = threading.Lock()
burn_lock = threading.Lock()


def EnV_VaRiAnT(n):
	d = []
	while True:
		b = n & 0x7F
		n >>= 7
		if n:
			b |= 0x80
		d.append(b)
		if not n:
			break
	return bytes(d)


def ProToBuF(Fields):
	p = bytearray()
	for f, v in Fields.items():
		if isinstance(v, bool):
			p.extend(EnV_VaRiAnT((f << 3) | 0))
			p.extend(EnV_VaRiAnT(1 if v else 0))
		elif isinstance(v, int):
			p.extend(EnV_VaRiAnT((f << 3) | 0))
			p.extend(EnV_VaRiAnT(v))
		elif isinstance(v, str):
			d = v.encode()
			p.extend(EnV_VaRiAnT((f << 3) | 2))
			p.extend(EnV_VaRiAnT(len(d)))
			p.extend(d)
		elif isinstance(v, (bytes, bytearray)):
			d = bytes(v)
			p.extend(EnV_VaRiAnT((f << 3) | 2))
			p.extend(EnV_VaRiAnT(len(d)))
			p.extend(d)
	return bytes(p)


def Read_VaRiAnT(data, pos):
	result = 0
	shift = 0
	while pos < len(data):
		b = data[pos]
		pos += 1
		result |= (b & 0x7F) << shift
		if not (b & 0x80):
			break
		shift += 7
	return result, pos


def Parse_ProToBuF(data):
	fields = {}
	pos = 0
	n = len(data)
	while pos < n:
		try:
			key, pos = Read_VaRiAnT(data, pos)
		except:
			break
		fn = key >> 3
		wt = key & 0x07
		try:
			if wt == 0:
				val, pos = Read_VaRiAnT(data, pos)
			elif wt == 2:
				ln, pos = Read_VaRiAnT(data, pos)
				val = data[pos:pos + ln]
				pos += ln
			elif wt == 5:
				val = data[pos:pos + 4]
				pos += 4
			elif wt == 1:
				val = data[pos:pos + 8]
				pos += 8
			else:
				break
		except:
			break
		fields.setdefault(fn, []).append(val)
	return fields


def Ua():
	return random.choice([
		'4.0.18P6', '4.0.19P7', '4.0.20P1', '4.1.0P3', '4.1.5P2', '4.2.1P8',
		'4.2.3P1', '5.0.1B2', '5.0.2P4', '5.1.0P1', '5.2.0B1', '5.2.5P3',
		'5.3.0B1', '5.3.2P2', '5.4.0P1', '5.4.3B2', '5.5.0P1', '5.5.2P3'
	])


def EnC_PacKeT(HeX, K, V):
	return AES.new(K, AES.MODE_CBC, V).encrypt(pad(bytes.fromhex(HeX), 16)).hex()


def DEc_PacKeT(HeX, K, V):
	return unpad(AES.new(K, AES.MODE_CBC, V).decrypt(bytes.fromhex(HeX)), 16).hex()


def EnC_Vr(N):
	H = []
	while True:
		BesTo = N & 0x7F
		N >>= 7
		if N:
			BesTo |= 0x80
		H.append(BesTo)
		if not N:
			break
	return bytes(H)


def CrEaTe_VarianT(field_number, value):
	field_header = (field_number << 3) | 0
	return EnC_Vr(field_header) + EnC_Vr(value)


def CrEaTe_LenGTh(field_number, value):
	field_header = (field_number << 3) | 2
	encoded_value = value.encode() if isinstance(value, str) else value
	return EnC_Vr(field_header) + EnC_Vr(len(encoded_value)) + encoded_value


def CrEaTe_ProTo(fields):
	packet = bytearray()
	for field, value in fields.items():
		if isinstance(value, dict):
			nested_packet = CrEaTe_ProTo(value)
			packet.extend(CrEaTe_LenGTh(field, nested_packet))
		elif isinstance(value, int):
			packet.extend(CrEaTe_VarianT(field, value))
		elif isinstance(value, str) or isinstance(value, bytes):
			packet.extend(CrEaTe_LenGTh(field, value))
	return packet


def DecodE_HeX(H):
	R = hex(H)
	F = str(R)[2:]
	if len(F) == 1:
		return "0" + F
	return F


def Get_Region_Opcode(region="me"):
	r = str(region or "me").lower()
	if r == "ind":
		return "0514"
	if r == "bd":
		return "0519"
	return "0515"


def GeneRaTePk(Pk, N, K, V):
	PkEnc = EnC_PacKeT(Pk, K, V)
	_ = DecodE_HeX(int(len(PkEnc) // 2))
	if len(_) == 2:
		HeadEr = N + "000000"
	elif len(_) == 3:
		HeadEr = N + "00000"
	elif len(_) == 4:
		HeadEr = N + "0000"
	elif len(_) == 5:
		HeadEr = N + "000"
	else:
		HeadEr = N + "00000"
	return bytes.fromhex(HeadEr + _ + PkEnc)


def Build_Create_Squad_Packet(K, V, region="me"):

	fields = {
		1: 1,
		2: {
			2: '011d',
			3: 1,
			4: 3,
			5: 'ar',
			8: {
				1: 'IDC4',
				2: 145,
				3: 'ME'
			},
			9: 1,
			10: '01030407090a0b12191a201d2729',
			11: 1,
			13: 1,
			14: {
				1: {
					6: 56
				},
				2: 731,
				3: '745d59541601024c01015f02020d0905030304570608570d57060d53540402025f5707545301060613050645775945454c18021c051e1a0306491a4760785c53477d735a53486073421b5d5841075642426f5c63610914084e1f005e721f6001467e0c51634263771f5f554642434556660104040f13050445636e74634379505365047256665e405459657766510f615a5250420d11084858416a0d7a470c720065655c5f5a0370584559584a457f43675f460c16024e477a4258430c6050417a45545c47786456597a7a7163545907714109160849667377607d0b4a07657c5c45045f5d784f5b5665096464065875620411050d4d7f7444766661406a6205545d5b5f74507e0b0b535c67580877607d0a1a0148761e795678487f7871465874697177534971666d5a7574677075550d17034503781a675e60787f4d406d7a625d57797d441b47057b026d1a685a0d1102044b0d60040d706067756547767d66777b7f46007346667e43065e5c780813074c5606764057727546596364037054674d590161467f73416209077108',
				4: 'w]ZP',
				6: 11,
				7: '140b7d71715b751011',
				8: '1.126.8',
				9: 3,
				10: 2,
				11: '0362625351363559382b505637416456324b796f566c6364724541566d46795954394b384445494d7a4b646d4b4231562f2b5a727577754a307847426c36712b38683863796b56447967524f4e3676493259347a646974684371364b73464d33724e534a4c4274594f3256565a5465786235484c324c39544a7652514c55374a525663696154544d46776e594e4b4c35353150336cX1475150635668615a77396251674b4d30395a4b6a2f4d675a38656d66757a6e4b356f5a6734367841626a7761363273366235636469637867386a6d4e4944594c383638686e756c3044316a4e445636444a4a69614758456154782b5450696c6f69476f58333638497234563266697a63783934436f5562735039765855683438356a626233356a717a5577504365554c55776374534574456d68426c3957453943524873422b76504a39704863323479517a70446c74644779536f6a6a4f573166433343413733374e617255546d734a70355431686b35635853307134557a6f7a6b75684b6d42423067354f4563634b627a68506c585943712f666a59767531624174504d766437486f4e6e39696e53767679796c6156386e315837636b7978384575626b5868414734565069425961556a75667a2b75675a474164356872324c3156615434613143485745702f6b446142364849434b756f705770706c703151373265463252744f62544957487775305a6753474659514266396f6e48744e7a5035336e72457072366f6c5349455354393839414f494858313471384d4a5763546d514267486d6c3456454c617354426d6f2b36764149525752783664617256692f345147566f4c785944593359477a366e513d3d'
			},
			19: 329,
			21: '374f5219',
			24: {
				1: 21
			}
		}
	}
	return GeneRaTePk(CrEaTe_ProTo(fields).hex(), Get_Region_Opcode(region), K, V)


def Build_Send_Invite_Packet(target_uid, K, V, region="me"):

	fields = {
		1: 2,
		2: {
			1: int(target_uid),
			2: 'ME',
			4: 1
		}
	}
	return GeneRaTePk(CrEaTe_ProTo(fields).hex(), Get_Region_Opcode(region), K, V)


def SendSq(bot_uid, uid, K, V):
	Vals = [1048576, 32768, 2048, 64, 11233, 262144]
	r = random.choice(Vals)
	fields = {
		1: 33,
		2: {
			1: int(uid), 2: "ME", 3: 1, 4: 1, 6: "yyt", 7: 330, 8: 1000, 9: 100,
			10: "DZ", 12: 1, 13: int(uid), 16: 1,
			17: {2: 159, 4: "y[WW", 6: 11, 8: "1.132.9", 9: 3, 10: 1},
			18: 306, 19: 18, 24: 902027027, 26: {},
			27: {1: 11, 2: int(bot_uid), 3: 1000}, 28: {},
			31: {1: 1, 2: r}, 32: r,
			34: {1: int(bot_uid), 2: 8, 3: "\u0010\u0015\b\n\u000b\u0013\f\u000f\u0011\u0004\u0007\u0002\u0003\r\u000e\u0012\u0001\u0005\u0006"}
		}
	}
	return GeneRaTePk(CrEaTe_ProTo(fields).hex(), '0515', K, V)


def PyL(access_token, open_id):
	P = {}
	P[3] = time.strftime("%Y-%m-%d %H:%M:%S"); P[4] = "free fire"; P[5] = 1; P[7] = "1.132.9"
	P[8] = "Android OS 14 / API-34 (UP1A.231005.007/V816.0.15.0.UNQMIXM)"
	P[9] = "Handheld"; P[10] = "Grameenphone"; P[11] = "CarrierDataNetwork"
	P[12] = 1666; P[13] = 750; P[14] = "352"; P[15] = "ARM64 FP ASIMD AES | 2400 | 8"
	P[16] = 5563; P[17] = "Mali-G57 MC2"
	P[18] = "OpenGL ES 3.2 v1.r32p1-01eac0.0a0b917d9265b4c01be9925306306139"
	P[19] = "Google|9cc73f7a-91f6-40f6-87ec-5b67e597eb8c"; P[20] = "59.152.5.188"
	P[21] = "en"; P[22] = open_id; P[23] = "8"; P[24] = "Handheld"
	P[25] = "Xiaomi 2312DRAABI"; P[26] = "BD"; P[29] = access_token; P[30] = 1
	P[41] = "Grameenphone"; P[42] = "Cellular"
	P[57] = "7428b253defc164018c604a1ebbfebdf"
	P[60] = 109685; P[61] = 58294; P[62] = 797; P[63] = 18000; P[64] = 58818; P[65] = 109685
	P[66] = 58818; P[67] = 109685; P[73] = 2
	P[74] = "/data/app/~~cqQgpdMykLQEM3odipXatw==/com.dts.freefireth-G6e5yOt1dtuXG5Ambhj18g==/lib/arm64"
	P[76] = 1
	P[77] = "b8e0cd5e295eee42f5860d3c86e483dd|/data/app/~~cqQgpdMykLQEM3odipXatw==/com.dts.freefireth-G6e5yOt1dtuXG5Ambhj18g==/base.apk"
	P[78] = 3; P[79] = 2; P[81] = "64"; P[83] = "2019121229"; P[85] = 3; P[86] = "OpenGLES2"
	P[87] = 4095; P[88] = 8
	P[89] = b"FwQVTgUPX1UaUllDDwcWCRBpWAUOUgsvA1snWlBaO1kFYg=="
	P[90] = "Dhaka"; P[91] = "C"; P[92] = 8043; P[93] = "android"
	P[94] = "KqsHT4XbSZhqerDNUhjbS3DxG/4+I62zQU2tZFJN91kBUICAlZ5yujshLKvjlk/KiShfKfis8EeB1PMhFHIodWPncZC4fCHYF3TcTwNj95aWY/S3"
	P[95] = 111207; P[96] = '{"cur_rate":[60,90,120],"support_etc2":false}'
	P[97] = 1; P[98] = 1; P[99] = "4"; P[100] = "4"; P[102] = "GQ]        e"; P[103] = 1
	P[104] = 45174; P[105] = 1
	P[106] = "https://dl-bs.ggpolarbear.com/live/ABHotUpdates/|https://core-bs.ggpolarbear.com/live/ABHotUpdates/|a4332cb1c1a84e51dd77441e4856ed5a"
	P[107] = "1.9393e7b8e53e8aeb"
	return AES.new(xK, AES.MODE_CBC, xV).encrypt(pad(ProToBuF(P), 16))


def build_online_auth(uid, jwt_str, ts, key, iv):
	enc = AES.new(key, AES.MODE_CBC, iv).encrypt(pad(jwt_str.encode("utf-8"), 16))
	header = (
		bytes([random.randint(101, 149)])
		+ b"\x15"
		+ int(uid).to_bytes(8, "big")
		+ int(ts).to_bytes(4, "big")
		+ b"\x00\x00\x00\x00"
		+ int(time.time()).to_bytes(4, "big")
		+ len(enc).to_bytes(4, "big")
	)
	return header + enc


def build_chat_auth(uid, jwt_str, ts, key, iv):
	enc = AES.new(key, AES.MODE_CBC, iv).encrypt(pad(jwt_str.encode("utf-8"), 16))
	return (
		bytes.fromhex("6d19")
		+ int(uid).to_bytes(8, "big")
		+ int(ts).to_bytes(4, "big")
		+ len(enc).to_bytes(4, "big")
		+ enc
	)


def _TuneSock(s):
	s.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
	try:
		s.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, 30)
		s.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, 10)
		s.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, 3)
	except Exception:
		pass



PACKET_GAP = 0.9        

CREATE_EVERY = 10      

IDLE_SLEEP = 1.0        


def _drain(s):
	s.settimeout(0.5)
	for _ in range(20):
		try:
			data = s.recv(9999)
			if not data:
				return False
		except socket.timeout:
			return True
	return True


def _open_session(acc, host, port, mode):
	s = socket.create_connection((host, int(port)), timeout=15)
	s.settimeout(20)
	_TuneSock(s)
	builder = build_online_auth if mode == "online" else build_chat_auth
	s.sendall(builder(acc["uid"], acc["jwt"], acc["ts"], acc["key"], acc["iv"]))
	time.sleep(0.5)
	return s


def _find_target_for(acc_uid):
	for tuid, info in targets.items():
		if acc_uid in info["accounts"]:
			return tuid
	return None


def _still_assigned(acc_uid, target_uid):
	with state_lock:
		info = targets.get(target_uid)
		return info is not None and acc_uid in info["accounts"]


def _serve_status_requests(s, acc):
	with _status_lock:
		pending = _status_queue.pop(acc["uid"], [])
	for target, ev, holder in pending:
		try:
			_flush_socket(s)
			s.sendall(build_status_request(target, acc["key"], acc["iv"]))
			holder["reply"] = _wait_status_reply(s, STATUS_TIMEOUT)
		except OSError as e:
			holder["error"] = str(e)
			ev.set()
			raise
		ev.set()


def _heartbeat(s, acc):

	s.sendall(KEEPALIVE_PACKET)


def _squad_session(acc, host, port, stop_event):

	s = _open_session(acc, host, port, "online")
	with _status_lock:
		_online_alive.add(acc["uid"])
	key, iv = acc["key"], acc["iv"]
	region = acc.get("region", "me")
	create_pkt = Build_Create_Squad_Packet(key, iv, region=region)
	round_no = 0
	last_target = None
	last_beat = time.time()

	while not stop_event.is_set():
		_serve_status_requests(s, acc)
		if time.time() - last_beat >= HEARTBEAT_INTERVAL:
			_heartbeat(s, acc)
			last_beat = time.time()

		with state_lock:
			target_uid = _find_target_for(acc["uid"])

		if target_uid is None:
			last_target = None
			if not _drain(s):
				return
			time.sleep(IDLE_SLEEP)
			continue

		if target_uid != last_target:
			round_no = 0
			last_target = target_uid

		if round_no % CREATE_EVERY == 0:
			if not _still_assigned(acc["uid"], target_uid):
				continue
			s.sendall(create_pkt)
			time.sleep(PACKET_GAP)
			if not _drain(s):
				return

		if not _still_assigned(acc["uid"], target_uid):
			continue
		s.sendall(Build_Send_Invite_Packet(target_uid, key, iv, region=region))
		time.sleep(PACKET_GAP)
		if not _still_assigned(acc["uid"], target_uid):
			continue
		s.sendall(SendSq(acc["uid"], target_uid, key, iv))
		time.sleep(PACKET_GAP)
		with state_lock:
			if target_uid in targets:
				targets[target_uid]["sent"] += 1

		round_no += 1
		if not _drain(s):
			return


def _keepalive_session(acc, host, port, stop_event):
	s = _open_session(acc, host, port, "chat")
	with _status_lock:
		_chat_ready.add(acc["uid"])
	while not stop_event.is_set():
		if not _drain(s):
			return
		time.sleep(1)


def _wait_chat_ready(uid, stop_event, timeout):
	end = time.time() + timeout
	while time.time() < end and not stop_event.is_set():
		with _status_lock:
			if uid in _chat_ready:
				return True
		time.sleep(0.2)
	return False


def _report_conn_error(uid, role, err):
	key = (str(uid), role)
	msg = f"{type(err).__name__}: {err}"
	if _last_conn_err.get(key) != msg:
		_last_conn_err[key] = msg
		print(f"[conn] {uid} {role}: {msg}", flush=True)


def account_worker(acc, role, stop_event):
	while not stop_event.is_set():
		try:
			if role == "online":
				_wait_chat_ready(acc["uid"], stop_event, timeout=5.0)
				time.sleep(1)
				try:
					_squad_session(acc, acc["ip"], acc["port"], stop_event)
				finally:
					with _status_lock:
						_online_alive.discard(acc["uid"])
			else:
				try:
					_keepalive_session(acc, acc["ip2"], acc["port2"], stop_event)
				finally:
					with _status_lock:
						_chat_ready.discard(acc["uid"])
		except Exception as e:
			_report_conn_error(acc["uid"], role, e)
		time.sleep(1)


worker_stop = None
worker_threads = []


# 

def load_accounts_file():
	try:
		if not os.path.exists(ACCOUNTS_FILE):
			return []
		with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
			raw = f.read()
		try:
			data = ast.literal_eval(raw)
		except Exception:
			data = json.loads(raw)
		if isinstance(data, dict):
			data = list(data.items())
		if not isinstance(data, list):
			return []
		accounts, seen = [], set()
		for item in data:
			if isinstance(item, dict):
				uid, pw = item.get("uid"), item.get("password")
			elif isinstance(item, (list, tuple)) and len(item) >= 2:
				uid, pw = item[0], item[1]
			else:
				continue
			uid, pw = str(uid or "").strip(), str(pw or "").strip()
			if uid and pw and uid not in seen:
				seen.add(uid)
				accounts.append((uid, pw))
		return accounts
	except Exception as e:
		print(f"[!] خطأ في قراءة {ACCOUNTS_FILE}: {e}")
		return []


def save_accounts(accounts):
	try:
		with open(ACCOUNTS_FILE, "w", encoding="utf-8") as f:
			f.write("[\n")
			f.write(",\n".join(f"    ({u!r}, {p!r})" for u, p in accounts))
			f.write("\n]\n")
		print(f"[*] تم حفظ {len(accounts)} حساب في {ACCOUNTS_FILE}")
	except Exception as e:
		print(f"[!] خطأ حفظ الحسابات: {e}")


def write_spm_file(data):
	try:
		with open(SPM_FILE, "w", encoding="utf-8") as f:
			json.dump(data, f, indent=4, ensure_ascii=False)
	except Exception as e:
		print(f"[!] خطأ في حفظ {SPM_FILE}: {e}")


# 

def fetch_accounts_from_generator(count=ACCOUNTS_PER_CYCLE):
	try:
		r = requests.get(
			GENERATOR_API_URL,
			params={"count": count, "region": GENERATOR_REGION},
			timeout=30,
			verify=False,
		)
		if r.status_code != 200:
			print(f"[!] مولّد الحسابات HTTP {r.status_code}")
			return []

		try:
			data = r.json()
		except ValueError:
			data = ast.literal_eval(r.text.strip())

		if isinstance(data, dict):
			for key in ("accounts", "data", "users", "list", "result", "items"):
				val = data.get(key)
				if isinstance(val, list):
					data = val
					break
				if isinstance(val, dict):
					data = list(val.items())
					break
			else:
				data = list(data.items())

		accounts, seen = [], set()
		if isinstance(data, list):
			for item in data:
				if isinstance(item, (list, tuple)) and len(item) >= 2:
					uid, pw = item[0], item[1]
				elif isinstance(item, dict):
					uid = item.get("uid") or item.get("id") or item.get("user")
					pw = item.get("password") or item.get("pass") or item.get("pwd")
				else:
					continue

				uid, pw = str(uid or "").strip(), str(pw or "").strip()
				
				if uid.isdigit() and pw and uid not in seen:
					seen.add(uid)
					accounts.append((uid, pw))

		accounts = accounts[:count]
		print(f"[*] المولّد أعاد {len(accounts)} حساب")
		return accounts
	except Exception as e:
		print(f"[!] خطأ في الاتصال بالمولّد: {e}")
		return []


# ================== تسجيل الدخول 

def login_account(uid, password):
	try:
		res = asyncio.run(login_engine.do_login(str(uid), str(password), region_pref=GENERATOR_REGION))
	except Exception as e:
		print(f"  [!] فشل تسجيل {uid}: {type(e).__name__}: {e}")
		return None

	if not res or not res.get("token") or not res.get("key") or not res.get("iv"):
		return None

	try:
		ip, port = str(res["online_ip"]), int(res["online_port"])
		ip2, port2 = str(res["chat_ip"]), int(res["chat_port"])
	except (KeyError, TypeError, ValueError):
		return None
	if port == 0 or port2 == 0 or ip == "0.0.0.0" or ip2 == "0.0.0.0":
		return None

	bot_uid_raw = str(res.get("bot_uid") or uid)
	bot_uid = int(bot_uid_raw) if bot_uid_raw.isdigit() else int(uid)
	name = str(res.get("account_name") or "Unknown")

	return {
		"uid": bot_uid,
		"region": str(res.get("region") or GENERATOR_REGION).lower(),
		"ip": ip, "port": port,
		"ip2": ip2, "port2": port2,
		"jwt": str(res["token"]),
		"ts": int(res.get("timestamp") or time.time()),
		"key": bytes(res["key"]),
		"iv": bytes(res["iv"]),
		"state": {"name": name, "uid": str(bot_uid), "sent": 0},
	}


def build_active_accounts(accounts):
	logged = []
	for uid, pw in accounts:
		acc = login_account(uid, pw)
		if acc:
			logged.append(acc)
			print(f"  [✓] تمت تهيئة الحساب: {acc['state']['name']} (UID: {acc['uid']})")
		else:
			print(f"  [✗] فشل تسجيل الحساب {uid}")
		time.sleep(random.uniform(0.3, 0.7))
	return logged



group_size = 0            

def _layout_targets(accounts):
	global group_size
	uids = list(targets)
	n = len(accounts)
	served = min(len(uids), n)

	for info in targets.values():
		info["group"] = None
		info["accounts"] = []

	if not served:
		group_size = 0
		return

	base, extra = divmod(n, served)
	group_size = base
	start = rotation_offset % len(uids) if len(uids) > n else 0
	order = uids[start:] + uids[:start]

	pos = 0
	for idx, uid in enumerate(order[:served]):
		size = base + (1 if idx < extra else 0)
		chunk = accounts[pos:pos + size]
		pos += size
		targets[uid]["group"] = idx
		targets[uid]["accounts"] = [a["uid"] for a in chunk]


def rotate_loop():

	global rotation_offset
	while True:
		time.sleep(ROTATE_INTERVAL)
		changed = False
		with state_lock:
			n = len(active_accounts)
			t = len(targets)
			if n and t > n:
				rotation_offset = (rotation_offset + n) % t
				_layout_targets(active_accounts)
				changed = True
		if changed:
			write_spm_state()


def stop_workers():

	global worker_stop, worker_threads
	if worker_stop is not None:
		worker_stop.set()
	worker_stop = None
	worker_threads = []

def start_workers(accounts):

	global worker_stop, worker_threads
	worker_stop = threading.Event()
	worker_threads = []
	for acc in accounts:
		for role in ("online", "chat"):
			t = threading.Thread(target=account_worker, args=(acc, role, worker_stop), daemon=True)
			t.start()
			worker_threads.append(t)

def switch_accounts(new_accounts):

	global active_accounts
	with state_lock:
		stop_workers()
		active_accounts = new_accounts
		_layout_targets(new_accounts)
		start_workers(new_accounts)

def _target_status(uid, info):
	return {
		"target_uid": uid,
		"group": info["group"],
		"accounts": len(info["accounts"]),
		"sent": info["sent"],
		"started_at": info["started_at"],
		"source": info.get("source", "manual"),
	}

def write_spm_state():
	with state_lock:
		data = {
			"group_size": group_size,
			"running": [_target_status(uid, info) for uid, info in targets.items()],
		}
	write_spm_file(data)

def burn_and_refresh_accounts():

	with burn_lock:
		print("[*] سحب حسابات جديدة من المولّد...")
		new_accounts = fetch_accounts_from_generator(ACCOUNTS_PER_CYCLE)
		if not new_accounts:
			print("[!] فشل السحب — الاحتفاظ بالحسابات الحالية")
			return False

		logged = build_active_accounts(new_accounts)
		if not logged:
			print("[!] لم ينجح تسجيل أي حساب — الاحتفاظ بالحالية")
			return False

		save_accounts(new_accounts)
		switch_accounts(logged)
		print(f"[✓] تم حرق الحسابات القديمة وتفعيل {len(logged)} حساب جديد")
		return True

def use_saved_accounts():
	"""احتياطي: يستعمل الحسابات المحفوظة في accounts.json إذا فشل المولّد"""
	with burn_lock:
		saved = load_accounts_file()
		if not saved:
			return False
		print(f"[*] استعمال {len(saved)} حساب محفوظ من {ACCOUNTS_FILE}")
		logged = build_active_accounts(saved)
		if not logged:
			return False
		switch_accounts(logged)
		return True

def bot_cycle_loop():

	while True:
		ok = burn_and_refresh_accounts()

		if ok:
			wait = CYCLE_INTERVAL
		else:
			if not active_accounts:
				use_saved_accounts()
			wait = RETRY_DELAY if active_accounts else EMPTY_RETRY_DELAY

		print(f"[*] الانتظار {wait // 60} دقيقة قبل الدورة التالية")
		time.sleep(wait)




watch_lock = threading.Lock()
watched = {}             
_status_lock = threading.Lock()
_status_queue = {}
_online_alive = set()
_chat_ready = set()
_last_conn_err = {}


def clear_status_loop():

	while True:
		with watch_lock:
			for uid in [u for u, info in watched.items() if info.get("source") == "auto"]:
				watched.pop(uid, None)
			for path in (STATUS_FILE, STATUS_FILE + ".tmp"):
				try:
					if os.path.exists(path):
						os.remove(path)
				except Exception as e:
					print(f"[!] خطأ في حذف {path}: {e}")
		print(f"[*] تم حذف {STATUS_FILE} ومحتواه")
		time.sleep(STATUS_CLEAR_INTERVAL)


def _fix_packet(parsed):
	out = {}
	for r in parsed:
		fd = {"wire_type": r.wire_type}
		if r.wire_type == "length_delimited":
			fd["data"] = _fix_packet(r.data.results)
		else:
			fd["data"] = r.data
		out[str(r.field)] = fd
	return out


def decode_packet(hex_data):

	try:
		return _fix_packet(Parser().parse(hex_data))
	except Exception as e:
		print(f"[!] فشل فك الباكت: {e}")
		return None


def _val(node, key):
	f = node.get(str(key)) if isinstance(node, dict) else None
	return f.get("data") if isinstance(f, dict) else None


def parse_player_status(hex_packet):

	try:
		parsed = decode_packet(hex_packet)
		if not parsed or not isinstance(parsed.get("5"), dict) or "data" not in parsed["5"]:
			return "OFFLINE"

		json_data = parsed["5"]["data"]
		inner = _val(json_data, 1)
		data = inner if isinstance(inner, dict) else json_data

		status = _val(data, 3)
		if status is None:
			return "OFFLINE"

		
		if status == 0 or status == 15:
			return "OFFLINE"

		
		if status == 1:
			return "SOLO"

		
		if status == 2:
			group_count = _val(data, 9)
			if group_count is None:
				group_count = 1
			countmax = _val(data, 10)
			countmax = countmax + 1 if countmax is not None else 4
			idleader = _val(data, 8)
			idleader = str(idleader) if idleader is not None else "—"
			return f"INSQUAD ({group_count}/{countmax})\nleader id : {idleader}"

		
		if status in (3, 5):
			return "INGAME"

		
		if status == 4:
			return "IN ROOM"

		
		if status in (6, 7):
			return "SOCIAL ISLAND"

		return "ONLINE"

	except Exception as e:
		print(f"Error inside parse_player_status: {e}")
		return "OFFLINE"


def build_status_request(target_uid, key, iv):
	enc = EnV_VaRiAnT(int(target_uid)).hex()
	n = len(enc) // 2
	body = f'080112{n + 4:02x}0a{n:02x}{enc}1005'
	return GeneRaTePk(body, '0f15', key, iv)


def _flush_socket(s):
	s.settimeout(0.05)
	try:
		for _ in range(200):
			if not s.recv(9999):
				raise ConnectionError("السيرفر أغلق الاتصال")
	except socket.timeout:
		pass


def _wait_status_reply(s, timeout):
	end = time.time() + timeout
	while True:
		remaining = end - time.time()
		if remaining <= 0:
			return None
		s.settimeout(remaining)
		try:
			data = s.recv(9999)
		except socket.timeout:
			return None
		if not data:
			raise ConnectionError("السيرفر أغلق الاتصال")
		hex_data = data.hex()
		if hex_data.startswith("0f00"):
			return hex_data[10:]


def query_player_status(uid):
	with state_lock:
		accounts_now = list(active_accounts)
	if not accounts_now:
		return False
	with _status_lock:
		alive = [a for a in accounts_now if a["uid"] in _online_alive]
	if not alive:
		return None
	acc = random.choice(alive)
	ev = threading.Event()
	holder = {}
	entry = (str(uid), ev, holder)
	with _status_lock:
		_status_queue.setdefault(acc["uid"], []).append(entry)
	if not ev.wait(STATUS_TIMEOUT + 3.0):
		with _status_lock:
			q = _status_queue.get(acc["uid"], [])
			if entry in q:
				q.remove(entry)
		return None
	if holder.get("reply") is None:
		return None
	return parse_player_status(holder["reply"])


def extract_leader(status_text):
	if not status_text or not status_text.startswith("INSQUAD"):
		return None
	m = re.search(r"leader id : (\d+)", status_text)
	return m.group(1) if m else None


def _spm_file_entries():
	try:
		with open(SPM_FILE, "r", encoding="utf-8") as f:
			data = json.load(f)
	except Exception:
		return {}
	items = []
	if isinstance(data, dict):
		for key in ("running", "targets", "uids", "list"):
			val = data.get(key)
			if isinstance(val, list):
				items.extend(val)
	elif isinstance(data, list):
		items = data
	entries = {}
	for item in items:
		source = "manual"
		if isinstance(item, dict):
			source = item.get("source") or "manual"
			item = item.get("target_uid") or item.get("uid") or item.get("id")
		uid = str(item or "").strip()
		if uid.isdigit() and uid not in entries:
			entries[uid] = "auto" if source == "auto" else "manual"
	return entries


def _spm_file_uids():
	return list(_spm_file_entries())


def _in_spm_file(uid):
	return str(uid) in _spm_file_uids()


def add_leader_target(leader_uid):
	global rotation_offset
	with state_lock:
		if leader_uid in targets or leader_uid in stopped_uids or _in_spm_file(leader_uid):
			return False
		targets[leader_uid] = {
			"source": "auto",
			"started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
			"auto_expires_at": time.time() + 60,
			"sent": 0,
			"group": None,
			"accounts": [],
		}
		rotation_offset = len(targets) - 1
		_layout_targets(active_accounts)
	write_spm_state()
	print(f"[watch] تمت إضافة القائد {leader_uid} إلى {SPM_FILE}")
	return True


def remove_leader_target(leader_uid):
	with state_lock:
		info = targets.get(leader_uid)
		if info is None or info.get("source") != "auto":
			return False
		targets.pop(leader_uid)
		_layout_targets(active_accounts)
	write_spm_state()
	with watch_lock:
		if watched.get(leader_uid, {}).get("source") == "auto":
			watched.pop(leader_uid, None)
	return True


def _set_watch_result(uid, status, leader):
	with watch_lock:
		if uid not in watched:
			return
		watched[uid].update({
			"status": status,
			"leader": leader,
			"checked_at": time.strftime("%Y-%m-%d %H:%M:%S"),
		})


def _track_team(uid, leader):
	team = leader if leader and leader != uid else None
	with watch_lock:
		info = watched.get(uid)
		if info is None or info.get("team") == team:
			return
		prev = info.get("team")
		info["team"] = team
		info["cycle_start"] = time.time() if team else None
	if prev:
		remove_leader_target(prev)
	if team:
		add_leader_target(team)


def _end_expired_cycles():
	"""Remove every automatically-added spam target after 60 seconds.

	The timer belongs to the target itself, not to squad membership. Therefore
	an ID is removed even when the player remains in the same squad.
	"""
	now = time.time()
	with state_lock:
		expired = [
			uid for uid, info in targets.items()
			if info.get("source") == "auto"
			and info.get("auto_expires_at") is not None
			and now >= info["auto_expires_at"]
		]
	for uid in expired:
		if remove_leader_target(uid):
			# منع إعادة إضافته تلقائياً إذا بقي اللاعب في نفس السكواد.
			with state_lock:
				stopped_uids.add(uid)
			print(f"[watch] انتهت مهلة 60 ثانية؛ تم حذف الآيدي التلقائي {uid} من السبام و{SPM_FILE}")


def watch_loop():
	while True:
		started = time.time()
		with watch_lock:
			added = False
			for spm_uid, source in _spm_file_entries().items():
				if spm_uid not in watched:
					watched[spm_uid] = {
						"source": source,
						"added_at": time.strftime("%Y-%m-%d %H:%M:%S"),
						"status": "PENDING",
						"leader": None,
						"checked_at": None,
					}
					added = True
			uids = list(watched)

		for uid in uids:
			with watch_lock:
				if uid not in watched:
					continue
			try:
				status_text = query_player_status(uid)
			except Exception as e:
				print(f"[watch] خطأ في فحص {uid}: {e}")
				status_text = None

			if status_text is False:
				break

			if status_text is None:
				_set_watch_result(uid, "NO_REPLY", None)
				continue

			leader = extract_leader(status_text)
			_set_watch_result(uid, status_text, leader)
			_track_team(uid, leader)

		_end_expired_cycles()
		time.sleep(max(1.0, WATCH_INTERVAL - (time.time() - started)))


# --- إعداد مسارات الـ API ---

@app.route('/spam', methods=['GET'])
def api_spam():
	global rotation_offset
	target_uid = (request.args.get('uid') or "").strip()

	if not target_uid:
		return jsonify({"status": "error", "message": "الرجاء تمرير الآيدي هكذا: /spam?uid=123456789"}), 400

	with state_lock:
		if target_uid in targets:
			return jsonify({
				"status": "error",
				"message": f"يوجد سبام نشط للآيدي {target_uid}"
			}), 409

		stopped_uids.discard(target_uid)
		targets[target_uid] = {
			"source": "manual",
			"started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
			"sent": 0,
			"group": None,
			"accounts": [],
		}
		rotation_offset = len(targets) - 1
		_layout_targets(active_accounts)
		info = targets[target_uid]
		count = len(info["accounts"])
		size = group_size
		running = list(targets)

	write_spm_state()

	if count:
		msg = f"تم بدء الإرسال للآيدي [{target_uid}] عبر {count} حساب."
	else:
		msg = f"تمت إضافة الآيدي [{target_uid}] ولا توجد حسابات نشطة حالياً."

	return jsonify({
		"status": "success",
		"message": msg,
		"target_uid": target_uid,
		"group": info["group"],
		"group_size": size,
		"running_targets": running
	})


@app.route('/stop', methods=['GET'])
def api_stop():
	target_uid = (request.args.get('uid') or "").strip()

	with state_lock:
		if target_uid:
			stopped = [target_uid] if targets.pop(target_uid, None) is not None else []
			stopped_uids.add(target_uid)
		else:
			stopped = list(targets)
			targets.clear()
			stopped_uids.update(stopped)
		_layout_targets(active_accounts)

	write_spm_state()

	with watch_lock:
		if target_uid:
			removed_watch = [target_uid] if watched.pop(target_uid, None) is not None else []
		else:
			removed_watch = [uid for uid, info in watched.items() if info.get("source") == "auto"]
			for uid in removed_watch:
				watched.pop(uid, None)

	if not stopped and not removed_watch:
		msg = f"لا يوجد سبام نشط للآيدي {target_uid}" if target_uid else "لا يوجد سبام نشط"
		return jsonify({"status": "error", "message": msg}), 404

	return jsonify({
		"status": "success",
		"message": "تم إيقاف السبام بنجاح.",
		"stopped_targets": stopped,
		"removed_from_watch": removed_watch
	})


@app.route('/status', methods=['GET'])
def api_status():
	with state_lock:
		running = [_target_status(uid, info) for uid, info in targets.items()]
		n_accounts = len(active_accounts)
		size = group_size
	return jsonify({
		"status": "running" if running else "idle",
		"running_targets": running,
		"active_accounts": n_accounts,
		"group_size": size,
		"cycle_hours": CYCLE_INTERVAL / 3600
	}), 200

@app.route('/refresh_accounts', methods=['GET'])
def api_refresh_accounts():
	threading.Thread(target=burn_and_refresh_accounts, daemon=True).start()
	return jsonify({
		"status": "started",
		"message": f"سيتم حرق الحسابات القديمة وسحب {ACCOUNTS_PER_CYCLE} جديدة في الخلفية"
	}), 200


@app.route('/watch', methods=['GET'])
def api_watch():
	uid = (request.args.get('uid') or "").strip()
	if not uid.isdigit():
		return jsonify({"status": "error", "message": "الرجاء تمرير الآيدي هكذا: /watch?uid=123456789"}), 400

	with watch_lock:
		if uid in watched:
			return jsonify({"status": "error", "message": f"الآيدي {uid} موجود في المراقبة"}), 409
		watched[uid] = {
			"source": "manual",
			"added_at": time.strftime("%Y-%m-%d %H:%M:%S"),
			"status": "PENDING",
			"leader": None,
			"checked_at": None,
		}
		total = len(watched)

	return jsonify({
		"status": "success",
		"message": f"تمت إضافة الآيدي [{uid}] للمراقبة كل {WATCH_INTERVAL} ثانية.",
		"watching": total
	}), 200


@app.route('/unwatch', methods=['GET'])
def api_unwatch():
	uid = (request.args.get('uid') or "").strip()
	with watch_lock:
		removed = watched.pop(uid, None) is not None

	if not removed:
		return jsonify({"status": "error", "message": f"الآيدي {uid} غير موجود في المراقبة"}), 404
	return jsonify({"status": "success", "message": f"تم إيقاف مراقبة الآيدي [{uid}]."}), 200

@app.route('/reset', methods=['GET'])
def api_reset():
    global active_accounts

    with state_lock:

        cleared_targets = list(targets.keys())


        targets.clear()


        for acc in active_accounts:
            acc["state"]["sent"] = 0


        _layout_targets(active_accounts)


        if active_accounts:
            stop_workers()
            start_workers(active_accounts)

        available_count = len(active_accounts)


    write_spm_state()

    return jsonify({
        "status": "success",
        "message": "تم إيقاف جميع عمليات السبام وحذف جميع الآيديهات وإتاحة الحسابات من جديد.",
        "cleared_targets": cleared_targets,
        "deleted_count": len(cleared_targets),
        "remaining_targets": 0,
        "available_accounts": available_count
    }), 200

@app.route('/player_status', methods=['GET'])
def api_player_status():
	uid = (request.args.get('uid') or "").strip()
	with watch_lock:
		if uid:
			if uid not in watched:
				return jsonify({"status": "error", "message": f"الآيدي {uid} غير موجود في المراقبة"}), 404
			return jsonify({"status": "success", "uid": uid, **watched[uid]}), 200
		return jsonify({"status": "success", "watched": dict(watched)}), 200


def load_spm_state():
	global rotation_offset
	entries = _spm_file_entries()
	with state_lock:
		for uid, source in entries.items():
			if uid in targets:
				continue
			targets[uid] = {
				"source": source,
				"started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
				"auto_expires_at": time.time() + 60 if source == "auto" else None,
				"sent": 0,
				"group": None,
				"accounts": [],
			}
		rotation_offset = 0
		_layout_targets(active_accounts)
	if entries:
		print(f"[*] تم استرجاع {len(entries)} آيدي من {SPM_FILE}")


if __name__ == "__main__":
	print("=" * 55)
	print(f"Spam API — تدوير تلقائي ({ACCOUNTS_PER_CYCLE} حساب / {CYCLE_INTERVAL // 3600} ساعات)")
	print("=" * 55)

	load_spm_state()

	threading.Thread(target=bot_cycle_loop, daemon=True).start()
	threading.Thread(target=rotate_loop, daemon=True).start()

	threading.Thread(target=clear_status_loop, daemon=True).start()
	threading.Thread(target=watch_loop, daemon=True).start()

	app.run(host="0.0.0.0", port=5220, debug=False, threaded=True)
