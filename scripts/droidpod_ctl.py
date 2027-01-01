#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""droidpod_ctl.py — DroidPod 안드로이드 0토큰 ADB 제어 헬퍼 (2027-01-01)

설계 원칙
  - 실시간 영상/상시 스크린샷 대신 UI XML 트리에서 글자·리소스ID·중심좌표만 뽑아 JSON으로 본다.
  - 조작(tap/text/key)은 기본이 --dry-run 이고, 실제 실행은 --apply 를 붙여야 한다.
  - 결제·송금·발송·삭제·구매확정 같은 되돌리기 어려운 조작은 문구 검사로 차단한다.
  - 새 DB·데몬·타이머 없음. adb 클라이언트만 호출하는 단발 CLI.

사용 예
  droidpod_ctl.py status
  droidpod_ctl.py ui-json
  droidpod_ctl.py ui-json --from-file sample.xml     # 오프라인 샘플 XML 파싱 테스트
  droidpod_ctl.py connect 100.115.141.28:<포트>
  droidpod_ctl.py pair 100.115.141.28:<페어링포트> <6자리코드>
  droidpod_ctl.py tap 540 1200 [--apply]
  droidpod_ctl.py text "hello" [--apply]
  droidpod_ctl.py key BACK [--apply]
  droidpod_ctl.py shot out.png [--force]

폰 무선 디버깅이 닫혀 있을 때 (지우 님 폰에서 1단계)
  설정 → 휴대전화 정보 → 소프트웨어 정보 → 빌드번호 7번 탭으로 개발자 옵션을 켠 뒤,
  설정 → 개발자 옵션 → USB 디버깅 켜기 → 무선 디버깅 켜기.
  무선 디버깅 항목을 눌러 나오는 "IP 주소 및 포트"의 포트 숫자(예: 37421)를 알려 주면
    droidpod_ctl.py connect 100.115.141.28:<포트>
  처음 한 번 "페어링 코드로 기기 페어링"에 6자리 코드와 페어링 포트가 나오면
    droidpod_ctl.py pair 100.115.141.28:<페어링포트> <6자리코드>
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

DEFAULT_HOST = "100.115.141.28"
DEFAULT_PORT = 5555
REMOTE_DUMP = "/data/local/tmp/droidpod_ui.xml"
ADB = shutil.which("adb") or "adb"

# 되돌리기 어려운 조작 차단 문구 (부분 일치, 대소문자 무시)
DANGER_WORDS = [
    "송금", "이체", "결제", "구매", "확정", "주문", "삭제", "지우", "초기화",
    "전송", "발송", "보내", "로그아웃", "탈퇴", "비밀번호", "비번", "인증번호",
    "계좌", "출금", "입금", "충전", "환불", "취소", "구독", "해지", "신고",
    "pay", "send", "delete", "transfer", "buy", "order", "logout", "password",
    "uninstall", "format", "reset",
]

KEYCODES = {"BACK": 4, "HOME": 3, "ENTER": 66}

EXIT_OK = 0
EXIT_USAGE = 1
EXIT_NOT_CONNECTED = 2
EXIT_BLOCKED = 4
EXIT_IO = 5
EXIT_ADB_FAIL = 6


def _out(msg: str = "") -> None:
    print(msg)


def _err(msg: str = "") -> None:
    print(msg, file=sys.stderr)


def adb_run(args, timeout=20, binary=False):
    """Run adb. Returns (rc, stdout, stderr); stdout bytes when binary=True."""
    cmd = [ADB] + [str(a) for a in args]
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=timeout)
    except FileNotFoundError:
        return 127, (b"" if binary else ""), "adb 를 찾을 수 없습니다. (apt install android-tools-adb)"
    except subprocess.TimeoutExpired:
        return 124, (b"" if binary else ""), "adb 시간 초과 (%ss)" % timeout
    err = p.stderr.decode("utf-8", "replace")
    if binary:
        return p.returncode, p.stdout, err
    return p.returncode, p.stdout.decode("utf-8", "replace"), err


def list_devices():
    rc, out, err = adb_run(["devices", "-l"], timeout=15)
    devs = []
    if rc != 0:
        return devs, err.strip()
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] in (
                "device", "offline", "unauthorized", "recovery", "sideload", "bootloader", "no permissions"):
            d = {"serial": parts[0], "state": parts[1]}
            for tok in parts[2:]:
                if tok.startswith("model:"):
                    d["model"] = tok.split(":", 1)[1]
                elif tok.startswith("product:"):
                    d["product"] = tok.split(":", 1)[1]
            devs.append(d)
    return devs, err.strip()


def pick_device(serial=None, require_online=True):
    """Pick the droidpod device. Returns (device_dict_or_None, all_devices, note)."""
    devs, note = list_devices()
    if serial:
        for d in devs:
            if d["serial"] == serial and (not require_online or d["state"] == "device"):
                return d, devs, note
        return None, devs, note
    # 1) tailscale IP prefix, 2) name contains droidpod, 3) any online device
    cands = [d for d in devs if d["state"] == "device"]
    for d in cands:
        if d["serial"].startswith(DEFAULT_HOST + ":"):
            return d, devs, note
    for d in cands:
        if "droidpod" in (d["serial"] + " " + d.get("model", "")).lower():
            return d, devs, note
    if cands and not require_online:
        return cands[0], devs, note
    return None, devs, note


def hint_disconnected():
    return (
        "폰에서 무선 디버깅을 켜고 'IP 주소 및 포트'의 포트 번호를 확인하세요:\n"
        "  설정 → 개발자 옵션 → 무선 디버깅 켜기 → 'IP 주소 및 포트' (예: 100.115.141.28:37421)\n"
        "  그 뒤: droidpod_ctl.py connect %s:<포트>\n"
        "  (처음이면 '페어링 코드로 기기 페어링'의 6자리 코드+페어링 포트로: "
        "droidpod_ctl.py pair %s:<페어링포트> <코드>)" % (DEFAULT_HOST, DEFAULT_HOST)
    )


# ---------------------------------------------------------------- status
def _battery(serial):
    rc, out, _ = adb_run(["-s", serial, "shell", "dumpsys", "battery"], timeout=20)
    info = {}
    if rc == 0:
        for key in ("level", "status", "temperature"):
            m = re.search(r"^\s*%s:\s*(\d+)" % key, out, re.M)
            if m:
                info[key] = int(m.group(1))
    st = {1: "unknown", 2: "charging", 3: "discharging", 4: "not_charging", 5: "full"}
    res = {}
    if "level" in info:
        res["level_pct"] = info["level"]
    if "status" in info:
        res["status"] = st.get(info["status"], str(info["status"]))
    if "temperature" in info:
        res["temp_c"] = round(info["temperature"] / 10.0, 1)
    return res


def _foreground(serial):
    rc, out, _ = adb_run(["-s", serial, "shell", "dumpsys", "activity", "activities"], timeout=25)
    if rc == 0:
        m = re.search(r"(?:topResumedActivity|mResumedActivity)[=:]\s*ActivityRecord\{[^}]*?\bu\d+\s+([^\s}]+)", out)
        if m:
            return m.group(1)
    rc, out, _ = adb_run(["-s", serial, "shell", "dumpsys", "window"], timeout=25)
    if rc == 0:
        m = re.search(r"mCurrentFocus=Window\{[^}]*?\bu\d+\s+([^\s}]+)", out)
        if m:
            return m.group(1)
    return None


def _screen_size(serial):
    rc, out, _ = adb_run(["-s", serial, "shell", "wm", "size"], timeout=15)
    if rc == 0:
        m = re.search(r"Override size:\s*(\d+)x(\d+)", out) or re.search(r"Physical size:\s*(\d+)x(\d+)", out)
        if m:
            return int(m.group(1)), int(m.group(2))
    return None


def cmd_status(a):
    dev, devs, note = pick_device(a.serial, require_online=True)
    result = {"connected": False, "devices": devs}
    if dev is None:
        result["hint"] = hint_disconnected().replace("\n", " | ")
        if a.json:
            _out(json.dumps(result, ensure_ascii=False))
        else:
            _out("[droidpod status] connected: no (온라인 adb 기기 없음)")
            for d in devs:
                _out("  - %s  state=%s" % (d["serial"], d["state"]))
            if note:
                _out("  adb note: %s" % note)
            _out(hint_disconnected())
        return EXIT_OK

    serial = dev["serial"]
    result.update({"connected": True, "serial": serial, "state": dev["state"]})
    result["battery"] = _battery(serial)
    result["foreground"] = _foreground(serial)
    size = _screen_size(serial)
    result["screen"] = list(size) if size else None
    rc, out, _ = adb_run(["-s", serial, "shell",
                          "getprop ro.product.model; getprop ro.build.version.release; getprop ro.build.version.sdk"],
                         timeout=15)
    if rc == 0:
        lines = [x.strip() for x in out.splitlines()]
        while len(lines) < 3:
            lines.append("")
        result["model"], result["android"], result["sdk"] = lines[0], lines[1], lines[2]

    if a.json:
        _out(json.dumps(result, ensure_ascii=False))
    else:
        _out("[droidpod status] connected: yes")
        _out("  serial: %s (state=%s)" % (serial, dev["state"]))
        if result.get("model"):
            _out("  device: %s / Android %s (SDK %s)" % (result["model"], result.get("android", "?"), result.get("sdk", "?")))
        if result.get("screen"):
            _out("  screen: %dx%d" % tuple(result["screen"]))
        b = result.get("battery") or {}
        if b:
            _out("  battery: %s%% (%s), temp %sC" % (b.get("level_pct", "?"), b.get("status", "?"), b.get("temp_c", "?")))
        _out("  foreground: %s" % (result.get("foreground") or "?"))
    return EXIT_OK


# ---------------------------------------------------------------- connect / pair
def cmd_connect(a):
    addr = a.addr or ("%s:%d" % (DEFAULT_HOST, DEFAULT_PORT))
    rc, out, err = adb_run(["connect", addr], timeout=20)
    text = (out + err).strip()
    _out(text)
    if "connected to" in text.lower() and "failed" not in text.lower() and "cannot" not in text.lower():
        dev, _, _ = pick_device(addr, require_online=False)
        if dev and dev["state"] == "device":
            _out("OK: %s online" % addr)
            return EXIT_OK
        _out("연결 응답은 왔지만 state=device 가 아닙니다. 폰 화면의 '무선 디버깅 허용' 팝업을 확인하세요.")
        return EXIT_NOT_CONNECTED
    _out("연결 실패. 폰에서 무선 디버깅이 켜져 있는지, 포트가 맞는지 확인하세요.")
    _out(hint_disconnected())
    return EXIT_NOT_CONNECTED


def cmd_pair(a):
    rc, out, err = adb_run(["pair", a.addr, a.code], timeout=25)
    text = (out + err).strip()
    _out(text)
    if "successfully paired" in text.lower() or "paired" in text.lower() and "fail" not in text.lower():
        _out("페어링 성공. 이제 폰 화면 'IP 주소 및 포트'의 포트로: droidpod_ctl.py connect %s:<포트>" % DEFAULT_HOST)
        return EXIT_OK
    _out("페어링 실패. 6자리 코드와 페어링 포트를 다시 확인하세요(코드는 창을 닫으면 바뀝니다).")
    return EXIT_ADB_FAIL


# ---------------------------------------------------------------- ui-json
def _parse_bounds(s):
    m = re.match(r"^\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]$", (s or "").strip())
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))


def xml_to_ui(xml_bytes, max_text=120, all_ids=False):
    """Return (doc_dict, json_str). Raises ET.ParseError on bad XML."""
    root = ET.fromstring(xml_bytes)
    total = 0
    nodes = []
    max_x = max_y = 0
    for el in root.iter("node"):
        total += 1
        at = el.attrib
        text = (at.get("text") or "").strip()
        desc = (at.get("content-desc") or "").strip()
        rid = (at.get("resource-id") or "").strip()
        cls = (at.get("class") or "").strip()
        clickable = (at.get("clickable") or "").lower() == "true"
        b = _parse_bounds(at.get("bounds", ""))
        if b:
            max_x = max(max_x, b[2])
            max_y = max(max_y, b[3])
        if not (text or desc or clickable or (all_ids and rid)):
            continue
        entry = {}
        if text:
            entry["t"] = text[:max_text]
        if desc and desc != text:
            entry["d"] = desc[:max_text]
        if rid:
            entry["id"] = rid
        if clickable:
            entry["tap"] = 1
        if cls:
            entry["cls"] = cls.rsplit(".", 1)[-1]
        if b:
            entry["c"] = [(b[0] + b[2]) // 2, (b[1] + b[3]) // 2]
        nodes.append(entry)

    screen = None
    hb = _parse_bounds(root.attrib.get("bounds", "")) if root.attrib.get("bounds") else None
    if hb:
        screen = [hb[2] - hb[0], hb[3] - hb[1]]
    elif max_x and max_y:
        screen = [max_x, max_y]

    core = {"nodes": nodes}
    core_str = json.dumps(core, ensure_ascii=False, separators=(",", ":"))
    json_bytes = len(core_str.encode("utf-8"))
    shot_tokens = int(round(screen[0] * screen[1] / 750.0)) if screen else 0
    json_tokens = max(1, int(round(json_bytes / 3.0)))  # 한글 UTF-8 3바이트≈1토큰 보수 추정
    saved_pct = round((1.0 - (json_tokens / shot_tokens)) * 100.0, 1) if shot_tokens else None
    meta = {
        "screen": screen,
        "nodes_total": total,
        "nodes_kept": len(nodes),
        "xml_bytes": len(xml_bytes),
        "json_bytes": json_bytes,
        "est_tokens_ui_json": json_tokens,
        "est_tokens_screenshot": shot_tokens,
        "saved_pct": saved_pct,
        "est_note": "JSON=utf8바이트/3(한글 보수적), 스크린샷=화면픽셀/750",
    }
    doc = {"_meta": meta, "nodes": nodes}
    return doc, json.dumps(doc, ensure_ascii=False, separators=(",", ":"))


def cmd_ui_json(a):
    if a.from_file:
        try:
            with open(a.from_file, "rb") as f:
                xml_bytes = f.read()
        except OSError as e:
            _err("XML 파일을 읽을 수 없습니다: %s" % e)
            return EXIT_IO
        source = "file:%s" % a.from_file
    else:
        dev, _, _ = pick_device(a.serial, require_online=True)
        if dev is None:
            _out("연결된 droidpod 이 없습니다. 먼저 connect 후 다시 시도하세요.")
            _out(hint_disconnected())
            return EXIT_NOT_CONNECTED
        serial = dev["serial"]
        rc, out, err = adb_run(["-s", serial, "shell", "uiautomator", "dump", REMOTE_DUMP], timeout=35)
        if rc != 0 or "dumped to" not in (out + err).lower():
            _err("uiautomator dump 실패: %s" % ((out + err).strip()[:300] or "rc=%s" % rc))
            _err("팁: 화면이 바뀌는 중이거나 잠겨 있으면 잠시 뒤 다시 시도하세요. XML로 안 잡히는 화면만 shot 1장.")
            return EXIT_ADB_FAIL
        rc, xml_bytes, err = adb_run(["-s", serial, "exec-out", "cat", REMOTE_DUMP], timeout=25, binary=True)
        if rc != 0 or not xml_bytes.lstrip().startswith(b"<"):
            _err("dump 파일을 읽지 못했습니다: %s" % (err.strip()[:200] or "rc=%s" % rc))
            return EXIT_ADB_FAIL
        source = "live:%s" % serial

    t0 = time.time()
    try:
        doc, s = xml_to_ui(xml_bytes, max_text=a.max_text, all_ids=a.all_ids)
    except ET.ParseError as e:
        _err("XML 파싱 실패: %s" % e)
        return EXIT_IO
    m = doc["_meta"]
    m["source"] = source
    m["parse_ms"] = int((time.time() - t0) * 1000)
    s = json.dumps(doc, ensure_ascii=False, indent=2 if a.pretty else None,
                   separators=None if a.pretty else (",", ":"))
    _out(s)
    return EXIT_OK


# ---------------------------------------------------------------- actions
def _require_serial_for_apply(serial):
    dev, _, _ = pick_device(serial, require_online=True)
    if dev is None:
        _err("연결된 droidpod 이 없습니다. 먼저 connect 하세요.")
        _err(hint_disconnected())
        return None
    return dev["serial"]


def _print_plan(serial_disp, remote_cmd, applied_note=False):
    _out("[dry-run] 실행 예정: adb -s %s shell %s" % (serial_disp, remote_cmd))
    _out("[dry-run] 실제 실행은 같은 명령에 --apply 를 붙이세요. (아직 폰에는 아무것도 보내지 않았습니다)")


def cmd_tap(a):
    if a.x < 0 or a.y < 0 or a.x > 20000 or a.y > 20000:
        _err("좌표 범위 오류: x=%s y=%s (0~20000)" % (a.x, a.y))
        return EXIT_USAGE
    _out("안전 확인: 이 좌표가 결제·송금·발송·삭제 버튼이 아닌지 ui-json으로 먼저 확인하세요.")
    remote = "input tap %d %d" % (a.x, a.y)
    if not a.apply:
        serial_disp = a.serial or "<auto>"
        _print_plan(serial_disp, remote)
        return EXIT_OK
    serial = _require_serial_for_apply(a.serial)
    if not serial:
        return EXIT_NOT_CONNECTED
    rc, out, err = adb_run(["-s", serial, "shell"] + remote.split(), timeout=20)
    _out("[apply] adb -s %s shell %s -> rc=%s" % (serial, remote, rc))
    if (out + err).strip():
        _out((out + err).strip()[:300])
    return EXIT_OK if rc == 0 else EXIT_ADB_FAIL


def _danger_hit(value):
    low = value.lower()
    for w in DANGER_WORDS:
        if w.lower() in low:
            return w
    return None


def cmd_text(a):
    value = " ".join(a.value)
    hit = _danger_hit(value)
    if hit:
        _out("[차단] '%s' 문구가 들어 있어 실행하지 않았습니다." % hit)
        _out("결제·송금·메시지 발송·삭제·구매확정 같은 되돌리기 어려운 조작은 이 헬퍼로 하지 않습니다. 사람이 직접 확인하세요.")
        return EXIT_BLOCKED
    if not value:
        _err("입력할 글자가 비어 있습니다.")
        return EXIT_USAGE
    if any(ord(ch) > 127 for ch in value):
        _out("[주의] 한글 등 비ASCII 글자는 adb shell input text 로는 입력되지 않을 수 있습니다(영문·숫자만 확실). 필요하면 ADBKeyboard/클립보드 방식이 따로 필요합니다.")
    enc = value.replace(" ", "%s").replace("'", "'\\''")
    remote = "input text '%s'" % enc
    if not a.apply:
        serial_disp = a.serial or "<auto>"
        _print_plan(serial_disp, remote)
        return EXIT_OK
    serial = _require_serial_for_apply(a.serial)
    if not serial:
        return EXIT_NOT_CONNECTED
    rc, out, err = adb_run(["-s", serial, "shell", remote], timeout=20)
    _out("[apply] adb -s %s shell %s -> rc=%s" % (serial, remote, rc))
    if (out + err).strip():
        _out((out + err).strip()[:300])
    return EXIT_OK if rc == 0 else EXIT_ADB_FAIL


def cmd_key(a):
    name = a.name.upper()
    if name not in KEYCODES:
        _out("[차단] 허용 키는 BACK, HOME, ENTER 뿐입니다: %s" % a.name)
        return EXIT_BLOCKED
    remote = "input keyevent %d" % KEYCODES[name]
    if not a.apply:
        serial_disp = a.serial or "<auto>"
        _print_plan(serial_disp, remote)
        return EXIT_OK
    serial = _require_serial_for_apply(a.serial)
    if not serial:
        return EXIT_NOT_CONNECTED
    rc, out, err = adb_run(["-s", serial, "shell", "input", "keyevent", str(KEYCODES[name])], timeout=20)
    _out("[apply] adb -s %s shell %s -> rc=%s" % (serial, remote, rc))
    if (out + err).strip():
        _out((out + err).strip()[:300])
    return EXIT_OK if rc == 0 else EXIT_ADB_FAIL


# ---------------------------------------------------------------- shot
def cmd_shot(a):
    out_path = os.path.abspath(os.path.expanduser(a.out))
    if os.path.exists(out_path) and not a.force:
        _err("파일이 이미 있습니다: %s (덮어쓰려면 --force)" % out_path)
        return EXIT_IO
    dev, _, _ = pick_device(a.serial, require_online=True)
    if dev is None:
        _err("연결된 droidpod 이 없습니다. 먼저 connect 하세요.")
        _err(hint_disconnected())
        return EXIT_NOT_CONNECTED
    serial = dev["serial"]
    rc, data, err = adb_run(["-s", serial, "exec-out", "screencap", "-p"], timeout=40, binary=True)
    if rc != 0 or not data.startswith(b"\x89PNG"):
        _err("스크린샷 실패: %s" % (err.strip()[:200] or "rc=%s bytes=%d" % (rc, len(data))))
        return EXIT_ADB_FAIL
    parent = os.path.dirname(out_path) or "."
    os.makedirs(parent, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".droidpod_shot_", dir=parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(tmp, 0o644)
        os.replace(tmp, out_path)
    except Exception as e:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        _err("저장 실패: %s" % e)
        return EXIT_IO
    w, h = None, None
    if len(data) > 24:
        try:
            w = int.from_bytes(data[16:20], "big")
            h = int.from_bytes(data[20:24], "big")
        except Exception:
            pass
    _out("[shot] %s (%d bytes%s) — XML로 안 잡히는 화면만 단발성으로 쓰세요." % (
        out_path, len(data), ", %dx%d" % (w, h) if w and h else ""))
    return EXIT_OK


# ---------------------------------------------------------------- cli
def build_parser():
    epilog = (
        "폰 무선 디버깅 안내:\n"
        "  설정 → 휴대전화 정보 → 소프트웨어 정보 → 빌드번호 7번 탭(개발자 옵션) → 설정 → 개발자 옵션\n"
        "  → USB 디버깅 켜기 → 무선 디버깅 켜기 → '무선 디버깅' 항목의 'IP 주소 및 포트' 포트 숫자 확인\n"
        "  → droidpod_ctl.py connect %s:<포트>\n"
        "  (처음이면 '페어링 코드로 기기 페어링'의 6자리 코드+페어링 포트 → "
        "droidpod_ctl.py pair %s:<페어링포트> <코드>)\n\n"
        "안전: tap/text/key 는 기본 dry-run 이며 --apply 로만 실제 실행합니다. 결제·송금·발송·삭제 문구는 차단됩니다."
    ) % (DEFAULT_HOST, DEFAULT_HOST)
    p = argparse.ArgumentParser(
        prog="droidpod_ctl.py",
        description="DroidPod(%s) 0토큰 ADB 제어 헬퍼 — UI XML 경량 JSON + dry-run 안전 조작" % DEFAULT_HOST,
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--version", action="version", version="droidpod_ctl.py 1.0")
    sub = p.add_subparsers(dest="cmd", metavar="<command>")

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--serial", "-s", default=None, help="adb serial 직접 지정 (기본: 자동 선택)")

    sp = sub.add_parser("status", parents=[common], help="연결 상태·배터리·현재 포그라운드 앱 (읽기 전용)")
    sp.add_argument("--json", action="store_true", help="JSON 으로 출력")
    sp.set_defaults(func=cmd_status)

    sp = sub.add_parser("ui-json", parents=[common], help="uiautomator dump → 텍스트/리소스ID/좌표 경량 JSON + 토큰 절감")
    sp.add_argument("--from-file", metavar="XML", help="오프라인 샘플 XML 파일 파싱 (adb 호출 없음)")
    sp.add_argument("--pretty", action="store_true", help="들여쓰기 JSON")
    sp.add_argument("--max-text", type=int, default=120, help="글자 최대 길이 (기본 120)")
    sp.add_argument("--all-ids", action="store_true", help="글자 없는 리소스ID 노드도 포함")
    sp.set_defaults(func=cmd_ui_json)

    sp = sub.add_parser("connect", parents=[common], help="adb connect <IP>:<포트>")
    sp.add_argument("addr", nargs="?", default="%s:%d" % (DEFAULT_HOST, DEFAULT_PORT))
    sp.set_defaults(func=cmd_connect)

    sp = sub.add_parser("pair", parents=[common], help="adb pair <IP>:<페어링포트> <6자리코드>")
    sp.add_argument("addr")
    sp.add_argument("code")
    sp.set_defaults(func=cmd_pair)

    sp = sub.add_parser("tap", parents=[common], help="화면 탭 (기본 --dry-run, 실행은 --apply)")
    sp.add_argument("x", type=int)
    sp.add_argument("y", type=int)
    sp.add_argument("--apply", action="store_true", help="실제로 폰에 보냄")
    sp.set_defaults(func=cmd_tap)

    sp = sub.add_parser("text", parents=[common], help="글자 입력 (기본 --dry-run, 실행은 --apply)")
    sp.add_argument("value", nargs="+")
    sp.add_argument("--apply", action="store_true", help="실제로 폰에 보냄")
    sp.set_defaults(func=cmd_text)

    sp = sub.add_parser("key", parents=[common], help="키 BACK|HOME|ENTER (기본 --dry-run, 실행은 --apply)")
    sp.add_argument("name")
    sp.add_argument("--apply", action="store_true", help="실제로 폰에 보냄")
    sp.set_defaults(func=cmd_key)

    sp = sub.add_parser("shot", parents=[common], help="XML로 안 잡힐 때만 단발성 스크린샷 1장")
    sp.add_argument("out")
    sp.add_argument("--force", action="store_true", help="기존 파일 덮어쓰기")
    sp.set_defaults(func=cmd_shot)

    return p


def main(argv=None):
    parser = build_parser()
    a = parser.parse_args(argv)
    if not getattr(a, "cmd", None):
        parser.print_help()
        return EXIT_USAGE
    return a.func(a) or EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
