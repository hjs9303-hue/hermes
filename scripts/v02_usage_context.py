"""Local usage metadata only. A job identifier never proves a queue lease."""
import hashlib
import os
import re

def signed_bytes(value):
    import json
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",",":"), allow_nan=False).encode()


def sign_l6(data, role):
    # Existing issuer only. No persistent key material, no bearer tokens on disk.
    import base64
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    fd = int(os.environ["L6_"+role+"_FD"])
    if fd < 3 or os.get_inheritable(fd):
        raise PermissionError("unsafe signer descriptor")
    key = Ed25519PrivateKey.from_private_bytes(os.pread(fd, 33, 0))
    raw = signed_bytes([role, data])
    blob = base64.urlsafe_b64encode(key.sign(raw)+raw).decode()
    verify_l6(blob, role)
    return blob


def verify_l6(blob, role):
    import base64, json
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    if not isinstance(blob,str) or len(blob)>8192:
        raise PermissionError("packet")
    data = base64.b64decode(blob, altchars=b"-_", validate=True)
    pub = Ed25519PublicKey.from_public_bytes(bytes.fromhex(os.environ["L6_"+role+"_PUB"]))
    pub.verify(data[:64],data[64:])
    domain, fields = json.loads(data[64:])
    if domain != role or type(fields) is not dict:
        raise PermissionError("domain")
    return fields


def l6_fields(packet, call_id):
    return {**{k:packet[k] for k in ("ticket_id","job_id","worker_id","lease_epoch","payload_sha")},
            "ticket":packet["ticket_id"], "lease_gen":packet["lease_epoch"],
            "task_id":packet["ticket_id"], "run_id":packet["job_id"], "call_id":call_id,
            "attribution_state":"SIGNED", "attribution_ok":True}


def valid(value):
    return (isinstance(value, str) and value.upper() not in
            {"UNKNOWN", "NONE", "NULL", "-", "EMPTY_AGENT", "N/A", "UNSET"}
            and bool(re.fullmatch(r"[\w.:@+-]{1,80}", value)))

def job_id(job, item):
    """Stable reference to one existing job/input, without its raw payload."""
    if not isinstance(job, str) or not re.fullmatch(r"[a-zA-Z0-9_]{1,32}", job):
        raise ValueError("invalid job namespace")
    if not isinstance(item, str) or not item.strip():
        raise ValueError("missing job input identity")
    digest = hashlib.sha256(item.encode()).hexdigest()[:24]
    return "job." + job + "." + digest


def work_identity(row):
    """Decode observations. Authorization stays with the queue."""
    if row.get("attribution_state") == "SIGNED" and row.get("attribution_ok") is True:
        return {"kind":"TICKET", "ticket_id":row["ticket_id"], "job_id":row["job_id"],
                "lease_gen":row["lease_epoch"], "lineage_complete":True}
    if row.get("attribution_ok") is False:
        return {"kind": "UNKNOWN"}
    ids = {val for key in ("ticket_id", "ticket", "job_id")
           if valid(val := row.get(key))}
    if len(ids) != 1:
        return {"kind": "UNKNOWN"}
    ident = ids.pop()
    if ident.startswith("job."):
        if not re.fullmatch(r"job\.[a-zA-Z0-9_]{1,32}\.[0-9a-f]{24}", ident):
            return {"kind": "UNKNOWN"}
        return {"kind": "JOB", "job_id": ident}
    result = {"kind": "TICKET", "ticket_id": ident}
    for field in ("attempt", "lease_gen"):
        value = row.get(field)
        if type(value) is int and value >= 0:
            result[field] = value
    result["lineage_complete"] = all(field in result for field in ("attempt", "lease_gen"))
    return result


def ticket(explicit=None, *, job="", item=None):
    for source in (explicit, os.getenv("HERMES_TICKET_ID"), os.getenv("LLM_TICKET_ID"), os.getenv("TICKET_ID")):
        if source:
            return source if valid(source) and source.isascii() else None
    if job and item is not None and str(item).strip():
        tag=hashlib.sha256(str(item).encode()).hexdigest()[:24]
        return "job."+job+"."+tag
    return None

def _d10_has_work_evidence(row):
    """실제 작업권(lease_gen/attempt) 또는 영수증 필드가 있는지 본다."""
    for key in ("lease_gen", "attempt"):
        val = row.get(key)
        if isinstance(val, bool):
            continue
        if isinstance(val, int) and val >= 1:
            return True
        if isinstance(val, str) and val.strip().isdigit() and int(val.strip()) >= 1:
            return True
    for key in ("receipt_id", "receipt_sha", "receipt_digest", "run_receipt", "verify_receipt"):
        val = row.get(key)
        if isinstance(val, str) and val.strip() and val.strip().lower() not in ("none", "null", "unknown", "-"):
            return True
        if isinstance(val, dict) and val:
            return True
    return False


def d10_identity(row, caller, *, item=None):
    """Attribution only. ID 형식 일치만으로 attribution_ok=true를 주지 않는다.

    실제 작업권(lease_gen/attempt)이나 영수증 필드가 있을 때만 귀속 성공으로 본다.
    없으면 정직하게 UNKNOWN(attribution_ok=False)으로 남긴다. 생성한 job_id 는
    상관용 라벨일 뿐 티켓도 임대도 증명하지 않는다.
    """
    import uuid
    raw = str(caller or "").strip()
    name = raw if valid(raw) else "agent_" + hashlib.sha256(raw.encode()).hexdigest()[:16]
    seen = {row[k] for k in ("ticket", "ticket_id", "job_id") if valid(row.get(k))
            and row[k].lower() != "unscoped"}
    if len(seen) > 1:
        row.update(attribution_ok=False, attribution_state="CONFLICT")
        return
    ref = next(iter(seen), None)
    if not ref:
        ref = job_id("invocation", name + "|" + (item or uuid.uuid4().hex))
        row["identity_source"] = "generated"
    has_evidence = _d10_has_work_evidence(row)
    if ref.startswith("job."):
        row.pop("ticket", None)
        row.pop("ticket_id", None)
        if not has_evidence:
            row.pop("lease_gen", None)
        row["caller"] = name
        row["job_id"] = ref
        if has_evidence:
            row.update(attribution_ok=True, attribution_state="JOB", lineage_id="job:" + ref)
        else:
            row.update(attribution_ok=False, attribution_state="UNKNOWN",
                       attribution_reason="no_lease_receipt")
        return
    row["caller"] = name
    row["ticket_id"] = ref
    if has_evidence:
        row["ticket"] = ref
        row.update(attribution_ok=True, attribution_state="TICKET")
    else:
        row.update(attribution_ok=False, attribution_state="UNKNOWN",
                   attribution_reason="no_lease_receipt")


def stamp(row, caller):
    ids=[row[k] for k in ("ticket_id","ticket") if row.get(k)]
    tid=ids[0] if ids and all(x==ids[0] for x in ids) else None
    ok=valid(caller) and valid(tid)
    row["caller"]=caller if valid(caller) else "UNKNOWN"
    row["ticket_id"]=tid if valid(tid) else "UNKNOWN"
    if not ok:
        row.pop("ticket",None)
        row["attribution_state"]="UNKNOWN"
        row["attribution_ok"]=False
        return False
    row["attribution_state"]="JOB" if tid.startswith("job.") else "TICKET"
    row["attribution_ok"]=True
    if row["attribution_state"]=="JOB":
        row.pop("ticket",None)
        if os.getenv("ARCH_SURGERY_R1", "0") == "1" and work_identity(row)["kind"] == "JOB":
            row["job_id"] = tid
            row.pop("lease_gen", None)
    else:
        row["ticket"]=tid
    return True
