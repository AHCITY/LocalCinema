"""Report compiled framework references newer than minSdk; guards need manual review."""
import struct
from pathlib import Path
import xml.etree.ElementTree as ET
root=Path(__file__).resolve().parents[1]
api=ET.parse(root.parents[2]/'.android-tools/sdk/platforms/android-35/data/api-versions.xml').getroot()
classes={c.get('name'):c for c in api.findall('class')}
def since(owner,name,kind,visited=None):
 visited=set() if visited is None else visited
 if owner in visited or owner not in classes:return None
 visited.add(owner);c=classes[owner];base=int(c.get('since','1'))
 for member in c.findall(kind):
  if member.get('name')==name:return max(base,int(member.get('since',str(base))))
 levels=[]
 for parent in c.findall('extends')+c.findall('implements'):
  value=since(parent.get('name'),name,kind,visited.copy())
  if value is not None:levels.append(value)
 return max(base,min(levels)) if levels else None
findings=set()
for file in (root/'build/debug/classes').rglob('*.class'):
 data=file.read_bytes();pos=8
 def read(fmt):
  global pos
  n=struct.calcsize(fmt);v=struct.unpack_from(fmt,data,pos);pos+=n;return v[0] if len(v)==1 else v
 count=read('>H');pool=[None]*count;i=1
 while i<count:
  tag=read('>B')
  if tag==1:n=read('>H');pool[i]=(tag,data[pos:pos+n].decode('utf-8',errors='replace'));pos+=n
  elif tag in (7,8,16,19,20):pool[i]=(tag,read('>H'))
  elif tag in (9,10,11,12,18):pool[i]=(tag,*read('>HH'))
  elif tag in (3,4):pos+=4
  elif tag in (5,6):pos+=8;i+=1
  elif tag==15:pos+=3
  else:raise ValueError(tag)
  i+=1
 for row in pool:
  if row is None or row[0] not in (9,10,11):continue
  owner=pool[pool[row[1]][1]][1];member=pool[row[2]];name=pool[member[1]][1];descriptor=pool[member[2]][1]
  kind='field' if row[0]==9 else 'method';signature=name if kind=='field' else name+descriptor
  level=since(owner,signature,kind)
  if level is not None and level>14:findings.add((file.name,level,owner,signature))
for row in sorted(findings):print('API %s | %s | %s.%s'%(row[1],row[0],row[2],row[3]))
print(f'{len(findings)} references above minSdk 14; inspect guards. This is not a runtime compatibility test.')
