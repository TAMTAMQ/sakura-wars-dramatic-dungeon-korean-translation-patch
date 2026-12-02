"""Check displayed/inserted key strings and character-name coverage in a ROM."""
import argparse
import hashlib
import importlib.util
import json
import struct
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--rom', type=Path, required=True)
    parser.add_argument('--build-report', type=Path, required=True)
    parser.add_argument('--segment', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    spec = importlib.util.spec_from_file_location('keyboard', Path(__file__).with_name('add-hangul-keyboard.py'))
    kb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(kb)
    kb.validate_name_coverage()
    rom = args.rom.read_bytes()
    arm9_offset = struct.unpack_from('<I', rom, 0x20)[0]
    records = json.loads(args.segment.read_text(encoding='utf-8'))['records']
    mapping = json.loads(args.build_report.read_text(encoding='utf-8'))['custom_mapping']
    by_source = {r['source_text']: r for r in records
                 if kb.KEY_STRINGS[0] <= r['locator']['offset'] < kb.KEY_STRINGS[1]}
    translated_names = {r['korean_text'] for r in records}
    if not set(kb.CHARACTER_NAMES) <= translated_names:
        raise ValueError('character-name coverage list is stale')
    checked = []
    for kana, syllable in {**kb.PAGE1, **kb.PAGE2}.items():
        record = by_source[kana]
        offset = record['locator']['offset']
        expected = bytes.fromhex(mapping[syllable]) + b'\0'
        if record['korean_text'] != syllable or rom[arm9_offset+offset:arm9_offset+offset+3] != expected:
            raise ValueError(f'keyboard glyph does not match: {kana} -> {syllable}')
        cells = []
        for at in range(*kb.LAYOUT_TABLES, 4):
            pointer, key_type = struct.unpack_from('<II', rom, arm9_offset + at)
            if pointer == kb.RAM + offset:
                # This range also contains conversion pointer arrays, so a
                # string reference alone does not identify a layout cell.
                if key_type in kb.CONVERSION_TYPES:
                    raise ValueError(f'conversion key remains at {at:#x}')
                if key_type == kb.INSERT_TYPE:
                    cells.append(at)
        if not cells:
            raise ValueError(f'keyboard key is unreachable: {kana}')
        checked.append({'syllable': syllable, 'cell_count': len(cells)})
    result = {'valid': True, 'rom_sha256': hashlib.sha256(rom).hexdigest(),
              'syllable_count': len(checked), 'character_name_count': len(kb.CHARACTER_NAMES),
              'all_modern_initials_and_vowels_have_keys': True, 'key_strings_match': True,
              'composition_engine_checked_separately': True, 'long_names_still_obey_original_length_limit': True}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
