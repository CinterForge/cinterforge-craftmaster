#!/usr/bin/env python3
"""Make the shared Xcode scheme follow this checkout (no source modifications)."""
from pathlib import Path
import os
import xml.etree.ElementTree as ET

root = Path(__file__).resolve().parent.parent
scheme = root / 'CinterForgeCraftMaster.xcodeproj/xcshareddata/xcschemes/Candlewood Debug.xcscheme'
if not scheme.exists():
    raise SystemExit(f'Missing Xcode scheme: {scheme} (unzip at repository root)')
root = root.resolve()
builds = root.parent / 'Builds'
world = Path.home() / 'Library/Application Support/minecraft/saves/Candlewood (Candlewood)'
xml = ET.parse(scheme)
launch = xml.find('.//LaunchAction')
if launch is None:
    raise SystemExit('No Xcode LaunchAction in scheme')
launch.set('customWorkingDirectory',str(root))
exe=launch.find('PathRunnable')
if exe is None:
    raise SystemExit('No PathRunnable')
exe.set('FilePath',str(builds/'Applications/CinterForgeCraftMaster/Intermediates/XcodeDebug/CinterForgeCraftMaster'))
arguments=['convert','--world',str(world),'--dimensions','all','--data-dir',str(world.parent/'CinterForge/ReferenceData/Runtime/mac/data')]
args=launch.find('CommandLineArguments')
if args is None:
    args=ET.SubElement(launch,'CommandLineArguments')
args.clear()
for value in arguments:
    ET.SubElement(args,'CommandLineArgument',{'argument':value,'isEnabled':'YES'})
ET.indent(xml,space='  ')
xml.write(scheme,encoding='utf-8',xml_declaration=True)
print(f'Xcode project: {root / "CinterForgeCraftMaster.xcodeproj"}')
print(f'Debug executable: {exe.attrib["FilePath"]}')
print(f'Candlewood source: {world} [{"found" if world.is_dir() else "MISSING"}]')
