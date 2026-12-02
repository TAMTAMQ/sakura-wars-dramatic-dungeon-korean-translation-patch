/* ARM946E-S Hangul name-entry composition. No heap or C runtime dependencies. */
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef signed char s8;

#ifdef HOST_TEST
#define API __declspec(dllexport)
#else
#define API
#endif

static const u16 initials[19] = {
  0x3131,0x3132,0x3134,0x3137,0x3138,0x3139,0x3141,0x3142,0x3143,
  0x3145,0x3146,0x3147,0x3148,0x3149,0x314a,0x314b,0x314c,0x314d,0x314e};
static const u16 finals[28] = {
  0,0x3131,0x3132,0x3133,0x3134,0x3135,0x3136,0x3137,0x3139,
  0x313a,0x313b,0x313c,0x313d,0x313e,0x313f,0x3140,0x3141,0x3142,
  0x3144,0x3145,0x3146,0x3147,0x3148,0x314a,0x314b,0x314c,0x314d,0x314e};
/* vowel index, second vowel index, compound vowel index */
static const u8 vowels[][3] = {
  {8,0,9},{8,1,10},{8,20,11},{9,20,10},
  {13,4,14},{13,5,15},{13,20,16},{14,20,15},{18,20,19}};
/* final index, second final index, compound final index */
static const u8 clusters[][3] = {
  {1,1,2},{1,19,3},{4,22,5},{4,27,6},{8,1,9},{8,16,10},
  {8,17,11},{8,19,12},{8,25,13},{8,26,14},{8,27,15},{17,19,18},{19,19,20}};

static int index_of(const u16 *p, int n, u32 c) {
  for (int i=0;i<n;i++) if(p[i]==c) return i;
  return -1;
}
static int joined(const u8 (*p)[3], int n, int a, int b) {
  for(int i=0;i<n;i++) if(p[i][0]==a && p[i][1]==b) return p[i][2];
  return -1;
}
static u32 pair(u32 a,u32 b) { return a | (b<<16); }

/* Return one merged Unicode character, or a pair of Unicode characters. */
API u32 ime_combine(u32 a,u32 b) {
  int li=index_of(initials,19,a), bv=(int)b-0x314f;
  if(li>=0 && bv>=0 && bv<21) return 0xac00+(li*21+bv)*28;
  if(li>=0 && a==b) {
    if(li==0 || li==3 || li==7 || li==9 || li==12) return initials[li+1];
  }
  if(a>=0x314f && a<=0x3163 && bv>=0 && bv<21) {
    int v=joined(vowels,sizeof(vowels)/3,a-0x314f,bv);
    if(v>=0) return 0x314f+v;
  }
  if(a>=0xac00 && a<=0xd7a3) {
    u32 syllable=a-0xac00;
    int l=syllable/588, v=(syllable%588)/28, t=syllable%28;
    if(bv>=0 && bv<21) {
      if(!t) {
        int w=joined(vowels,sizeof(vowels)/3,v,bv);
        if(w>=0) return 0xac00+(l*21+w)*28;
      } else {
        int keep=0, moved=t;
        for(int i=0;i<(int)(sizeof(clusters)/3);i++) {
          /* ㄲ/ㅆ are single tense initials when a following vowel arrives. */
          if(clusters[i][2]==t && t!=2 && t!=20) {
            keep=clusters[i][0];moved=clusters[i][1];break;
          }
        }
        int next=index_of(initials,19,finals[moved]);
        if(next>=0) return pair(0xac00+(l*21+v)*28+keep,0xac00+(next*21+bv)*28);
      }
    } else {
      int bt=index_of(finals,28,b);
      if(bt>0) {
        if(!t) return a+bt;
        int z=joined(clusters,sizeof(clusters)/3,t,bt);
        if(z>=0) return a-t+z;
      }
    }
  }
  return pair(a,b);
}

API u32 ime_erase(u32 a) {
  if(a>=0xac00 && a<=0xd7a3) {
    u32 s=a-0xac00;
    int l=s/588, v=(s%588)/28, t=s%28;
    if(t) {
      for(int i=0;i<(int)(sizeof(clusters)/3);i++)
        if(clusters[i][2]==t) return a-t+clusters[i][0];
      return a-t;
    }
    for(int i=0;i<(int)(sizeof(vowels)/3);i++)
      if(vowels[i][2]==v) return 0xac00+(l*21+vowels[i][0])*28;
    return initials[l];
  }
  if(a>=0x314f && a<=0x3163) {
    for(int i=0;i<(int)(sizeof(vowels)/3);i++)
      if(vowels[i][2]==a-0x314f) return 0x314f+vowels[i][0];
  }
  return 0;
}

API int ime_unpack_lz(const u8 *src,u8 *out,unsigned int size) {
  if(src[0]!=0x10 || ((u32)src[1]|((u32)src[2]<<8)|((u32)src[3]<<16))!=size) return 0;
  src+=4;unsigned int pos=0;
  while(pos<size) {
    u8 flags=*src++;
    for(int bit=7;bit>=0 && pos<size;bit--) {
      if(flags&(1u<<bit)) {
        unsigned int pair=((unsigned int)src[0]<<8)|src[1];src+=2;
        unsigned int count=(pair>>12)+3, distance=(pair&4095)+1;
        if(distance>pos || count>size-pos) return 0;
        while(count--) {out[pos]=out[pos-distance];pos++;}
      } else out[pos++]=*src++;
    }
  }
  return 1;
}

#ifndef HOST_TEST
extern const u16 unicode_codes[];  /* AC00..D7A3, then 3131..3163; native byte order */
extern const u8 packed_glyphs[];
extern const u32 glyph_offsets[20];
extern const u8 jamo_glyphs[];
static u8 glyph_block[588*18]={1};
static struct {u16 code;u8 pixels[18];} glyph_cache[32]={{0,{1}}};
static int cached_block=-1;
static unsigned int next_cache=0;
static struct { u8 *owner; u16 code; int slot; int cursor; int page; } pending={0,0,-1,0,0};

static u16 encode(u32 unicode) {
  if(unicode>=0xac00 && unicode<=0xd7a3) return unicode_codes[unicode-0xac00];
  if(unicode>=0x3131 && unicode<=0x3163) return unicode_codes[11172+unicode-0x3131];
  return 0;
}
static u32 decode(u16 code) {
  for(int i=0;i<51;i++) if(unicode_codes[11172+i]==code) return 0x3131+i;
  for(int i=0;i<11172;i++) if(unicode_codes[i]==code) return 0xac00+i;
  return 0;
}
/* The native resource heap keeps the original 66 KiB font. Extra name glyphs
   are expanded into a bounded cache outside that heap, never a 262 KiB font. */
static int unpack_glyph_block(unsigned int block) {
  if(!ime_unpack_lz(packed_glyphs+glyph_offsets[block],glyph_block,sizeof(glyph_block))) return 0;
  cached_block=(int)block;
  return 1;
}
int ime_glyph(const u8 *text,u8 **out) {
  u16 code=(u16)(text[0]|((u16)text[1]<<8));
  const u8 *font=*(const u8 **)(0x021d0bc4+4);
  unsigned int size=*(const u32 *)(0x021d0bc4+12);
  if(!font) return 0;
  for(unsigned int i=0;i+20<=size;i+=20) {
    if(*(const u16 *)(font+i)==code) {*out=(u8 *)(font+i+2);return 1;}
  }
  for(int i=0;i<32;i++)
    if(glyph_cache[i].code==code) {*out=glyph_cache[i].pixels;return 1;}
  u32 unicode=decode(code);
  const u8 *pixels;
  if(unicode>=0xac00 && unicode<=0xd7a3) {
    unsigned int index=unicode-0xac00, block=index/588;
    if(cached_block!=(int)block && !unpack_glyph_block(block)) return 0;
    pixels=glyph_block+(index%588)*18;
  } else if(unicode>=0x3131 && unicode<=0x3163) pixels=jamo_glyphs+(unicode-0x3131)*18;
  else return 0;
  unsigned int slot=next_cache++%32;
  glyph_cache[slot].code=code;
  for(int i=0;i<18;i++) glyph_cache[slot].pixels[i]=pixels[i];
  *out=glyph_cache[slot].pixels;
  return 1;
}
static u16 *buffer(u8 *ctx) { return *(u16 **)(ctx+0x60); }
static int limit(u8 *ctx) { return *(short *)(ctx+12); }
void ime_reset(void) { pending.owner=0; pending.slot=-1; }
void ime_tick(u8 *ctx) {
  if(pending.owner!=ctx || pending.slot<0 || *(s8 *)(ctx+0x65)!=pending.cursor || ctx[0x64]!=pending.page ||
     pending.slot>=limit(ctx) || buffer(ctx)[pending.slot]!=pending.code) ime_reset();
}
static void mark(u8 *ctx,int slot) {
  pending.owner=ctx;pending.slot=slot;pending.code=buffer(ctx)[slot];
  pending.cursor=*(s8 *)(ctx+0x65);
  pending.page=ctx[0x64];
}
static int place(u8 *ctx,u16 code,int slot) {
  int n=limit(ctx);
  if(slot<0 || slot>=n) return 0;
  buffer(ctx)[slot]=code;
  ctx[0x65]=(u8)(slot+1<n ? slot+1 : slot);
  return 1;
}
void ime_page(u8 *ctx) {
  int p=ctx[0x64], base=p>=3 ? 3 : 0;
  ctx[0x64]=(u8)(p-base==0 ? base+2 : base);
  ime_reset();
}
void ime_insert(u8 *ctx,u16 code,u16 next) {
  ime_tick(ctx);
  u32 b=decode(code);
    /* The visible 공백 key inserts the game's ordinary full-width space. */
    if(b==0xacf5 && decode(next)==0xbc31) {code=0x4081;b=0;}
  int pos=*(s8 *)(ctx+0x65);
  if(b>=0x3131 && b<=0x3163 && pending.owner==ctx) {
    u32 a=decode(pending.code), combined=ime_combine(a,b);
    int slot=pending.slot;
    u16 first=encode(combined&0xffff), second=encode(combined>>16);
    if(!(combined>>16)) {
      if(first) { buffer(ctx)[slot]=first;mark(ctx,slot);return; }
    } else if(first && second) {
      /* No room: leave the existing syllable untouched, including its final. */
      if(slot+1>=limit(ctx)) return;
      buffer(ctx)[slot]=first;place(ctx,second,slot+1);mark(ctx,slot+1);return;
    }
  }
  ime_reset();
  if(place(ctx,code,pos) && b>=0x3131 && b<=0x3163) mark(ctx,pos);
}
void ime_backspace(u8 *ctx) {
  ime_tick(ctx);
  if(pending.owner==ctx) {
    int slot=pending.slot;
    u32 c=ime_erase(decode(pending.code));
    buffer(ctx)[slot]=encode(c);
    if(c) mark(ctx,slot);
    else {ctx[0x65]=(u8)slot;ime_reset();}
    return;
  }
  int p=*(s8 *)(ctx+0x65);
  if(p<0 || p>=limit(ctx)) return;
  if(!buffer(ctx)[p] && p>0) --p;
  buffer(ctx)[p]=0;ctx[0x65]=(u8)p;
}
#endif
