"""Deterministic LZ10 compression shared by fonts and subtitle panels."""
import collections

def compress_glyphs(data):
    chains=collections.defaultdict(list)
    out=bytearray(b'\x10'+len(data).to_bytes(3,'little'));pos=0
    while pos<len(data):
        flag_at=len(out);out.append(0);flags=0
        for bit in range(7,-1,-1):
            if pos>=len(data):break
            best=distance=0
            if pos+3<=len(data):
                for old in reversed(chains[data[pos:pos+3]][-64:]):
                    if pos-old>4096:break
                    size=3
                    while size<18 and pos+size<len(data) and data[old+size]==data[pos+size]:size+=1
                    if size>best:best=size;distance=pos-old
                    if size==18:break
            take=best if best>=3 else 1
            if take>=3:
                flags|=1<<bit;out+=(((take-3)<<12)|(distance-1)).to_bytes(2,'big')
            else:out.append(data[pos])
            for at in range(pos,pos+take):chains[data[at:at+3]].append(at)
            pos+=take
        out[flag_at]=flags
    return bytes(out)


def unpack_glyphs(data):
    size=int.from_bytes(data[1:4],'little');out=bytearray();at=4
    while len(out)<size:
        flags=data[at];at+=1
        for bit in range(7,-1,-1):
            if len(out)>=size:break
            if flags&(1<<bit):
                value=int.from_bytes(data[at:at+2],'big');at+=2
                count=(value>>12)+3;distance=(value&4095)+1
                for _ in range(count):out.append(out[-distance])
            else:out.append(data[at]);at+=1
    return bytes(out)
