#!/usr/bin/env python3
"""Cache public Libretro cover artwork on the Mac; never download games."""
import concurrent.futures
import argparse
import json
import posixpath
import re
import struct
import unicodedata
import urllib.parse
import urllib.request
import time
import zipfile
from pathlib import Path
import library

ROOT=Path(__file__).resolve().parent.parent
REPOS={
 'nes':'Nintendo_-_Nintendo_Entertainment_System',
 'snes':'Nintendo_-_Super_Nintendo_Entertainment_System',
 'megadrive':'Sega_-_Mega_Drive_-_Genesis',
 'gb':'Nintendo_-_Game_Boy','gbc':'Nintendo_-_Game_Boy_Color',
 'gba':'Nintendo_-_Game_Boy_Advance','n64':'Nintendo_-_Nintendo_64',
 'psx':'Sony_-_PlayStation',
}

def title_key(title):
 title=re.sub(r'\([^)]*\)|\[[^]]*\]','',title)
 title=re.sub(r',\s*The\b','',title,flags=re.I)
 title=re.sub(r'^The\s+','',title,flags=re.I)
 title=unicodedata.normalize('NFKD',title).encode('ascii','ignore').decode()
 return re.sub('[^a-z0-9]','',title.lower())

def png_valid(data):
 if len(data)<33 or data[:8]!=b'\x89PNG\r\n\x1a\n' or data[12:16]!=b'IHDR':return False
 width,height=struct.unpack('>II',data[16:24])
 return 0<width<=4096 and 0<height<=4096

def fetch(url,limit=12*1024*1024):
 request=urllib.request.Request(url,headers={'User-Agent':'GLUA-Retro-Arcade'})
 for attempt in range(3):
  try:
   with urllib.request.urlopen(request,timeout=45) as response:data=response.read(limit+1)
   break
  except OSError:
   if attempt==2:raise
   time.sleep(1)
 if len(data)>limit:raise ValueError('Download demasiado grande')
 return data

def cover_paths(system):
 path=ROOT/'cache/artwork/trees'/f'{system}.json'
 if not path.exists():
  path.parent.mkdir(parents=True,exist_ok=True)
  api=f'https://api.github.com/repos/libretro-thumbnails/{REPOS[system]}/git/trees/'
  root=json.loads(fetch(api+'master'))
  sha=next(f['sha'] for f in root['tree'] if f['path']=='Named_Boxarts')
  tree=json.loads(fetch(api+sha,64*1024*1024))
  for entry in tree['tree']:entry['path']='Named_Boxarts/'+entry['path']
  path.write_text(json.dumps(tree))
 tree=json.loads(path.read_text())
 if tree.get('truncated'):raise ValueError('Índice incompleto: não adivinhar correspondências')
 return [f['path'] for f in tree.get('tree',[]) if f['path'].startswith('Named_Boxarts/') and f['path'].endswith('.png')]

def choose_cover(game,paths,aliases):
 names=[game['title'],Path(game['source']).stem,*aliases.get(game['system']+'/'+game['title'],[])]
 keys={title_key(n) for n in names}
 candidates=[p for p in paths if title_key(Path(p).stem) in keys]
 # Prefer the supplied ROM's region. Artwork never changes the ROM edition.
 source=game['source'].lower()
 region='Europe' if '(europe)' in source or '(e)' in source else 'Japan' if '(j)' in source or '(japan)' in source else 'USA'
 return min(candidates,key=lambda p:(bool(re.search(r'\((?:Demo|Beta|Proto|Kiosk|Sample)',p,re.I)),region not in p,'World' not in p,len(p),p)) if candidates else None

def download_cover(repo,match,paths):
 """Git symlinks are returned as text by raw.githubusercontent.com."""
 for _ in range(5):
  url='https://raw.githubusercontent.com/libretro-thumbnails/'+repo+'/master/'+urllib.parse.quote(match)
  data=fetch(url)
  if png_valid(data):return data,url
  if len(data)>1024:break
  target=posixpath.normpath(posixpath.join(posixpath.dirname(match),data.decode('utf-8').strip()))
  if target not in paths:break
  match=target
 raise ValueError('PNG inválido ou referência de capa inválida')

def make_bundle():
 source=ROOT/'build/shared'
 files=sorted((source/'roms').glob('*/gamelist.xml'))+sorted((source/'roms').glob('*/images/*.png'))
 if not any(p.suffix=='.png' for p in files):raise ValueError('Executar o scraping e ./prepare.sh primeiro.')
 target=ROOT/'build/capas-batocera.zip'
 with zipfile.ZipFile(target,'w',compression=zipfile.ZIP_DEFLATED) as archive:
  for path in files:archive.write(path,path.relative_to(source).as_posix())
  archive.writestr('LE-ME.txt','Capas e listas para a biblioteca GLUA. Sem ROMs, BIOS ou credenciais.\nFaz uma cópia dos gamelist.xml existentes antes de atualizar (incluem favoritos/metadados locais).\nCopia o conteúdo de roms/ sobre SHARE/roms/, preservando as restantes pastas e ficheiros. Não apagues ROMs nem saves.\nNo Batocera: Game Settings > Update Games Lists. Não é necessário SSH nem regravar o cartão.\nCapas: https://github.com/libretro-thumbnails/libretro-thumbnails\n')
 print('Pacote só de capas/listas:',target)

def main():
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('--bundle-only',action='store_true',help='Empacotar capas/listas já preparadas, sem rede')
 args=parser.parse_args()
 if args.bundle_only:make_bundle();return
 report=json.loads((ROOT/'build/readiness.json').read_text())
 settings=json.loads((ROOT/'config/artwork.json').read_text())
 cache=ROOT/'cache/artwork';cache.mkdir(parents=True,exist_ok=True)
 index_path=cache/'index.json'
 index=json.loads(index_path.read_text()) if index_path.exists() else {}
 overrides=settings.get('source_systems',{})
 systems={overrides.get(game['system']+'/'+game['title'],game['system']) for game in report['games'] if game['system'] in REPOS}
 paths={};errors=[]
 for system in sorted(systems):
  try:paths[system]=cover_paths(system)
  except Exception as error:errors.append(system+': '+str(error))
 def download(game):
  key=game['system']+'/'+game['sha256']
  target=cache/game['system']/(game['sha256']+'.png')
  previous=index.get(key,{})
  source_system=overrides.get(game['system']+'/'+game['title'],game['system'])
  match=choose_cover(game,paths.get(source_system,[]),settings.get('aliases',{}))
  if not match:return key,None,game['title']+' ('+game['system']+'): sem correspondência exata'
  if previous.get('title')==Path(match).stem and target.exists() and png_valid(target.read_bytes()) and library.digest(target)==previous.get('sha256'):
   return key,previous,None
  try:
   data,url=download_cover(REPOS[source_system],match,paths[source_system])
   target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
   return key,dict(image=target.relative_to(cache).as_posix(),sha256=library.digest(target),url=url,title=Path(match).stem),None
  except Exception as error:return key,None,game['title']+': '+str(error)
 with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
  for key,value,error in pool.map(download,report['games']):
   if value:index[key]=value
   if error:errors.append(error)
 index_path.write_text(json.dumps(index,ensure_ascii=False,indent=2)+'\n')
 included=sum(g['system']+'/'+g['sha256'] in index for g in report['games'])
 result=dict(source='Libretro thumbnails (public cover images only)',included=included,total=len(report['games']),missing=errors)
 (ROOT/'build/artwork-report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
 print(f'Capas em cache: {included}/{len(report["games"])}. ROMs/BIOS não alteradas.')
 for error in errors:print(error)
 print('Executar ./prepare.sh para incluir as capas no master. Sem downloads durante a preparação ou no Pi.')

if __name__=='__main__':main()
