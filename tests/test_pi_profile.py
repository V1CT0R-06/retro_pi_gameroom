import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import pi_profile
import optimize_card

class PiProfileTests(unittest.TestCase):
 def test_shared_menu_defaults_preserve_other_settings_and_require_valid_bios(self):
  tree=ET.fromstring('<config><bool name="ParseGamelistOnly" value="true"/><string name="ThemeSet" value="old"/><bool name="CheckBiosesAtLaunch" value="true"/></config>')
  pi_profile.configure_menu(tree,False)
  self.assertEqual(tree.find('*[@name="CheckBiosesAtLaunch"]').get('value'),'true')
  pi_profile.configure_menu(tree,True)
  before=ET.tostring(tree)
  pi_profile.configure_menu(tree,True)
  self.assertEqual(ET.tostring(tree),before)
  for name,value in {'ThemeSet':'es-theme-carbon','TransitionStyle':'instant','EnableSounds':'true','CheckBiosesAtLaunch':'false','ParseGamelistOnly':'true'}.items():
   entries=tree.findall('*[@name="'+name+'"]')
   self.assertEqual(len(entries),1)
   self.assertEqual(entries[0].get('value'),value)
 def test_repeated_directory_setup_keeps_ext4_consistent(self):
  try:
   debugfs=optimize_card.master.tool('debugfs')
   mkfs=optimize_card.master.tool('mkfs.ext4')
   fsck=optimize_card.master.tool('e2fsck')
  except ValueError as error:
   self.skipTest(str(error))
  with tempfile.TemporaryDirectory() as folder:
   image=Path(folder)/'fixture.ext4'
   with image.open('wb') as stream:stream.truncate(32*1024*1024)
   subprocess.run([mkfs,'-F','-q',str(image)],check=True,capture_output=True)
   subprocess.run([debugfs,'-w','-R','mkdir /system',str(image)],check=True,capture_output=True)
   with (Path(folder)/'debug.log').open('w') as log:
    commands=optimize_card.missing_directory_commands(image,['/system/services'],log)
    self.assertEqual(commands,['mkdir '+optimize_card.master.quote('/system/services')])
    for command in commands:
     subprocess.run([debugfs,'-w','-R',command,str(image)],check=True,capture_output=True)
    for repeat in range(2):
     self.assertEqual(optimize_card.missing_directory_commands(image,['/system/services'],log),[])
    source=Path(folder)/'plain-file';source.write_text('not a directory')
    subprocess.run([debugfs,'-w','-R','write '+optimize_card.master.quote(source)+' /system/file',str(image)],check=True,capture_output=True)
    with self.assertRaisesRegex(ValueError,'Esperada uma pasta'):
     optimize_card.missing_directory_commands(image,['/system/file'],log)
   checked=subprocess.run([fsck,'-f','-n',str(image)],capture_output=True,text=True)
   self.assertEqual(checked.returncode,0,checked.stdout+checked.stderr)
 def test_profile_uses_available_snes_core_and_native_n64_counter(self):
  values=pi_profile.settings(ROOT)
  self.assertEqual(values['snes.core'],'snes9x_next')
  self.assertEqual(values['global.showFPS'],'1')
  self.assertEqual(values['n64.showFPS'],'0')
  self.assertEqual(values['n64.mupen64plus.Video-Glide64mk2.show_fps'],'7')
  self.assertEqual(values['es.resolution'],'1920x1080')
  self.assertEqual(values['snes.videomode'],'max-1280x720')
  self.assertEqual(values['psx.neon_enhancement'],'disabled')
  self.assertEqual(values['psx.gfxbackend'],'gl')
  self.assertFalse(any('overclock' in key and value not in ('disabled','0','10 MHz (Default)') for key,value in values.items()))
 def test_every_available_system_has_explicit_core_and_lightweight_options(self):
  values=pi_profile.settings(ROOT)
  expected={'nes':'fceumm','megadrive':'genesisplusgx','gb':'gambatte','gbc':'gambatte','gba':'mgba','psx':'pcsx_rearmed','fbneo':'fbneo','snes':'snes9x_next'}
  for system,core in expected.items():
   self.assertEqual(values[system+'.core'],core)
   self.assertEqual(values[system+'.showFPS'],'1')
   self.assertEqual(values[system+'.rewind'],'0')
   self.assertEqual(values[system+'.runahead'],'0')
   self.assertEqual(values[system+'.shaderset'],'none')
   self.assertEqual(values[system+'.retroarch.video_frame_delay'],'0')
  self.assertEqual(values['gba.retroarchcore.mgba_idle_optimization'],'Remove Known')
  self.assertEqual(values['psx.retroarchcore.pcsx_rearmed_drc'],'enabled')
  self.assertEqual(values['psx.retroarchcore.pcsx_rearmed_spu_thread'],'disabled')
  self.assertNotIn('psx.retroarchcore.pcsx_rearmed_gpu_thread_rendering',values)
 def test_bezel_profile_removes_only_stale_forced_none_and_keeps_game_override(self):
  values=pi_profile.settings(ROOT)
  self.assertEqual(values['global.bezel'],'consoles')
  self.assertNotIn('snes.bezel',values)
  old='snes.bezel=none\npsx.bezel=none\ngb.bezel=custom\n'
  updated=pi_profile.patch_config(old,values)
  self.assertNotIn('snes.bezel=none',updated);self.assertNotIn('psx.bezel=none',updated)
  self.assertIn('gb.bezel=custom',updated)
  doom='snes["Doom (USA).sfc"].'
  self.assertEqual(values[doom+'core'],'snes9x_next')
  self.assertEqual(values[doom+'videomode'],'max-640x480')
  self.assertEqual(values[doom+'2010_overclock_superfx'],'10 MHz (Default)')
  self.assertFalse(any('Super Mario Kart' in key for key in values))
 def test_bios_import_uses_content_not_source_filename(self):
  import tempfile,hashlib
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);(root/'bios').mkdir();(root/'config').mkdir()
   good=b'X'*524288;wrong=b'Y'*524288
   (root/'config/bios.json').write_text(json.dumps({'psx':{'scph5501.bin':hashlib.md5(good).hexdigest()}}))
   original=root/'bios/Another-Name.BIN';original.write_bytes(good)
   (root/'bios/scph5501.bin').write_bytes(wrong)
   found=pi_profile.psx_bios_files(root)
   self.assertEqual(found,{'scph5501.bin':original})
   self.assertEqual(original.read_bytes(),good)
 def test_config_merge_is_repeatable_preserves_wifi_and_other_options(self):
  text='# keep\nwifi.ssid=Test\nsnes.core=old\nsnes.core=duplicate\nunrelated=value\n'
  values=pi_profile.settings(ROOT)
  updated=pi_profile.patch_config(text,values)
  self.assertEqual(updated,pi_profile.patch_config(updated,values))
  self.assertIn('wifi.ssid=Test\n',updated);self.assertIn('unrelated=value\n',updated)
  self.assertEqual(updated.count('snes.core='),1)
 def test_audio_service_keeps_existing_services_and_is_not_duplicated(self):
  text='system.services=custom_service ssh_helper\n'
  updated=pi_profile.enable_audio_service(text)
  self.assertEqual(updated,pi_profile.enable_audio_service(updated))
  self.assertIn('system.services=custom_service ssh_helper glua_hdmi_audio\n',updated)
 def test_select_hotkey_copies_real_mapping_without_changing_buttons(self):
  xml=b'<inputList><inputConfig type="joystick" deviceGUID="real-guid"><input name="select" type="button" id="6" value="1"/><input name="start" type="button" id="7" value="1"/><input name="hotkey" type="button" id="10" value="1"/></inputConfig><inputConfig type="keyboard"><input name="hotkey" type="key" id="1" value="1"/></inputConfig></inputList>'
  result,count,skipped=pi_profile.select_hotkey(xml)
  self.assertEqual((count,skipped),(1,0));tree=ET.fromstring(result)
  controller=tree.find('inputConfig[@type="joystick"]')
  self.assertEqual(controller.get('deviceGUID'),'real-guid')
  self.assertEqual(controller.find('input[@name="hotkey"]').get('id'),'6')
  self.assertEqual(controller.find('input[@name="start"]').get('id'),'7')
  self.assertEqual(tree.find('inputConfig[@type="keyboard"]/input').get('id'),'1')
  self.assertEqual(result,pi_profile.select_hotkey(result)[0])
 def test_missing_select_never_invents_a_button_number(self):
  xml=b'<inputList><inputConfig type="joystick" deviceGUID="unknown"><input name="hotkey" type="button" id="10" value="1"/></inputConfig></inputList>'
  result,count,skipped=pi_profile.select_hotkey(xml)
  self.assertEqual((count,skipped),(0,1))
  self.assertEqual(ET.fromstring(result).find('inputConfig/input').get('id'),'10')
 def test_dry_run_never_invokes_disk_or_privileged_tools(self):
  with patch.object(sys,'argv',['optimize_card.py','--dry-run']),patch.object(optimize_card.subprocess,'run') as run,patch.object(optimize_card.flash,'listing') as listing,patch('sys.stdout',new_callable=io.StringIO):
   optimize_card.main();run.assert_not_called();listing.assert_not_called()
 def test_rejects_disk_identifier_not_in_removable_list(self):
  with patch.object(optimize_card.flash,'listing',return_value=[]):
   with self.assertRaises(ValueError):optimize_card.choose_disk('disk0')
