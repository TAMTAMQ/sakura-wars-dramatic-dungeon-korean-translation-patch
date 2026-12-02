"""Add Hangul composition and all 11,172 syllables to the integrated ROM."""
from pathlib import Path
import argparse
import hashlib
import importlib.util
import json
import math
import re
import struct
import subprocess
from lz10 import compress_glyphs, unpack_glyphs
import capstone
from PIL import ImageFont

ROOT=Path(__file__).resolve().parents[1]
LOAD=0x023c7000
JAMO_ROWS=["ㄱㄴㄷㄹㅁㅂㅅㅇㅈㅊ", "ㅋㅌㅍㅎ ㄲㄸㅃㅆㅉ", "ㅏㅑㅓㅕㅗㅛㅜㅠㅡㅣ",
           "ㅐㅒㅔㅖㅘㅙㅚㅝㅞㅟ", "ㅢ         ", "          "]
JAMO_KEYS=''.join(JAMO_ROWS).replace(' ','')

def sha(data): return hashlib.sha256(data).hexdigest()
def run(args,cwd=None):
    result=subprocess.run([str(x) for x in args],cwd=cwd,capture_output=True,text=True)
    if result.returncode: raise ValueError(result.stdout+result.stderr)
    return result.stdout
def module(name):
    s=importlib.util.spec_from_file_location(name,ROOT/'tools'/f'{name}.py')
    m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m



def full_font(rom,mapping,folder):
    inventory=json.loads((ROOT/'work/nitrofs-inventory.json').read_text(encoding='utf-8'))
    font_id=next(x['file_id'] for x in inventory['files'] if x['path']=='font/LD937714.dat')
    fat=struct.unpack_from('<I',rom,0x48)[0]
    first,last=struct.unpack_from('<II',rom,fat+font_id*8)
    resident=rom[first:last]
    if len(resident)!=66000:raise ValueError('resident font must retain its proven 66,000-byte allocation')
    records={rom[at:at+2]:rom[at+2:at+20] for at in range(first,last,20) if rom[at:at+2]!=b'\0\0'}
    codes={c:bytes.fromhex(v) for c,v in mapping.items()}
    used=set(records)
    # Existing Shift-JIS lead-byte parsing is retained. Additional trail bytes
    # are printable non-whitespace bytes; NUL/control bytes are never emitted.
    frozen=json.loads((ROOT/'assets/fonts/code-map-hangul-ime.json').read_text(encoding='utf-8'))['mapping']
    if any(frozen.get(c)!=code.hex() for c,code in codes.items()):
        raise ValueError('base font codes do not match stable IME mapping')
    characters=[chr(x) for x in range(0xac00,0xd7a4)]+[chr(x) for x in range(0x3131,0x3164)]
    cfg=json.loads((ROOT/'config/font_layout.json').read_text(encoding='utf-8'))
    font_path=ROOT/cfg['hangul_source_candidate']['path']
    if sha(font_path.read_bytes())!=cfg['hangul_source_candidate']['sha256']:
        raise ValueError('Hangul source font hash mismatch')
    raster=cfg['hangul_rasterization'];font=ImageFont.truetype(str(font_path),raster['pixel_size'])
    rasterize=module('build-dev-poc').rasterize
    for char in characters:
        if char not in codes:
            code=bytes.fromhex(frozen[char])
            if code in used:raise ValueError('IME glyph code collides with source')
            codes[char]=code;used.add(code)
            records[code]=rasterize(char,font,raster)
    unicode_codes=b''.join(codes[c] for c in characters)
    (folder/'unicode.bin').write_bytes(unicode_codes)
    packed=bytearray();offsets=[]
    for block in range(19):
        raw=b''.join(records[codes[chr(c)]] for c in range(0xac00+block*588,0xac00+(block+1)*588))
        compressed=compress_glyphs(raw)
        if unpack_glyphs(compressed)!=raw:raise ValueError('glyph compression roundtrip failed')
        offsets.append(len(packed));packed+=compressed
    offsets.append(len(packed))
    (folder/'glyphs.bin').write_bytes(packed)
    (folder/'glyph-offsets.bin').write_bytes(struct.pack('<20I',*offsets))
    (folder/'jamo-glyphs.bin').write_bytes(b''.join(records[codes[chr(c)]] for c in range(0x3131,0x3164)))
    (folder/'keys.bin').write_bytes(b''.join(codes[c]+b'\0\0' for c in JAMO_KEYS)+codes['공']+codes['백']+bytes(4))
    assert len(codes)==len(set(codes.values()))
    return resident,font_id,codes

def roundtrip(armips,folder,data,address,mode,label,llvm):
    decoded=list(capstone.Cs(capstone.CS_ARCH_ARM,mode).disasm(data,address))
    if sum(i.size for i in decoded)!=len(data): raise ValueError(f'undecodable code: {label}')
    lines=[]
    for ins in decoded:
        op=ins.op_str.replace('#','')
        mnemonic=ins.mnemonic
        # armips 0.11 rejects legal ARMv5 halfword register writeback forms.
        # Reassemble these decoded instructions with LLVM's ARM assembler and
        # compare them independently before including their assembled bytes.
        if mode==capstone.CS_MODE_ARM and ins.mnemonic.startswith(('ldrh','ldrsh','strh')) and ('!' in op or re.search(r', -r\d+',op)):
            stem=f'halfword-{ins.address:x}'
            source=folder/(stem+'.S');obj=folder/(stem+'.o');blob=folder/(stem+'.bin')
            source.write_text('.syntax unified\n.cpu arm946e-s\n.arm\n.text\n'+
                              ins.mnemonic+' '+ins.op_str+'\n',encoding='utf-8')
            run([llvm/'clang.exe','--target=armv5te-none-eabi','-mcpu=arm946e-s','-c',source,'-o',obj])
            run([llvm/'llvm-objcopy.exe','-O','binary','--only-section=.text',obj,blob])
            if blob.read_bytes()!=ins.bytes:raise ValueError('halfword instruction roundtrip differs')
            lines.append(f'.incbin "{stem}.bin"')
            continue
        for a,b in [('sb','r9'),('sl','r10'),('fp','r11'),('ip','r12')]:
            op=re.sub(r'\b'+a+r'\b',b,op)
        if mode==capstone.CS_MODE_THUMB:
            if mnemonic=='movs' and re.match(r'r\d+, r\d+$',op):
                mnemonic='lsl';op+=', 0'
            elif mnemonic in {'movs','adds','subs','lsls','lsrs','asrs','ands','orrs','eors',
                              'adcs','sbcs','rors','bics','muls','mvns','negs'}:
                mnemonic=mnemonic[:-1]
        else:
            if mnemonic in {'stm','ldm'}:mnemonic+='ia'
            conditional=re.fullmatch(r'(ldr|str)(b|h|sb|sh)(eq|ne|hs|lo|mi|pl|vs|vc|hi|ls|ge|lt|gt|le)',mnemonic)
            if conditional:
                mnemonic=conditional[1]+conditional[3]+conditional[2]
        lines.append(f'{mnemonic} {op}')
    output=f'roundtrip-{label}.bin';asm=folder/f'roundtrip-{label}.asm'
    asm.write_text(f'.nds\n.create "{output}", {address:#x}\n'+
                   ('.thumb\n' if mode==capstone.CS_MODE_THUMB else '.arm\n')+
                   '\n'.join(lines)+'\n.close\n',encoding='utf-8')
    run([armips,'-erroronwarning',asm],folder)
    if (folder/output).read_bytes()!=data: raise ValueError(f'instruction roundtrip differs: {label}')
    return {'address':hex(address),'bytes':len(data),'instructions':len(decoded),'roundtrip':True}

def build(args):
    folder=args.work_root.resolve();folder.mkdir(parents=True,exist_ok=True)
    before=args.rom.read_bytes();original=args.source.read_bytes()
    if sha(original)!='e6cafe64437080bf5474fa7f9cfec6568b2af7626b65c3ab0d27d30308cec7c4':
        raise ValueError('unsupported source ROM')
    if sha(args.armips.read_bytes())!='02c589ae509a7706bf73d0507949ff722288f1d2deea67a13f33c741bc8696ba':
        raise ValueError('unexpected assembler')
    report=json.loads(args.build_report.read_text(encoding='utf-8'))
    font,font_id,codes=full_font(before,report['custom_mapping'],folder)
    llvm=args.llvm_root.resolve()
    common=['--target=armv5te-none-eabi','-mcpu=arm946e-s','-marm','-O2','-ffreestanding',
            '-fno-builtin','-fno-stack-protector','-fno-unwind-tables','-fno-asynchronous-unwind-tables']
    run([llvm/'clang.exe',*common,'-c',ROOT/'assets/translation/hangul-ime.c','-o',folder/'ime.o'])
    run([llvm/'clang.exe',*common,'-c',ROOT/'assets/translation/hangul-ime.S','-o',folder/'gates.o'])
    tables=folder/'tables.S'
    tables.write_text('.section .rodata.ime,"a",%progbits\n.balign 4\n'+
        '\n'.join(f'.global {name}\n{name}:\n.incbin "{file}"\n.balign 4' for name,file in
                  [('unicode_codes','unicode.bin'),('packed_glyphs','glyphs.bin'),('glyph_offsets','glyph-offsets.bin'),
                   ('jamo_glyphs','jamo-glyphs.bin'),
                   ('ime_keys','keys.bin')])+'\n',encoding='utf-8')
    run([llvm/'clang.exe',*common,'-c',tables,'-o',folder/'tables.o'],folder)
    linker=folder/'layout.ld'
    linker.write_text(f'SECTIONS {{ . = {LOAD:#x}; .text : {{ *(.text.gates) *(.text .text.*) }} '
                      '.rodata : { *(.rodata*) } .data : { *(.data*) *(.bss*) } '
                      '/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }',encoding='utf-8')
    run([llvm/'ld.lld.exe','-T',linker,'--no-undefined','-o',folder/'ime.elf',
         folder/'gates.o',folder/'ime.o',folder/'tables.o'])
    run([llvm/'llvm-objcopy.exe','-O','binary',folder/'ime.elf',folder/'ime.bin'])
    payload=(folder/'ime.bin').read_bytes();payload+=bytes(-len(payload)%4)
    if LOAD+len(payload)>0x023e0000: raise ValueError('IME payload exceeds shared arena reservation')
    symbols={};modes=[]
    symbol_text=run([llvm/'llvm-nm.exe','--special-syms','--numeric-sort',folder/'ime.elf'])
    (folder/'symbols.txt').write_text(symbol_text,encoding='utf-8')
    for line in symbol_text.splitlines():
        m=re.match(r'([0-9a-fA-F]+)\s+(\S)\s+(\S+)',line)
        if not m: continue
        address=int(m[1],16);name=m[3];symbols[name]=address
        if re.match(r'\$[atd](?:\.|$)',name):modes.append((address,name[1]))
    # Stop code ranges at the ELF mapping-symbol boundaries, never decode pools.
    text_end=min(symbols['unicode_codes'],symbols.get('initials',symbols['unicode_codes']))
    modes=sorted(set(modes));machine=[]
    for i,(address,mode) in enumerate(modes):
        end=modes[i+1][0] if i+1<len(modes) else text_end
        if mode=='d' or address>=text_end or end<=address: continue
        machine.append(roundtrip(args.armips,folder,payload[address-LOAD:end-LOAD],address,
                                 capstone.CS_MODE_ARM if mode=='a' else capstone.CS_MODE_THUMB,str(i),llvm))
    if not machine: raise ValueError('no executable ISA mapping symbols found')
    off,_,base,size=struct.unpack_from('<4I',before,0x20)
    source_off=struct.unpack_from('<I',original,0x20)[0]
    arm9=bytearray(before[off:off+size]);writes=[]
    hooks=[('insert',0x020243e0,0x22,'insert_gate',0x02024452),
           ('erase-button',0x020240d6,0x14,'erase_gate',0x020240ea),
           ('erase-key',0x020241ea,0x14,'erase_gate',0x020241fe),
           ('tick',0x02023f20,4,'tick_gate',None),('reset',0x02023ef8,4,'reset_gate',None),
           ('page-left',0x02024034,0x1e,'page_gate',0x02024052),
           ('page-right',0x02024084,0x1e,'page_gate',0x020240a2),
           ('glyph-lookup',0x0201e838,8,'glyph_gate',-1)]
    for label,address,length,target,resume in hooks:
        asm=folder/f'hook-{label}.asm';name=f'hook-{label}.bin'
        lines=f'bl {symbols[target]&~1:#x}\n'
        if resume==-1:lines='push {r3,lr}\n'+lines+'pop {r3,pc}\n'
        elif resume is not None:lines+=f'b {resume:#x}\n'+''.join('nop\n' for _ in range((length-6)//2))
        asm.write_text(f'.nds\n.create "{name}", {address:#x}\n.thumb\n{lines}.close\n',encoding='utf-8')
        run([args.armips,'-erroronwarning',asm],folder);replacement=(folder/name).read_bytes()
        at=address-base;expected=original[source_off+at:source_off+at+length]
        if len(replacement)!=length or arm9[at:at+length]!=expected: raise ValueError(f'hook precondition: {label}')
        machine.append(roundtrip(args.armips,folder,replacement,address,capstone.CS_MODE_THUMB,'hook-'+label,llvm))
        arm9[at:at+length]=replacement
        writes.append({'name':label,'address':hex(address),'expected':expected.hex(),'replacement':replacement.hex()})
    # Reuse the native keyboard's data table, preserving its control handlers.
    table_at=0x1562ec;table_bytes=6*640
    expected_table=bytearray(original[source_off+table_at:source_off+table_at+table_bytes])
    for patch in json.loads((ROOT/'assets/translation/arm9-data-patches.json').read_text(encoding='utf-8'))['patches']:
        at=patch['offset']-table_at
        if 0<=at<table_bytes:
            old=bytes.fromhex(patch['expected_hex']);new=bytes.fromhex(patch['replacement_hex'])
            if expected_table[at:at+len(old)]!=old:raise ValueError('keyboard input data-patch source mismatch')
            expected_table[at:at+len(old)]=new
    if arm9[table_at:table_at+table_bytes]!=expected_table:raise ValueError('keyboard table precondition mismatch')
    keyboard=bytearray(expected_table)
    def cell(page,row,col,pointer,kind):struct.pack_into('<II',keyboard,page*640+row*80+col*8,pointer,kind)
    for page in range(6):
        base_page=3 if page>=3 else 0
        cell(page,0,0,0x2155dc0,base_page)
        cell(page,0,1,0x2155dd0,base_page+2)
        for col in (2,3,4,5,7,8,9):cell(page,0,col,0,18)
        if page%3!=2:
            for row,characters in enumerate(JAMO_ROWS,1):
                for col,char in enumerate(characters):
                    cell(page,row,col,0 if char==' ' else symbols['ime_keys']+JAMO_KEYS.index(char)*4,
                         18 if char==' ' else 16)
            cell(page,5,7,symbols['ime_keys']+len(JAMO_KEYS)*4,16)
    arm9[table_at:table_at+table_bytes]=keyboard
    writes.append({'name':'keyboard-layout-data','address':hex(base+table_at),
                   'expected_sha256':sha(expected_table),'replacement_sha256':sha(keyboard),'bytes':table_bytes})
    arena=0x0211ecec-base
    if arm9[arena:arena+4]!=struct.pack('<I',0x023c0000):raise ValueError('preview arena reservation changed')
    magic=arm9.find(bytes.fromhex('2106c0dedec00621'));module_at=magic-28
    table_start,table_end,data_start=struct.unpack_from('<3I',arm9,module_at)
    old_table=bytes(arm9[table_start-base:table_end-base])
    if len(old_table)!=36 or sum(struct.unpack_from('<I',old_table,k+4)[0] for k in range(0,36,12))!=table_start-data_start:
        raise ValueError('unexpected preview autoload layout')
    table_offset=table_start-base+len(payload);footer=bytes(arm9[table_end-base:])
    arm9[table_start-base:]=payload+old_table+struct.pack('<3I',LOAD,len(payload),0)+footer
    struct.pack_into('<II',arm9,module_at,base+table_offset,base+table_offset+48)
    delta=(len(arm9)-size+511)//512*512;boundary=off+size
    after=bytearray(before[:boundary]+bytes(delta)+before[boundary:]);after[off:off+len(arm9)]=arm9
    struct.pack_into('<I',after,0x2c,len(arm9))
    for at in (0x30,0x40,0x48,0x50,0x58,0x68):
        old=struct.unpack_from('<I',before,at)[0]
        if old>=boundary:struct.pack_into('<I',after,at,old+delta)
    fat,fat_size=struct.unpack_from('<II',before,0x48);new_fat=struct.unpack_from('<I',after,0x48)[0]
    for at in range(0,fat_size,8):
        first,last=struct.unpack_from('<II',before,fat+at)
        if first<boundary:raise ValueError('unexpected file before ARM9 boundary')
        struct.pack_into('<II',after,new_fat+at,first+delta,last+delta)
        if before[first:last]!=after[first+delta:last+delta]:raise ValueError('FAT payload changed during shift')
    # Removing the registered changes must reproduce the complete input ROM.
    normalized=bytearray(after[:boundary]+after[boundary+delta:]);normalized[:0x200]=before[:0x200]
    normalized[off:boundary]=before[off:boundary];normalized[fat:fat+fat_size]=before[fat:fat+fat_size]
    if normalized!=before:raise ValueError('unregistered ARM9/header/FAT diff')
    # The regular font stays byte-for-byte unchanged and at 66 KiB. Extra
    # glyphs are decoded into the bounded IME cache, outside the resource heap.
    font_start,font_end=struct.unpack_from('<II',after,new_fat+font_id*8)
    if after[font_start:font_end]!=font:raise ValueError('resident font changed')
    struct.pack_into('<I',after,0x80,len(after))
    if len(after)>(128*1024<<after[0x14]):after[0x14]=math.ceil(math.log2(len(after)/(128*1024)))
    struct.pack_into('<H',after,0x15e,module('build-preview-subtitles').crc16(after[:0x15e]))
    result={'ok':True,'input_sha256':sha(before),'output_sha256':sha(after),'output_size':len(after),
            'payload_address':hex(LOAD),'payload_bytes':len(payload),'arena_reserved_bytes':0x20000,
            'hangul_syllables':11172,'compatibility_jamo':51,
            'font_records':sum(font[i:i+2]!=b'\0\0' for i in range(0,len(font),20)),
            'font_extent_record_capacity':3300,'resident_font_bytes':len(font),
            'glyph_render_mode':'resident-font-plus-bounded-cache','glyph_cache_entries':32,
            'font_file_id':font_id,'extent_shift_bytes':delta,'fat_files_preserved':fat_size//8,
            'stable_v0_4_codes_preserved':True,'custom_mapping':{c:v.hex() for c,v in codes.items()},
            'jamo_rows':JAMO_ROWS,'visible_pages':['한글','영숫자'],
            'expected_writes':writes,'machine_roundtrip':machine,'unregistered_diff_check':True,
            'compiler_version':run([llvm/'clang.exe','--version']).splitlines()[0],
            'sources_sha256':{name:sha((ROOT/'assets/translation'/name).read_bytes()) for name in ['hangul-ime.c','hangul-ime.S']},
            'symbols':{name:hex(address) for name,address in symbols.items() if not name.startswith('$')}}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    temporary=args.output.with_suffix('.nds.tmp');temporary.write_bytes(after);temporary.replace(args.output)
    args.report.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in ['custom_mapping','symbols','machine_roundtrip','expected_writes']},ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for name in ['source','rom','output','build-report','report','armips','work-root']:
        p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--llvm-root',type=Path,default=Path('C:/Program Files/LLVM/bin'))
    build(p.parse_args())
