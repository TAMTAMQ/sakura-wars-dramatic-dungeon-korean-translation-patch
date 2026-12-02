#!/usr/bin/env python3
"""Prepare Hangul/jamo strings for the native name-entry keyboard.

Every key draws and inserts the 4-byte ARM9 string its layout cell points to,
so translating those strings replaces both what a key shows and what it types.
The ゛/゜ cells are conversion keys (type 0x0E/0x0F); they become ordinary
insert keys (type 0x10) so they type their own syllable instead of converting
the previous one through the dakuten table.

The integrated IME builder supplies the final ordered jamo layout and removes
the preset-syllable page. These records also keep the intermediate ROM legible.
The kana strings are referenced only by the keyboard and its conversion
tables; the digits are shared with the friend-code pad and stay as they are.
"""

from __future__ import annotations

import argparse
import json
import struct
from pathlib import Path

RAM = 0x02000000

# Intermediate hiragana strings: basic consonants/vowels followed by legacy keys.
PAGE1 = dict(zip(
    "あいうえおはひふへほかきくけこまみむめもさしすせそやゆよたちつてとらりるれろなにぬねのわをん゛゜ぁぃぅぇぉゃゅょっ",
    "ㄱㄴㄷㄹㅁㅂㅅㅇㅈㅊㅋㅌㅍㅎㄲㄸㅃㅆㅉㅏㅑㅓㅕㅗㅛㅜㅠㅡㅣㅐㅒㅔㅖㅘㅙㅚㅝㅞㅟㅢ가나다라마바사아자차카타파하김이박",
))
# Intermediate katakana strings. The final IME layout does not expose presets.
PAGE2 = dict(zip(
    "アイウエオハヒフヘホカキクケコマミムメモサシスセソヤユヨタチツテトラリルレロナニヌネノワヲンァィゥェォャュョッ",
    "그글최느드락란럼뢰류르를멜밀버벨블비선솔슈스신싱안알얼왕인일잇잔장종죠즈쳇츠치정칸코쿠크클키민토트티패폰프플홍",
))
CHARACTER_NAMES = (
    "타카무라 츠바키|이홍란|쿠죠 스바루|왕 싱즈|로벨리아|잔느|다이아나|"
    "아이리스|코쿠리코|사지타|제미니|오오가미 이치로|카야마 유이치|"
    "사카키바라 유리|요시노 안리|요네다 잇키|사코미즈 노리미치|"
    "오카 키쿠노조|오오타 오노히코|글리신|리카리타|라쳇|그란 마|"
    "타이가 신지로|칸자키 스미레|키리시마 칸나|키타오지 하나비|"
    "후지에다 카에데|후지이 카스미|세이류인 코토네|멜 레종|장 레오|"
    "신구지 사쿠라|솔레타 오리히메|시 카프리스|마리아 타치바나|잔다르크|"
    "다이아나 카프리스|플럼 스패니얼|로벨리아 카를리니|제미니 선라이즈|"
    "리카리타 아리에스|이자벨 라일락|에리카 폰티느|사지타 와인버그|"
    "라쳇 알타이르|마이클 서니사이드|레니 밀히슈트라세|글리신 블뢰메르"
).split("|")


def validate_name_coverage() -> None:
    available = set(PAGE1.values()) | set(PAGE2.values())
    missing = set("ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ") - available
    if missing:
        raise ValueError(f"character-name syllables missing: {''.join(sorted(missing))}")
    if len(PAGE1) != 57 or len(PAGE2) != 55 or len(available) != 112:
        raise ValueError("keyboard must have 112 distinct syllables")
LABELS = {"かな ": "한글 ", "カナ ": "한글 "}

KEY_STRINGS = (0x155A08, 0x155DA8)
LAYOUT_TABLES = (0x155E08, 0x157900)
CONVERSION_TYPES = {0x0E, 0x0F}
INSERT_TYPE = 0x10


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--segment", type=Path, required=True)
    parser.add_argument("--patches", type=Path, required=True)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    validate_name_coverage()
    rom = args.source.read_bytes()
    arm9_offset, _entry, _ram, arm9_size = struct.unpack_from("<4I", rom, 0x20)
    arm9 = rom[arm9_offset : arm9_offset + arm9_size]

    slots: dict[str, int] = {}
    for offset in range(*KEY_STRINGS, 4):
        raw = arm9[offset : arm9.index(b"\0", offset)]
        if raw:
            slots[raw.decode("shift_jis")] = offset

    syllables = {**PAGE1, **PAGE2}
    if len(set(syllables.values())) != len(syllables):
        raise ValueError("a syllable appears on more than one key")
    for kana in syllables:
        offset = slots[kana]
        for position in range(0, len(arm9) - 3, 4):
            if struct.unpack_from("<I", arm9, position)[0] == RAM + offset:
                if not LAYOUT_TABLES[0] <= position < LAYOUT_TABLES[1]:
                    raise ValueError(f"key string is used outside the keyboard: {kana} at {position:#x}")

    document = json.loads(args.segment.read_text(encoding="utf-8"))
    records = document["records"]
    by_id = {record["id"]: record for record in records}
    added = updated = 0
    for kana, syllable in syllables.items():
        offset = slots[kana]
        record_id = f"arm9@{offset:08X}"
        source_raw = kana.encode("shift_jis")
        record = {
            "id": record_id,
            "locator": {"offset": offset},
            "source_text": kana,
            "source_hex": source_raw.hex(),
            "korean_text": syllable,
            "apply_translation": True,
            "review_status": "cross_review_required",
            "note": "이름 입력 자판의 키 글자 (add-hangul-keyboard.py)",
        }
        if record_id in by_id:
            if by_id[record_id]["source_hex"] != record["source_hex"]:
                raise ValueError(f"existing record differs: {record_id}")
            if by_id[record_id]["korean_text"] != syllable:
                by_id[record_id]["korean_text"] = syllable
                updated += 1
            continue
        records.append(record)
        by_id[record_id] = record
        added += 1
    for record in records:
        if record["source_text"] in LABELS and record["korean_text"] != LABELS[record["source_text"]]:
            record["korean_text"] = LABELS[record["source_text"]]
            updated += 1
    records.sort(key=lambda record: int(record["locator"]["offset"]))
    # Segments are hashed as LF bytes (.gitattributes); write_text would emit
    # CRLF on Windows.
    args.segment.write_bytes((json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))

    patches = []
    for position in range(LAYOUT_TABLES[0], LAYOUT_TABLES[1], 4):
        pointer, key_type = struct.unpack_from("<II", arm9, position)
        if key_type in CONVERSION_TYPES and pointer in {RAM + slots["゛"], RAM + slots["゜"]}:
            patches.append(
                {
                    "region": "arm9",
                    "offset": position + 4,
                    "expected_hex": struct.pack("<I", key_type).hex(),
                    "replacement_hex": struct.pack("<I", INSERT_TYPE).hex(),
                    "note": "이름 입력 자판: 탁점/반탁점 변환 키를 글자 입력 키로",
                }
            )
    args.patches.write_bytes(
        (json.dumps({"schema_version": 1, "patches": patches}, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    )
    print(f"added={added} updated={updated} patches={len(patches)}")


if __name__ == "__main__":
    main()
