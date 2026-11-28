#!/usr/bin/env python3
"""macOS external removable WHOLE disks only; no automatic target selection."""
import argparse
import fcntl
import json
import os
import plistlib
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent

def diskinfo(identifier):
 return plistlib.loads(subprocess.check_output(['diskutil','info','-plist',identifier]))
def eligible(info):
 # Current macOS uses WholeDisk; accept the older Whole spelling too.
 return (info.get('WholeDisk',info.get('Whole')) is True and info.get('Whole',True) is not False and info.get('Internal') is False
  and (info.get('RemovableMedia') is True or info.get('Removable') is True)
  and info.get('VirtualOrPhysical','Physical')=='Physical'
  and info.get('DeviceLocation','External')=='External'
  and re.fullmatch(r'disk\d+',info.get('DeviceIdentifier','')) is not None
  and info.get('TotalSize',0)>0)
def listing():
 data=plistlib.loads(subprocess.check_output(['diskutil','list','-plist','external','physical']))
 rows=[]
 for identifier in data.get('WholeDisks',[]):
  info=diskinfo(identifier)
  if eligible(info):rows.append(info)
 return rows

def show_storage(plan):
 print(f"Imagem a gravar: {plan['image_bytes']} bytes ({plan['image_bytes']/1e9:.2f} GB); mínimo do master: {plan['minimum_card_bytes']} bytes.")
 print(f"Userdata total: {plan['userdata_bytes']/1e9:.2f} GB; livre estimado: {plan['estimated_free_bytes']/1e9:.2f} GB; fora das partições: {plan['unused_card_bytes']} bytes.")

def compare_written_streams(source,card,fat_start,fat_end):
 """Require identical partition table and userdata; report FAT differences."""
 position=0;fat_changed=False
 while True:
  expected=source.read(4194304)
  if not expected:break
  actual=card.read(len(expected))
  if len(actual)!=len(expected):raise ValueError('Leitura incompleta do cartão.')
  if expected!=actual:
   left=max(0,min(len(expected),fat_start-position))
   right=max(0,min(len(expected),fat_end-position))
   if left>=right or expected[:left]!=actual[:left] or expected[right:]!=actual[right:]:
    raise ValueError(f'Verificação falhou fora da FAT, bloco em {position}; não utilizar cartão.')
   fat_changed=True
  position+=len(expected)
 return position,fat_changed

def verify_written(image,card):
 from master import partitions,tool
 from library import digest
 first,_=partitions(image)
 with image.open('rb') as source,card.open('rb') as device:
  count,changed=compare_written_streams(source,device,first['start'],first['start']+first['size'])
 if changed:
  # macOS can create Spotlight/fseventsd files immediately after flashing.
  # Never ignore FAT changes without checking EVERY original file's contents.
  print('FAT alterada pelo sistema: a comparar todos os ficheiros originais...',flush=True)
  files=subprocess.check_output([tool('mdir'),'-b','-/','-a','-i',f'{image}@@{first["start"]}','::/'],text=True).splitlines()
  with tempfile.TemporaryDirectory(prefix='glua-fat-check-',dir=image.parent) as folder:
   for name in files:
    if name.endswith('/'):continue
    hashes=[]
    for index,path in enumerate((image,card)):
     extracted=Path(folder)/str(index)
     subprocess.run([tool('mcopy'),'-o','-i',f'{path}@@{first["start"]}',name,str(extracted)],check=True,stdout=subprocess.DEVNULL)
     hashes.append(digest(extracted))
    if hashes[0]!=hashes[1]:raise ValueError('Ficheiro FAT diferente no cartão: '+name)
  print('Todos os ficheiros FAT conferem; tabela de partições e userdata idênticos.',flush=True)
 print('Bytes verificados:',count,flush=True)

def main():
 p=argparse.ArgumentParser();p.add_argument('--dry-run',action='store_true');p.add_argument('--disk');p.add_argument('--fill-card',action='store_true',help='Expandir uma cópia temporária offline para a capacidade real do cartão');a=p.parse_args()
 if sys.platform!='darwin':sys.exit('A gravação só é suportada no macOS.')
 rows=listing()
 print('Discos físicos externos removíveis elegíveis:')
 for d in rows:print(f"/dev/{d['DeviceIdentifier']} · {d.get('MediaName',d.get('IORegistryEntryName','?'))} · {d['TotalSize']/1e9:.2f} GB")
 if not rows:print('Nenhum cartão elegível. Leitores que não sinalizem suporte removível são recusados.')
 image=ROOT/'cache/master/glua-arcade-pi3bplus.img';metadata=ROOT/'cache/master/master.json'
 if a.dry_run:
  print('DRY RUN: master comum Pi 3B+, sem escolha de estação nem deployment.')
  if metadata.exists():
   record=json.loads(metadata.read_text());print('Master:',record['image_size'],'bytes; capacidade mínima:',record['minimum_card_bytes'],'bytes; jogos:',len(record['games']))
   print('Userdata:',record.get('userdata_bytes',0),'bytes; livre:',record.get('free_userdata_bytes',0),'bytes')
   if a.disk:
    identifier=a.disk.removeprefix('/dev/')
    if identifier not in {d['DeviceIdentifier'] for d in rows}:sys.exit('Disco recusado.')
    from master import storage_plan
    plan=storage_plan(record,diskinfo(identifier)['TotalSize'],a.fill_card)
    print('Plano sem escrita (espaço livre sujeito aos metadados da expansão):');show_storage(plan)
  else:print('Executar ./prepare.sh para construir o master.')
  print('Modo:', 'expandir cópia para o cartão' if a.fill_card else 'compacto, reutilizar master sem alterações')
  print('Seleção explícita → validar disco e SHA-256 do master → confirmação → desmontar → gravar → comparar todos os bytes → ejetar.')
  return
 if not rows:sys.exit('Liga um cartão e repete.')
 if not image.exists() or not metadata.exists():sys.exit('Executa ./prepare.sh primeiro.')
 with (metadata.parent/'build.lock').open('a') as lock:
  try:fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
  except BlockingIOError:sys.exit('Master está a ser preparado; espera que ./prepare.sh termine.')
  record=json.loads(metadata.read_text())
  from library import digest
  from master import partitions,storage_plan,expand_image
  if not record.get('ready_to_flash') or image.stat().st_size!=record['image_size'] or record['minimum_card_bytes']!=image.stat().st_size:sys.exit('Metadados do master inválidos; repetir ./prepare.sh.')
  manifest=ROOT/'build/shared-manifest.json'
  if not manifest.exists() or digest(manifest)!=record.get('manifest_sha256'):sys.exit('Manifesto não corresponde ao master; executa ./prepare.sh.')
  print('A verificar SHA-256 do master reutilizável...')
  if digest(image)!=record['sha256']:sys.exit('Master corrompido; repetir ./prepare.sh.')
  partitions(image)
  print(f"Master: {image.stat().st_size} bytes; {len(record['games'])} jogos. A mesma imagem serve todas as placas e estações.")
  if 'performance_revision' in record:print(f"Perfil Pi 3 revisão {record['performance_revision']} incluído; sem atualização adicional após gravar.")
  if not record.get('library_complete',record['event_ready']):print('ATENÇÃO: biblioteca incompleta. Consulta build/master-readiness.json antes do evento.')
  identifier=(a.disk or input('Identificador completo do disco (ex.: disk4): ')).removeprefix('/dev/')
  if identifier not in {d['DeviceIdentifier'] for d in rows}:sys.exit('Disco recusado.')
  original=diskinfo(identifier)
  if not eligible(original) or original['TotalSize']<record['minimum_card_bytes']:sys.exit('Disco recusado ou capacidade real insuficiente.')
  plan=storage_plan(record,original['TotalSize'],a.fill_card)
  show_storage(plan)
  with tempfile.TemporaryDirectory(prefix='glua-card-',dir=metadata.parent) as temporary:
   write_image=image
   if a.fill_card and plan['image_bytes']>record['image_size']:
    write_image=Path(temporary)/'card.img'
    with (Path(temporary)/'expand.log').open('w') as log:
     expanded=expand_image(image,write_image,original['TotalSize'],json.loads(manifest.read_text()),record,log)
    print(f"Cópia verificada: {expanded['image_bytes']} bytes; userdata livre: {expanded['free_userdata_bytes']/1e9:.2f} GB; espaço de alinhamento no userdata: {expanded['userdata_padding_bytes']} bytes.")
   print(f"TODOS OS DADOS DE /dev/{identifier} ({original.get('MediaName','?')}, {original['TotalSize']/1e9:.2f} GB) SERÃO APAGADOS.")
   confirmation=f'APAGAR {identifier}'
   if input(f'Escreve exatamente {confirmation}: ')!=confirmation:sys.exit('Cancelado.')
   subprocess.run(['sudo','-v'],check=True)
   current=diskinfo(identifier)
   fingerprint=('DeviceIdentifier','TotalSize','MediaName','DiskUUID','DeviceTreePath','BusProtocol')
   if not eligible(current) or any(current.get(k)!=original.get(k) for k in fingerprint):sys.exit('O disco mudou; operação cancelada.')
   subprocess.run(['diskutil','unmountDisk','/dev/'+identifier],check=True)
   subprocess.run(['sudo','dd','if='+str(write_image),'of=/dev/r'+identifier,'bs=4m'],check=True)
   subprocess.run(['sync'],check=True)
   subprocess.run(['diskutil','unmountDisk','/dev/'+identifier],check=True)
   code='import sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from flash import verify_written; verify_written(Path(sys.argv[2]),Path(sys.argv[3]))'
   subprocess.run(['sudo',sys.executable,'-c',code,str(ROOT/'scripts'),str(write_image),'/dev/r'+identifier],check=True)
   subprocess.run(['diskutil','eject','/dev/'+identifier],check=True)
   print('Cartão verificado e ejetado. Insere em qualquer Pi 3B+ e liga. Sem deployment ou ligação de rede.')
if __name__=='__main__':
 try:main()
 except (OSError,ValueError,subprocess.CalledProcessError) as e:sys.exit(str(e))
