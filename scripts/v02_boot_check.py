"""Static preflight. Never execute discovered commands. Report only source names and paths."""
import sys, ast, collections, json, os, re, shlex, shutil, subprocess
from pathlib import Path
HOME=Path.home()
SCRIPTS=HOME/'.hermes/scripts'
USER=HOME/'.config/systemd/user'
SKIP=('music_src','music.html','primo_v4_studio_sync.js')
SHELL={'bash','dash','sh','zsh','ksh'}
def capture(*args):
    p=subprocess.run(args,capture_output=True,text=True,timeout=12)
    if p.returncode:raise ValueError(str(p.returncode))
    return p.stdout
class Audit:
    def __init__(self):
        self.count=collections.Counter()
        self.issues=[]
        self.unknown=[]
        self.seen=set()
    def issue(self,where,kind,p):
        name=Path(p).name
        if not re.fullmatch(r'[\w.@+-]{1,128}',name):name='(dynamic)'
        candidates=[]
        if kind=='missing' and name.endswith(('.py','.sh')):
            candidates=[str(f.relative_to(SCRIPTS)) for f in [SCRIPTS/'tests'/name,SCRIPTS/'zr_modules'/name,SCRIPTS/name] if not f.is_symlink() and f.is_file()]
        self.issues.append([where,kind,name,candidates])
    def check(self,where,name,cwd,executable=False):
        path=name.replace('%h',str(HOME)).replace('%u',HOME.name).replace('${HOME}',str(HOME)).replace('$HOME',str(HOME))
        if any(x in path for x in SKIP) or (path.startswith('/mnt/') and not re.fullmatch(r'/mnt/[\w-]+/hermes/(?:[\w.-]+/)*완료색인_만들기[.]py',path)):
            self.count['excluded']+=1
            self.unknown.append(where+':excluded')
            return
        if re.search(r'[$%*?{}<>|;]',path):
            self.unknown.append(where+':dynamic');return
        if executable and '/' not in path and not re.fullmatch(r'[\w@.+-]+',path):
            self.unknown.append(where+':shell');return
        if executable and '/' not in path:
            hit=shutil.which(path)
            if not hit:self.issue(where,'missing-exe',path)
            return
        p=Path(path).expanduser()
        if not p.is_absolute():p=cwd/p
        self.count['path']+=1
        try:
            if p.is_symlink() and not p.exists():self.issue(where,'broken-link',p)
            elif not p.exists():self.issue(where,'missing',p)
            elif executable and (not p.is_file() or not os.access(p,os.X_OK)):self.issue(where,'not-executable',p)
            elif not executable and not os.access(p,os.R_OK):self.issue(where,'unreadable',p)
        except OSError:self.unknown.append(where+':stat')
    def command(self,where,text,cwd=HOME,depth=0):
        if depth>48:self.unknown.append(where+':nested');return
        if not text:return
        if isinstance(text,str):
            # Only a literal absolute script assignment, never evaluate shell expressions.
            match=re.match(r'^f=(/[\w./-]+[.]py);',text)
            if match:text=text.replace('"$f"',match[1])
        try:
            if isinstance(text,list):args=text[:]
            else:
                lex=shlex.shlex(text,posix=True,punctuation_chars=';&|')
                lex.whitespace_split=True;lex.commenters=''
                args=list(lex)
        except ValueError:self.unknown.append(where+':parse');return
        if not args:return
        if 'run-parts' in [Path(x).name for x in args] and args[-1].startswith('/etc/cron.'):
            d=Path(args[-1])
            if d.is_dir():
                for job in d.iterdir():
                    if not re.fullmatch(r'[a-zA-Z0-9_-]+',job.name):continue
                    if job.is_symlink() and not job.exists():self.issue(where,'broken-link',job)
                    elif os.access(job,os.X_OK):self.count['periodic_jobs']+=1
        if '--' in args and any(x.endswith('run_with_alert.sh') for x in args):
            split=args.index('--')
            self.command(where,args[:split],cwd,depth+1)
            self.command(where,args[split+1:],cwd,depth+1)
            return
        first=args[0].lstrip('-+!:@')
        tool=Path(first).name
        if tool in SHELL and len(args)>2 and re.fullmatch('-[a-z]*c',args[1]):
            self.check(where,first,cwd,True)
            self.command(where,args[2],cwd,depth+1);return
        for i,w in enumerate(args):
            if w in (';','&&','||','|','&'):
                if args[0]=='cd' and i==2:cwd=Path(args[1]).expanduser()
                else:self.command(where,args[:i],cwd,depth+1)
                self.command(where,args[i+1:],cwd,depth+1)
                return
        while args and re.match(r'^\w+=',args[0]):args.pop(0)
        if not args:return
        first=args[0].lstrip('-+!:@')
        tool=Path(first).name
        if first in ('.','source'):
            if len(args)>1 and args[1].endswith(('.sh','.bash')):self.check(where,args[1],cwd)
            return
        if tool in ('then','else','{','if'):
            self.command(where,args[1:],cwd,depth+1)
            return
        if tool in ('test','[') and len(args)>2 and args[1] in ('-f','-e','-x','-r'):
            self.check(where,args[2],cwd,args[1]=='-x')
            return
        if tool in ('fi','}',']','[','test','echo','exit','set','export','true','false',':'):
            return
        if tool in ('do','done','for','while','case') or not first or first.startswith(('$','(')):
            self.unknown.append(where+':shell')
        elif tool not in ('cd','export','exit','echo','test','true','false','set','umask','source','.',':','exec','ulimit','wait','return'):
            self.check(where,first,cwd,True)
        if tool in ('env','exec','flock','timeout','nice','ionice','nohup'):
            rest=args[1:]
            while rest and rest[0].startswith('-'):
                if rest.pop(0) in ('-w','-E','-n' if tool=='nice' else '-c','-k','-u') and rest:rest.pop(0)
            if tool in ('timeout','flock') and rest:rest.pop(0)
            if rest:self.command(where,rest,cwd,depth+1)
            return
        for arg in args[1:]:
            if arg=='-c' and tool.startswith('python'):
                self.unknown.append(where+':inline');break
            if re.fullmatch(r'[^=<>]+\.(py|sh|js|mjs|pl|rb|jar|pyz)',arg):
                self.check(where,arg,cwd)
    def units(self,paths,label):
        cwd=HOME if label=='user' else Path('/')
        jobs={}
        for p in paths:
            if p in self.seen:continue
            self.seen.add(p)
            where=p.name if p.suffix!='.conf' else p.parent.name+'/'+p.name
            self.count[label+p.suffix]+=1
            if p.is_symlink() and not p.exists():self.issue(where,'broken-link',p);continue
            try:text=p.read_text(errors='replace').replace('\\\n',' ')
            except OSError:self.unknown.append(where+':read');continue
            for no,l in enumerate(text.splitlines(),1):
                k,sep,v=l.partition('=')
                k=k.strip();v=v.strip()
                if k=='WorkingDirectory' and v:
                    cwd=Path(v.lstrip('-').replace('%h',str(HOME))) if v!='~' else HOME
                    if not v.startswith('-') and '$' not in v and '%' not in str(cwd) and not str(cwd).startswith('/mnt/'):
                        if not cwd.is_dir():self.issue(where+'#'+str(no),'working-directory',cwd)
                if not sep or k not in ('ExecStart','ExecStartPre','ExecStartPost','ExecReload','ExecStop','ExecStopPost','ExecCondition'):continue
                if not v:jobs[k]=[];continue
                jobs.setdefault(k,[]).append((where+'#'+str(no),v))
        for group in jobs.values():
            for where,v in group:
                self.count['exec']+=1;self.command(where,v,cwd)
    def systemd(self):
        for p in sorted([*USER.glob('*.service'),*USER.glob('*.timer')]):
            self.units([p,*sorted(USER.glob(p.name+'.d/*.conf'))],'user')
        for p in USER.glob('*.d/*.conf'):
            if p not in self.seen:self.units([p],'user')
        for p in USER.glob('*.wants/*'):
            if p.is_symlink() and not p.exists():self.issue(p.parent.name,'broken-link',p)
        for user in [True,False]:
            mode='user' if user else 'system'
            ctl=['systemctl']+(['--user'] if user else [])
            try:rows=capture(*ctl,'list-timers','--all','--no-pager','--no-legend').splitlines()
            except Exception:self.unknown.append(mode+':timers');continue
            self.count[mode+'_timers']=len(rows)
            for l in rows:
                unit=l.split()[-1]
                if not unit.endswith('.service'):
                    timer=l.split()[-2]
                    if (Path('/etc/systemd/system')/timer).resolve()==Path('/dev/null'):
                        self.count['masked']+=1
                    else:self.unknown.append(timer+':no-unit')
                    continue
                try:
                    info=capture(*ctl,'show',unit,'-p','FragmentPath','-p','DropInPaths')
                    paths=[Path(w) for line in info.splitlines() for w in shlex.split(line.partition('=')[2])]
                    if not paths:raise ValueError()
                    self.units(paths,mode)
                except Exception:self.unknown.append(unit+':resolve')
    def hub(self):
        constants={}
        def literal(node):
            if isinstance(node,ast.Name) and node.id in constants:return constants[node.id]
            if isinstance(node,ast.Constant):return str(node.value)
            if isinstance(node,ast.Name) and node.id in ('HOME','SCRIPTS'):return str(globals()[node.id])
            if isinstance(node,ast.BinOp) and isinstance(node.op,ast.Div):return str(Path(literal(node.left))/literal(node.right))
            if isinstance(node,ast.BinOp) and isinstance(node.op,ast.Add):return literal(node.left)+literal(node.right)
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='str':return literal(node.args[0])
            raise ValueError()
        file=SCRIPTS/'timer_hub_core038.py'
        tree=ast.parse(file.read_text())
        for x in tree.body:
            if isinstance(x,ast.Assign) and getattr(x.targets[0],"id","")=="OFFSITE_WHITELIST_CHAIN":
                constants["OFFSITE_WHITELIST_CHAIN"]=literal(x.value)
        items=next(n.value for n in tree.body if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name) and n.targets[0].id=='ITEMS')
        for key,obj in zip(items.keys,items.values):
            for k,v in zip(obj.keys,obj.values):
                if k.value not in ('cmd','post_cmd'):continue
                where='hub/'+key.value+'#'+str(v.lineno)
                self.count['hub']+=1
                try:
                    if isinstance(v.elts[-1],ast.IfExp):
                        for branch in (v.elts[-1].body,v.elts[-1].orelse):
                            self.command(where,[literal(n) for n in v.elts[:-1]]+[literal(branch)])
                    else:self.command(where,[literal(n) for n in v.elts])
                except Exception:self.unknown.append(where+':expression')
    def migration(self,group):
        tree=ast.parse((SCRIPTS/'timer_hub_core038.py').read_text())
        table={getattr(x.targets[0],'id',''):x.value for x in tree.body if isinstance(x,ast.Assign)}
        groups=ast.literal_eval(table['GROUPS'])
        items={k.value for k in table['ITEMS'].keys}
        required={'watch':{'3m':['bridge-watchdog','service_watchdog'],'15m':['state-heal'],'1h':['hq-checks']},
                  'nightly':{'daily':['nightly-full-qa']}}[group]
        self.hub()
        for slot,names in required.items():
            if not set(names)<=items.intersection(groups.get(slot,[])):
                raise ValueError("migration missing")
            if capture("systemctl","--user","is-active","timer-hub-core038-"+slot+".timer").strip()!="active":
                raise ValueError("timer inactive")
            for name in names:
                if any(i[0].startswith('hub/'+name+'#') for i in self.issues) or any(i.startswith('hub/'+name+'#') for i in self.unknown):
                    raise ValueError("successor command unavailable")
        print("retired CORE009, verified CORE038 schedule",group)
    def cron_lines(self,label,raw,system=False):
        for no,l in enumerate(raw.splitlines(),1):
            l=l.strip()
            if not l or l.startswith('#') or re.match(r'^\w+\s*=',l):continue
            i=(1 if l.startswith('@') else 5)+int(system)
            a=l.split(None,i)
            if len(a)<=i:self.unknown.append(label+':syntax');continue
            self.count['cron']+=1
            self.command(label+'#'+str(no),a[i].split('%',1)[0])
    def cron(self):
        try:self.cron_lines('user-cron',capture('crontab','-l'))
        except Exception:self.unknown.append('user-cron:unavailable')
        for p in [Path('/etc/crontab'),*Path('/etc/cron.d').glob('*')]:
            if not re.fullmatch(r'[\w-]+',p.name):continue
            try:self.cron_lines(p.name,p.read_text(),True)
            except OSError:self.unknown.append(p.name+':unavailable')
    def result(self):
        return dict(count=self.count,issues=self.issues,unknown=sorted(set(self.unknown)))
if __name__=='__main__':
    a=Audit()
    if len(sys.argv)==3 and sys.argv[1]=='--check-migration':
        a.migration(sys.argv[2])
        sys.exit(0)
    a.systemd()
    a.hub()
    a.cron()
    print(json.dumps(a.result(),ensure_ascii=False))
    sys.exit(1 if a.issues else 2 if a.unknown or a.count['excluded'] else 0)
