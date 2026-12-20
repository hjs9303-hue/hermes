import glob,re,sys
fs=glob.glob('/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐/보류/**/*.md',recursive=True)
rt=0
for p in fs:
    m=re.search(r'^ready:\\s*"?(true|false)',open(p,encoding='utf-8',errors='ignore').read(2000),re.M)
    if m and m.group(1)=='true': rt+=1
print('hold_total',len(fs),'ready_true',rt)
sys.exit(0 if rt==0 and len(fs)>0 else 1)
