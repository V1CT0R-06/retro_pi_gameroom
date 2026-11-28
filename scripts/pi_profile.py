"""Small, shared configuration transforms for Pi 3 master and card updates."""
import json
import hashlib
from pathlib import Path
import xml.etree.ElementTree as ET

def settings(root):
 config=json.loads((Path(root)/'config/performance.json').read_text())
 values=dict(config['settings'])
 # Explicitly replace old per-system overrides for the main performance knobs.
 for system in ['nes','snes','megadrive','gb','gbc','gba','fbneo','psx']:
  for option in ['videomode','showFPS','video_threaded','shaderset','smooth','integerscale','ratio','rewind','runahead','audio_latency','powermode']:
   values.setdefault(system+'.'+option,values['global.'+option])
  for key,value in {'video_frame_delay_auto':'0','retroarch.video_frame_delay':'0','retroarch.video_hard_sync':'false','retroarch.fps_show':'true','retroarch.audio_enable':'true','retroarch.video_shader_enable':'false'}.items():values.setdefault(system+'.'+key,value)
 games=json.loads((Path(root)/'config/games.json').read_text())
 for game in games:
  override=config.get('game_overrides',{}).get(game['system']+'/'+game['title'])
  if override:
   for file in game.get('files',[]):
    prefix=game['system']+'['+json.dumps(Path(file).name,ensure_ascii=False)+'].'
    values.update({prefix+key:value for key,value in override.items()})
 return values

def patch_config(text,values):
 lines=[]
 for line in text.splitlines():
  key=line.split('=',1)[0].strip()
  if key in values:continue
  # Remove stale per-system bezel=none overrides introduced by our old profile.
  if values.get('global.bezel') not in (None,'none') and key in {system+'.bezel' for system in ['nes','snes','megadrive','gb','gbc','gba','fbneo','psx']} and line.split('=',1)[-1].strip()=='none':continue
  lines.append(line)
 while lines and not lines[-1].strip():lines.pop()
 prefix='\n'.join(lines)
 return (prefix+'\n' if prefix else '')+''.join(f'{key}={value}\n' for key,value in values.items())

def enable_audio_service(text):
 values={line.split('=',1)[0].strip():line.split('=',1)[1].strip() for line in text.splitlines() if '=' in line and not line.lstrip().startswith('#')}
 services=values.get('system.services','').split()
 if 'glua_hdmi_audio' not in services:services.append('glua_hdmi_audio')
 return patch_config(text,{'system.services':' '.join(services)})

def configure_menu(tree,bios_valid):
 """Use the same menu defaults in a new master and an existing card."""
 values=[('string','ThemeSet','es-theme-carbon'),('string','TransitionStyle','instant'),('bool','EnableSounds','true')]
 if bios_valid:values.append(('bool','CheckBiosesAtLaunch','false'))
 for tag,name,value in values:
  for old in list(tree.findall('*[@name="'+name+'"]')):tree.remove(old)
  ET.SubElement(tree,tag,name=name,value=value)

def select_hotkey(xml):
 tree=ET.fromstring(xml);changed=0;skipped=0
 if tree.tag!='inputList':raise ValueError('es_input.cfg inválido')
 for controller in tree.findall('inputConfig[@type="joystick"]'):
  select=controller.find('input[@name="select"]')
  if select is None or select.get('type')!='button' or select.get('id') is None:
   skipped+=1;continue
  for old in list(controller.findall('input[@name="hotkey"]')):controller.remove(old)
  attrs=dict(select.attrib);attrs['name']='hotkey';ET.SubElement(controller,'input',attrs);changed+=1
 return ET.tostring(tree,encoding='utf-8',xml_declaration=True),changed,skipped

def psx_bios_files(root):
 """Find legally supplied BIOS by content, never by an assumed source name."""
 root=Path(root);base=root/'bios'
 expected=json.loads((root/'config/bios.json').read_text())['psx']
 by_hash={value:name for name,value in expected.items()};found={}
 for source in sorted(base.rglob('*')):
  if source.is_file() and not source.name.startswith('.') and source.resolve().is_relative_to(base.resolve()) and source.stat().st_size==524288:
   name=by_hash.get(hashlib.md5(source.read_bytes()).hexdigest())
   if name:found.setdefault(name,source)
 return found
