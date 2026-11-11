#!/usr/bin/env python3
from pathlib import Path
import subprocess,json,re,xml.etree.ElementTree as ET
base=Path(__file__).resolve().parent.parent
tracked=subprocess.check_output(['git','-C',str(base),'ls-files','-z']).decode().split(chr(0))
patterns=[re.compile(x,re.I) for x in ['a'+'rezki','chou'+'gar','kech'+'idi','fe'+'lla',
 r'192[.]168[.]',r'home[.]arpa',r'@gmail[.]com','/srv/'+'lxc/',
 r'-----BEGIN PRIVATE KEY',r'github_pat_[A-Za-z0-9_]{25,}',r'ghp_[A-Za-z0-9]{25,}']]
bad=[]
for name in tracked:
 if not name or name=='tests/privacy.py':continue
 f=base/name
 if f.is_file() and f.stat().st_size<500_000 and any(p.search(f.read_text(errors='replace')) for p in patterns):
  bad.append(name)
assert not bad,('PRIVATE_DATA',bad)
names=json.loads((base/'tests/tools.json').read_text())
digest=json.loads((base/'tests/schema-sha256.json').read_text())
assert len(names)==len(set(names))==9 and set(names)==set(digest) and all(len(x)==64 for x in digest.values())
ET.parse(base/'docs/logo.svg');ET.parse(base/'docs/tools.svg')
print('TRADINGAGENTS_NINE_TOOLS_PUBLIC_PRIVACY_CHECK_PASS')
