"""Run the actual composition C code against all modern Hangul syllables."""
import argparse
import ctypes
import json
from pathlib import Path
import subprocess
import struct
import importlib.util

ROOT=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser()
p.add_argument('--llvm-root',type=Path,default=Path('C:/Program Files/LLVM/bin'))
p.add_argument('--output-root',type=Path,default=ROOT/'work/hangul-ime/tests')
a=p.parse_args();folder=a.output_root.resolve();folder.mkdir(parents=True,exist_ok=True)
subprocess.run([str(a.llvm_root/'clang.exe'),'-DHOST_TEST','-O2','-fno-stack-protector','-c',
                str(ROOT/'assets/translation/hangul-ime.c'),'-o',str(folder/'host.obj')],check=True)
subprocess.run([str(a.llvm_root/'lld-link.exe'),'/dll','/noentry','/nodefaultlib',
                '/out:'+str(folder/'host.dll'),str(folder/'host.obj')],check=True)
lib=ctypes.CDLL(str(folder/'host.dll'))
lib.ime_combine.argtypes=[ctypes.c_uint32,ctypes.c_uint32];lib.ime_combine.restype=ctypes.c_uint32
lib.ime_erase.argtypes=[ctypes.c_uint32];lib.ime_erase.restype=ctypes.c_uint32
lib.ime_unpack_lz.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_uint32]
lib.ime_unpack_lz.restype=ctypes.c_int
initials='ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ'
vowels='ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ'
finals=['','ㄱ','ㄲ','ㄱㅅ','ㄴ','ㄴㅈ','ㄴㅎ','ㄷ','ㄹ','ㄹㄱ','ㄹㅁ','ㄹㅂ','ㄹㅅ','ㄹㅌ','ㄹㅍ','ㄹㅎ','ㅁ','ㅂ','ㅂㅅ','ㅅ','ㅆ','ㅇ','ㅈ','ㅊ','ㅋ','ㅌ','ㅍ','ㅎ']
for n in range(11172):
    l=n//588;v=n%588//28;t=n%28
    result=lib.ime_combine(ord(initials[l]),ord(vowels[v]))
    for key in finals[t]:result=lib.ime_combine(result,ord(key))
    assert result==0xac00+n,(n,hex(result))
examples=[('각','ㅏ','가가'),('값','ㅏ','갑사'),('닭','ㅏ','달가'),
          ('ㅗ','ㅏ','ㅘ'),('과','ㅣ','괘'),('ㄱ','ㄱ','ㄲ'),('가','ㄸ','가ㄸ')]
for x,y,want in examples:
    value=lib.ime_combine(ord(x),ord(y))
    got=chr(value&65535)+(chr(value>>16) if value>>16 else '')
    assert got==want,(x,y,got,want)
erase=[('값','갑'),('각','가'),('과','고'),('가','ㄱ'),('ㄱ',''),('ㅘ','ㅗ')]
for x,want in erase:
    assert lib.ime_erase(ord(x))==(ord(want) if want else 0),(x,want)
def type_jamo(keys):
    output=[]
    for key in keys:
        if not output:output=[ord(key)];continue
        combined=lib.ime_combine(output[-1],ord(key));output[-1]=combined&65535
        if combined>>16:output.append(combined>>16)
    return ''.join(chr(x) for x in output)
names=[('ㄱㅣㅁ','김'),('ㅎㅗㅇㄹㅏㄴ','홍란'),('ㅅㅡㅂㅏㄹㅜ','스바루'),
       ('ㅇㅔㄹㅣㅋㅏ','에리카'),('ㅌㅏㅇㅣㄱㅏ','타이가'),('ㄱㅡㄹㄹㅣㅅㅣㄴ','글리신')]
for keys,want in names:assert type_jamo(keys)==want,(keys,want,type_jamo(keys))
spec=importlib.util.spec_from_file_location('ime_builder',ROOT/'tools/build-hangul-ime.py')
builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
streams=[]
for raw in [bytes(10584),bytes(range(256))*41+b'0123456789'*8,bytes((i*i+31*i)%256 for i in range(10584))]:
    streams.append((builder.compress_glyphs(raw),raw))
packed_path=ROOT/'work/hangul-ime/build/glyphs.bin'
if packed_path.exists():
    packed=packed_path.read_bytes();offsets=struct.unpack('<20I',packed_path.with_name('glyph-offsets.bin').read_bytes())
    for i in range(19):
        chunk=packed[offsets[i]:offsets[i+1]];streams.append((chunk,builder.unpack_glyphs(chunk)))
for packed,raw in streams:
    source=ctypes.create_string_buffer(packed);output=ctypes.create_string_buffer(len(raw))
    assert lib.ime_unpack_lz(source,output,len(raw))==1
    assert output.raw==raw
result={'ok':True,'all_modern_syllables':11172,'transition_examples':len(examples),
        'backspace_examples':len(erase),'name_examples':len(names),'glyph_lz_streams':len(streams)}
(folder/'report.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
print(json.dumps(result))
