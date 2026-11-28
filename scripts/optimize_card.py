#!/usr/bin/env python3
"""Update only Pi settings/controllers/audio on an existing Batocera card."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
import flash
import library
import master
import pi_profile

ROOT=Path(__file__).resolve().parent.parent

def missing_directory_commands(filesystem,names,log):
 commands=[]
 for name in names:
  output=subprocess.check_output([master.tool('debugfs'),'-R','stat '+master.quote(name),str(filesystem)],stderr=log,text=True)
  if 'Inode:' not in output:commands.append('mkdir '+master.quote(name))
  elif 'Type: directory' not in output:raise ValueError('Esperada uma pasta: '+name)
 return commands

def choose_disk(identifier):
 rows=flash.listing()
 for row in rows:print(f"{row['DeviceIdentifier']} · {row.get('MediaName','?')} · {row['TotalSize']/1e9:.2f} GB",flush=True)
 if not rows:raise ValueError('Nenhum cartão externo removível detetado.')
 if not identifier:identifier=input('Identificador do cartão a atualizar: ').removeprefix('/dev/')
 if identifier not in {d['DeviceIdentifier'] for d in rows}:raise ValueError('Disco recusado.')
 return identifier

def launch(identifier,prepare_only=False,inspect_only=False):
 identifier=choose_disk(identifier)
 work=ROOT/'build/card-performance';work.mkdir(parents=True,exist_ok=True)
 log=work/'update.log';log.write_text('');log.chmod(0o600)
 command='export PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin; cd '+shlex.quote(str(ROOT))+'; '+shlex.quote(sys.executable)+' -u '+shlex.quote(str(Path(__file__).resolve()))+' --disk '+shlex.quote(identifier)+(' --inspect' if inspect_only else '')
 apple=work/'run.applescript';apple.write_text('do shell script '+json.dumps(command)+' with administrator privileges\n')
 if prepare_only:return
 print('A atualizar apenas configurações, sem backups ou reformatação. Autoriza o macOS se pedir.',flush=True)
 with log.open('w') as output:result=subprocess.run(['osascript',str(apple)],stdout=output,stderr=subprocess.STDOUT)
 print(log.read_text(),flush=True)
 if result.returncode:raise ValueError('Atualização não concluída; consultar build/card-performance/update.log.')

def apply(identifier,inspect_only=False):
 if sys.platform!='darwin' or os.geteuid()!=0:raise ValueError('Executar ./update-card.sh no macOS e autorizar o administrador.')
 info=flash.diskinfo(identifier)
 if not flash.eligible(info):raise ValueError('Disco recusado: requer cartão externo físico removível.')
 print('Cartão confirmado:',identifier,info['TotalSize'],'bytes',flush=True)
 subprocess.run(['diskutil','unmountDisk','/dev/'+identifier],check=True)
 raw=Path('/dev/r'+identifier)
 with raw.open('rb') as stream:header=stream.read(512)
 entries=[struct.unpack_from('<B3sB3sII',header,446+16*i) for i in range(4)]
 if header[510:]!=b'\x55\xaa' or [e[2] for e in entries[:2]]!=[12,131] or any(e[5] for e in entries[2:]):raise ValueError('Esperado cartão Batocera FAT32 + ext4.')
 if entries[0][4]!=2048 or entries[0][4]+entries[0][5]!=entries[1][4] or (entries[1][4]+entries[1][5])*512>info['TotalSize']:raise ValueError('Partições fora dos limites.')
 partition=Path('/dev/'+identifier+'s2');part=flash.diskinfo(identifier+'s2')
 if part.get('ParentWholeDisk',part.get('PartOfWhole'))!=identifier or part.get('Internal') is not False:raise ValueError('Partição recusada.')
 with partition.open('rb') as stream:stream.seek(1024);sb=stream.read(1024)
 if sb[56:58]!=b'\x53\xef' or sb[120:136].rstrip(b'\0')!=b'SHARE':raise ValueError('Userdata SHARE não reconhecido.')
 start=entries[0][4]*512
 if master.fat_read(raw,start,'boot/batocera.board').strip()!='bcm2837':raise ValueError('Imagem não é da família Pi 3 bcm2837.')
 boot=master.fat_read(raw,start,'batocera-boot.conf')
 work=ROOT/'build/card-performance';work.mkdir(parents=True,exist_ok=True)
 with (work/'filesystem.log').open('w') as log:
  check=subprocess.run([master.tool('e2fsck'),'-f','-n' if inspect_only else '-p',str(partition)],stdout=log,stderr=log)
  if check.returncode not in ((0,) if inspect_only else (0,1)):raise ValueError('ext4 requer intervenção; operação parada.')
  def read(name):
   return subprocess.check_output([master.tool('debugfs'),'-R','cat '+master.quote(name),str(partition)],stderr=log)
  text=read('/system/batocera.conf').decode()
  if not text.strip():raise ValueError('Configuração do cartão ausente.')
  previous={s.split('=',1)[0].strip():s.split('=',1)[1].strip() for s in text.splitlines() if '=' in s and not s.lstrip().startswith('#')}
  if inspect_only:
   catalog=json.loads(read('/system/glua-library.json'))
   counts={};roms_ok=0;bad=[];covers=0
   for game in catalog['games']:
    system=game['system'];counts[system]=counts.get(system,0)+1
    data=read('/'+game['path'])
    if hashlib.sha256(data).hexdigest()==game['sha256']:roms_ok+=1
    else:bad.append(game['path'])
   for system in counts:
    xml=ET.fromstring(read('/roms/'+system+'/gamelist.xml'))
    for game in xml.findall('game'):
     reference=game.findtext('image')
     if reference and '..' not in Path(reference).parts:
      data=read('/roms/'+system+'/'+reference.removeprefix('./'))
      if data.startswith(b'\x89PNG\r\n\x1a\n'):covers+=1
   expected=json.loads((ROOT/'config/bios.json').read_text())['psx']
   bios={}
   for name,md5 in expected.items():
    data=read('/bios/'+name);bios[name]=len(data)==524288 and hashlib.md5(data).hexdigest()==md5
   es=ET.fromstring(read('/system/configs/emulationstation/es_settings.cfg'))
   preflight=es.find('*[@name="CheckBiosesAtLaunch"]')
   relevant={key:value for key,value in previous.items() if key.endswith('.core') or key in ['es.resolution','global.bezel','global.showFPS','audio.device','audio.volume','wifi.enabled','wifi.country'] or key.startswith('snes["Doom')}
   result=dict(disk=identifier,capacity=info['TotalSize'],games_by_system=counts,games_total=len(catalog['games']),roms_hash_verified=roms_ok,roms_invalid=bad,covers_verified=covers,bios_verified=bios,check_bios_at_launch=preflight.get('value') if preflight is not None else 'default',settings=relevant,read_only=True)
   (work/'inspection.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
   print(json.dumps(result,ensure_ascii=False,indent=2),flush=True)
   print('INSPEÇÃO CONCLUÍDA: sem alteração de ficheiros do cartão.',flush=True)
   return
  diagnostic=read('/system/glua-wifi-diagnostic/result.txt').decode(errors='replace')
  health=[s for s in diagnostic.splitlines() if any(t in s.lower() for t in ['throttled=','under-voltage','undervoltage','voltage normal','vc4','hdmi'])]
  for filename in ['es_launch_stderr.log','es_launch_stdout.log','glua-hdmi-audio.log']:
   recent=read('/system/logs/'+filename).decode(errors='replace')
   health.extend(filename+': '+line for line in recent.splitlines()[-150:] if any(term in line.lower() for term in ['bios','snes9x','throttl','undervolt','hdmi_selected','hdmi_not_found','failed','error']))
  (work/'hardware-observations.txt').write_text('\n'.join(health)+'\n')
  values=pi_profile.settings(ROOT)
  updated=pi_profile.enable_audio_service(pi_profile.patch_config(text,values))
  cfg=work/'batocera.conf';cfg.write_text(updated);cfg.chmod(0o600)
  replacements={'/system/batocera.conf':cfg}
  bios_sources=pi_profile.psx_bios_files(ROOT)
  bios_hashes=json.loads((ROOT/'config/bios.json').read_text())['psx']
  bios_valid=[]
  for name,expected in bios_hashes.items():
   data=bios_sources[name].read_bytes() if name in bios_sources else read('/bios/'+name)
   if len(data)==524288 and hashlib.md5(data).hexdigest()==expected:bios_valid.append(name)
  if not bios_valid:raise ValueError('PS1: falta uma BIOS real válida; o aviso de BIOS não será ocultado.')
  for name,source in bios_sources.items():replacements['/bios/'+name]=source
  print('BIOS PS1 validadas por MD5:',', '.join(bios_valid),flush=True)
  input_path='/system/configs/emulationstation/es_input.cfg'
  controllers=read(input_path)
  fallback=not controllers.strip()
  if fallback:controllers=(ROOT/'cache/runtime/root/usr/share/emulationstation/es_input.cfg').read_bytes()
  mapped,count,skipped=pi_profile.select_hotkey(controllers)
  inputs=work/'es_input.cfg';inputs.write_bytes(mapped);replacements[input_path]=inputs
  es_path='/system/configs/emulationstation/es_settings.cfg';es=read(es_path)
  tree=ET.fromstring(es) if es.strip() else ET.Element('config')
  pi_profile.configure_menu(tree,bios_valid)
  es_file=work/'es_settings.cfg';es_file.write_bytes(ET.tostring(tree,encoding='utf-8',xml_declaration=True));replacements[es_path]=es_file
  service='/system/services/glua_hdmi_audio';replacements[service]=ROOT/'scripts/glua_hdmi_audio'
  # Wi-Fi must also be available before SHARE is mounted (S08connman).
  boot_values={'es.resolution':values['es.resolution']}
  for key in ['wifi.enabled','wifi.ssid','wifi.key','wifi.country']:
   if key in previous:boot_values[key]=previous[key]
  boot_file=work/'batocera-boot.conf';boot_file.write_text(pi_profile.patch_config(boot,boot_values));boot_file.chmod(0o600)
  batch=work/'update.commands';commands=missing_directory_commands(partition,['/system/services'],log)
  for name,source in replacements.items():
   commands+=['rm '+master.quote(name),'write '+master.quote(source)+' '+master.quote(name),'set_inode_field '+master.quote(name)+' uid 0','set_inode_field '+master.quote(name)+' gid 0','set_inode_field '+master.quote(name)+' mode '+('0100755' if name==service else '0100600' if name=='/system/batocera.conf' else '0100644')]
  batch.write_text('\n'.join(commands)+'\n')
  current=flash.diskinfo(identifier)
  if not flash.eligible(current) or any(current.get(k)!=info.get(k) for k in ['TotalSize','MediaName','DeviceTreePath']):raise ValueError('O cartão mudou; cancelado.')
  print('A aplicar perfil Pi 3, FPS, SELECT hotkey e seleção HDMI...',flush=True)
  subprocess.run([master.tool('debugfs'),'-w','-f',str(batch),str(partition)],stdout=log,stderr=log,check=True)
  for name,source in replacements.items():
   if read(name)!=source.read_bytes():raise ValueError('Verificação falhou: '+name)
  subprocess.run([master.tool('mcopy'),'-o','-i',f'{raw}@@{start}',str(boot_file),'::/batocera-boot.conf'],stdout=log,stderr=log,check=True)
  if master.fat_read(raw,start,'batocera-boot.conf')!=boot_file.read_text():raise ValueError('Configuração de vídeo de arranque não conferiu.')
  subprocess.run(['sync'],check=True)
  check=subprocess.run([master.tool('e2fsck'),'-f','-n',str(partition)],stdout=log,stderr=log)
  if check.returncode:raise ValueError('Verificação ext4 falhou.')
  with raw.open('rb') as stream:
   if stream.read(512)!=header:raise ValueError('Tabela de partições diferente.')
  report=dict(psx_video_driver=values.get('psx.gfxbackend'),bios_verified=bios_valid,bios_prelaunch_check='disabled after validating real PCSX BIOS; alternative BIOS list remains accessible',cores={key.removesuffix('.core'):value for key,value in values.items() if key.endswith('.core')},disk=identifier,verified=True,hotkeys_updated=count,profiles_without_select=skipped,used_default_profiles=fallback,previous_snes_core=previous.get('snes.core'),previous_audio_device=previous.get('audio.device'),previous_menu_resolution=previous.get('es.resolution'),new_snes_core=values['snes.core'],hardware_observations=health,physical_fps_and_audio_tested=False)
  subprocess.run(['diskutil','eject','/dev/'+identifier],check=True)
  report['ejected']=True;(work/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
  cfg.unlink();boot_file.unlink();batch.unlink()
  print('ATUALIZADO, VERIFICADO E EJETADO. Perfis com SELECT:',count,'; perfis sem SELECT:',skipped,flush=True)
  print('Jogos, saves, Wi-Fi e capas preservados. Sem backups. FPS e som reais exigem teste no Pi.',flush=True)

def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--disk');parser.add_argument('--launch',action='store_true');parser.add_argument('--prepare-launch',action='store_true');parser.add_argument('--inspect',action='store_true');parser.add_argument('--dry-run',action='store_true');args=parser.parse_args()
 if args.dry_run:
  print('DRY RUN: sem montagem, escrita ou autenticação. Perfil:');print(json.dumps(pi_profile.settings(ROOT),indent=2));return
 if args.prepare_launch:launch(args.disk,prepare_only=True,inspect_only=args.inspect)
 elif args.launch:launch(args.disk,inspect_only=args.inspect)
 elif args.disk:apply(args.disk,inspect_only=args.inspect)
 else:raise ValueError('Usar ./update-card.sh [--disk diskN].')

if __name__=='__main__':
 try:main()
 except (OSError,ValueError,subprocess.CalledProcessError,ET.ParseError) as error:sys.exit(str(error))
