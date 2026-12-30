"""Publisher-side only. Supply independently approved draft SHA. stdout = sealed draft."""
import hashlib,os,re,sys
from pathlib import Path

def seal(raw, approved, c):
    if os.getenv("V02_PACK_SEAL","1")=="0":
        return raw
    if len(raw)>2000000 or hashlib.sha256(raw).hexdigest()!=approved:
        raise ValueError("draft mismatch")
    text=raw.decode("utf-8")
    head=text.splitlines()[:4]
    if len(head)!=4 or not re.fullmatch(r"REQ_ID: [A-Za-z0-9_.-]+",head[0]) or not re.fullmatch(r"BASE_SHA: [a-f0-9]{64}",head[1]) or head[2]!="KIND: CODEPACK" or not head[3].startswith("TARGET: "):
        raise ValueError("header")
    target=head[3][8:]
    if not target.endswith((".py",".md")) or not c.valid_member(target):
        raise ValueError("target")
    if re.search(r"REVIEW_ONLY|DO NOT DEPLOY|검토 전용",text,re.I):
        raise ValueError("hold")
    chunks=re.findall(r"(?ms)^=== FILE: ([^\r\n]+?) ===\n(.*?)^=== END_FILE ===(?:\n|$)",text)
    if "".join("=== FILE: "+n+" ===\n"+v+"=== END_FILE ===\n" for n,v in chunks)!="\n".join(text.split("\n")[4:]):
        raise ValueError("ambiguous draft")
    files=c.parse_txt_pack(text)
    if len(set(n.casefold() for n,v in chunks))!=len(chunks) or files!={n:v.encode() for n,v in chunks}:
        raise ValueError("duplicate or normalized content")
    if target not in files or any(not c.valid_member(n) or (n!=target and not re.fullmatch(r"tests/test_[\w.-]+\.py",n)) for n in files):
        raise ValueError("members")
    if target.endswith(".py") and len(files)<2:
        raise ValueError("tests required")
    sums="".join(hashlib.sha256(b).hexdigest()+"  "+n+"\n" for n,b in sorted(files.items()))
    sealed=text+"=== FILE: SHA256SUMS.txt ===\n"+sums+"=== END_FILE ===\n"
    if len(sealed.encode())>2000000 or c.verify_hashes(c.parse_txt_pack(sealed))!="sha256sums_ok":
        raise ValueError("verification")
    return sealed.encode()

if __name__=="__main__":
    import codepack_conveyor as c
    sys.stdout.buffer.write(seal(Path(sys.argv[1]).read_bytes(),sys.argv[2],c))
