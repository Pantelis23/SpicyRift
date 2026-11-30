#!/usr/bin/env python3
"""
tools/gen_mp3_tables.py -- Generates src/mp3_tables.kr (read-only W^X byte blobs)
for the pure-KernRift MPEG-1 Layer III (MP3) decoder (src/mp3_decoder.kr).
"""
import math
import re
import struct
import os

# ---------------------------------------------------------------------------
# 1. Polyphase Synthesis Window D[512] (ISO/IEC 11172-3 Table B.3)
# ---------------------------------------------------------------------------
ENWINDOW_HALF = [
     0.000000000, -0.000000477, -0.000000477, -0.000000477, -0.000000477, -0.000000477, -0.000000477, -0.000000954,
    -0.000000954, -0.000000954, -0.000000954, -0.000001431, -0.000001431, -0.000001907, -0.000001907, -0.000002384,
    -0.000002384, -0.000002861, -0.000003338, -0.000003338, -0.000003815, -0.000004292, -0.000004768, -0.000005245,
    -0.000006199, -0.000006676, -0.000007629, -0.000008106, -0.000009060, -0.000010014, -0.000011444, -0.000012398,
    -0.000013828, -0.000014782, -0.000016689, -0.000018120, -0.000019550, -0.000021458, -0.000023365, -0.000025272,
    -0.000027657, -0.000030041, -0.000032425, -0.000034809, -0.000037670, -0.000040531, -0.000043392, -0.000046253,
    -0.000049591, -0.000052929, -0.000055790, -0.000059605, -0.000062943, -0.000066280, -0.000070095, -0.000073433,
    -0.000076771, -0.000080585, -0.000083923, -0.000087261, -0.000090599, -0.000093460, -0.000096321, -0.000099182,
     0.000101566,  0.000103951,  0.000105858,  0.000107288,  0.000108242,  0.000108719,  0.000108719,  0.000108242,
     0.000106812,  0.000105381,  0.000102520,  0.000099182,  0.000095367,  0.000090122,  0.000084400,  0.000077724,
     0.000069618,  0.000060558,  0.000050545,  0.000039577,  0.000027180,  0.000013828, -0.000000954, -0.000017166,
    -0.000034332, -0.000052929, -0.000072956, -0.000093937, -0.000116348, -0.000140190, -0.000165462, -0.000191212,
    -0.000218868, -0.000247478, -0.000277042, -0.000307560, -0.000339031, -0.000371456, -0.000404358, -0.000438213,
    -0.000472546, -0.000507355, -0.000542164, -0.000576973, -0.000611782, -0.000646591, -0.000680923, -0.000714302,
    -0.000747204, -0.000779152, -0.000809669, -0.000838757, -0.000866413, -0.000891685, -0.000915051, -0.000935555,
    -0.000954151, -0.000968933, -0.000980854, -0.000989437, -0.000994205, -0.000995159, -0.000991821, -0.000983715,
     0.000971317,  0.000953674,  0.000930786,  0.000902653,  0.000868797,  0.000829220,  0.000783920,  0.000731945,
     0.000674248,  0.000610352,  0.000539303,  0.000462532,  0.000378609,  0.000288486,  0.000191689,  0.000088215,
    -0.000021458, -0.000137329, -0.000259876, -0.000388145, -0.000522137, -0.000661850, -0.000806808, -0.000956535,
    -0.001111031, -0.001269817, -0.001432419, -0.001597881, -0.001766682, -0.001937389, -0.002110004, -0.002283096,
    -0.002457142, -0.002630711, -0.002803326, -0.002974033, -0.003141880, -0.003306866, -0.003467083, -0.003622532,
    -0.003771782, -0.003914356, -0.004048824, -0.004174709, -0.004290581, -0.004395962, -0.004489899, -0.004570484,
    -0.004638195, -0.004691124, -0.004728317, -0.004748821, -0.004752159, -0.004737377, -0.004703045, -0.004649162,
    -0.004573822, -0.004477024, -0.004357815, -0.004215240, -0.004049301, -0.003858566, -0.003643036, -0.003401756,
     0.003134727,  0.002841473,  0.002521515,  0.002174854,  0.001800537,  0.001399517,  0.000971317,  0.000515938,
     0.000033379, -0.000475883, -0.001011848, -0.001573563, -0.002161503, -0.002774239, -0.003411293, -0.004072189,
    -0.004756451, -0.005462170, -0.006189346, -0.006937027, -0.007703304, -0.008487225, -0.009287834, -0.010103703,
    -0.010933399, -0.011775017, -0.012627602, -0.013489246, -0.014358521, -0.015233517, -0.016112804, -0.016994476,
    -0.017876148, -0.018756866, -0.019634247, -0.020506859, -0.021372318, -0.022228718, -0.023074150, -0.023907185,
    -0.024725437, -0.025527000, -0.026310921, -0.027073860, -0.027815342, -0.028532982, -0.029224873, -0.029890060,
    -0.030526638, -0.031132698, -0.031706810, -0.032248020, -0.032754898, -0.033225536, -0.033659935, -0.034055710,
    -0.034412861, -0.034730434, -0.035007000, -0.035242081, -0.035435200, -0.035586357, -0.035694122, -0.035758972,
     0.035780907,
]

def build_D512():
    C = [0.0] * 512
    for i in range(257):
        sgn = -1.0 if ((i // 64) % 2 == 1) else 1.0
        C[i] = ENWINDOW_HALF[i] * sgn
    for i in range(257, 512):
        C[i] = C[512 - i]
    D = [0.0] * 512
    for i in range(512):
        sgn = -1.0 if ((i // 64) % 2 == 1) else 1.0
        D[i] = C[i] * sgn * 32.0
    return D

def extract_c_array(src: str, name: str) -> list[int]:
    m = re.search(rf"\b{name}\s*\[[^\]]*\]\s*=\s*\{{([^}}]+)\}}", src, re.S)
    assert m, f"Array {name} not found in reference"
    return [int(x.strip()) for x in m.group(1).split(",") if x.strip()]

def q28(x: float) -> int:
    v = int(round(x * (1 << 28)))
    if v > 0x7FFFFFFF: v = 0x7FFFFFFF
    if v < -0x80000000: v = -0x80000000
    return v

def emit_blob(name: str, data: bytes) -> str:
    hx = "".join(f"\\x{b:02x}" for b in data)
    return f"fn {name}() -> u64 {{\n    return \"{hx}\"\n}}\n"

def main():
    ref = open("/tmp/minimp3_ref.h").read()
    tabs     = extract_c_array(ref, "tabs")
    tab32    = extract_c_array(ref, "tab32")
    tab33    = extract_c_array(ref, "tab33")
    tabindex = extract_c_array(ref, "tabindex")
    linbits  = extract_c_array(ref, "g_linbits")

    print(f"Huffman tables: tabs={len(tabs)} i16, tab32={len(tab32)} u8, tab33={len(tab33)} u8")

    # 1. Polyphase D[512] in Q1.28 i32
    D = build_D512()
    d512_bytes = b"".join(struct.pack("<i", q28(x)) for x in D)

    # 2. Polyphase synthesis cosine matrix [64][32] in Q1.28 i32
    #    N[i][k] = cos((16 + i) * (2*k + 1) * pi / 64)
    synth_cos = bytearray()
    for i in range(64):
        for k in range(32):
            synth_cos += struct.pack("<i", q28(math.cos((16 + i) * (2 * k + 1) * math.pi / 64.0)))

    # 3. IMDCT 36-point cos [36][18] in Q1.28 i32
    imdct36_cos = bytearray()
    for i in range(36):
        for k in range(18):
            imdct36_cos += struct.pack("<i", q28(math.cos(math.pi / 72.0 * (2 * i + 1 + 18) * (2 * k + 1))))

    # 4. IMDCT 12-point cos [12][6] in Q1.28 i32
    imdct12_cos = bytearray()
    for i in range(12):
        for k in range(6):
            imdct12_cos += struct.pack("<i", q28(math.cos(math.pi / 24.0 * (2 * i + 1 + 6) * (2 * k + 1))))

    # 5. IMDCT windows win[4][36] in Q1.28 i32
    #    0: normal, 1: start, 2: short (12 samples repeated/used for 3 short blocks), 3: stop
    win = [[0.0] * 36 for _ in range(4)]
    for i in range(36):
        win[0][i] = math.sin(math.pi / 36.0 * (i + 0.5))
    for i in range(18):
        win[1][i] = math.sin(math.pi / 36.0 * (i + 0.5))
    for i in range(18, 24):
        win[1][i] = 1.0
    for i in range(24, 30):
        win[1][i] = math.sin(math.pi / 12.0 * (i - 18 + 0.5))
    for i in range(12):
        win[2][i] = math.sin(math.pi / 12.0 * (i + 0.5))
    for i in range(6, 12):
        win[3][i] = math.sin(math.pi / 12.0 * (i - 6 + 0.5))
    for i in range(12, 18):
        win[3][i] = 1.0
    for i in range(18, 36):
        win[3][i] = math.sin(math.pi / 36.0 * (i + 0.5))
    win_bytes = b"".join(struct.pack("<i", q28(x)) for row in win for x in row)

    # 6. Alias reduction butterfly cs[8] and ca[8] in Q1.28 i32
    ci = [-0.6, -0.535, -0.33, -0.185, -0.095, -0.041, -0.0142, -0.0037]
    cs = [1.0 / math.sqrt(1.0 + c * c) for c in ci]
    ca = [c / math.sqrt(1.0 + c * c) for c in ci]
    alias_bytes = b"".join(struct.pack("<i", q28(x)) for x in (cs + ca))

    # 7. pow43[8207] as u32 in Q20.12 (value * 4096)
    pow43_bytes = b"".join(struct.pack("<I", int(round((i ** (4.0 / 3.0)) * 4096.0))) for i in range(8207))

    # 8. pow2_q[4] = [2^(0/4), 2^(1/4), 2^(2/4), 2^(3/4)] in Q1.28
    pow2q_bytes = b"".join(struct.pack("<i", q28(2.0 ** (k / 4.0))) for k in range(4))

    # 9. Scalefactor bands (MPEG-1: 44.1kHz, 48kHz, 32kHz) cumulative offsets (u16)
    sfb_long = [
        [0,4,8,12,16,20,24,30,36,44,52,62,74,90,110,134,162,196,238,288,342,418,576], # 44.1k
        [0,4,8,12,16,20,24,30,36,42,50,60,72,88,106,128,156,190,230,276,330,384,576], # 48k
        [0,4,8,12,16,20,24,30,36,44,54,66,82,102,126,156,194,240,296,364,448,550,576], # 32k
    ]
    sfb_short = [
        [0,4,8,12,16,22,30,40,52,66,84,106,136,192], # 44.1k
        [0,4,8,12,16,22,28,38,50,64,80,100,126,192], # 48k
        [0,4,8,12,16,22,30,42,58,78,104,138,180,192], # 32k
    ]
    sfb_long_bytes  = b"".join(struct.pack("<H", v) for row in sfb_long for v in row)
    sfb_short_bytes = b"".join(struct.pack("<H", v) for row in sfb_short for v in row)

    # 10. Huffman blobs
    huff_tabs_bytes  = b"".join(struct.pack("<h", v) for v in tabs)
    huff_idx_bytes   = b"".join(struct.pack("<h", v) for v in tabindex)
    huff_lin_bytes   = bytes(linbits)
    huff_t32_bytes   = bytes(tab32)
    huff_t33_bytes   = bytes(tab33)

    # 11. Intensity stereo ratios is_ratio[7] = tan(i * pi / 12) -> L/(L+R), R/(L+R) in Q1.28
    is_l = []
    is_r = []
    for i in range(7):
        t = math.tan(i * math.pi / 12.0)
        is_l.append(t / (1.0 + t))
        is_r.append(1.0 / (1.0 + t))
    is_bytes = b"".join(struct.pack("<i", q28(x)) for x in (is_l + is_r))

    out_path = os.path.join(os.path.dirname(__file__), "..", "src", "mp3_tables.kr")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("// GENERATED by tools/gen_mp3_tables.py -- ISO/IEC 11172-3 MPEG-1 Layer III tables\n")
        f.write("// Pure read-only W^X blobs for src/mp3_decoder.kr\n\n")
        f.write(emit_blob("mp3_tbl_d512", d512_bytes))
        f.write(emit_blob("mp3_tbl_synth_cos", bytes(synth_cos)))
        f.write(emit_blob("mp3_tbl_imdct36_cos", bytes(imdct36_cos)))
        f.write(emit_blob("mp3_tbl_imdct12_cos", bytes(imdct12_cos)))
        f.write(emit_blob("mp3_tbl_win", win_bytes))
        f.write(emit_blob("mp3_tbl_alias", alias_bytes))
        f.write(emit_blob("mp3_tbl_pow43", pow43_bytes))
        f.write(emit_blob("mp3_tbl_pow2q", pow2q_bytes))
        f.write(emit_blob("mp3_tbl_sfb_long", sfb_long_bytes))
        f.write(emit_blob("mp3_tbl_sfb_short", sfb_short_bytes))
        f.write(emit_blob("mp3_tbl_huff_tabs", huff_tabs_bytes))
        f.write(emit_blob("mp3_tbl_huff_idx", huff_idx_bytes))
        f.write(emit_blob("mp3_tbl_huff_lin", huff_lin_bytes))
        f.write(emit_blob("mp3_tbl_huff_t32", huff_t32_bytes))
        f.write(emit_blob("mp3_tbl_huff_t33", huff_t33_bytes))
        f.write(emit_blob("mp3_tbl_is_ratio", is_bytes))

    total_bytes = (
        len(d512_bytes) + len(synth_cos) + len(imdct36_cos) + len(imdct12_cos)
        + len(win_bytes) + len(alias_bytes) + len(pow43_bytes) + len(pow2q_bytes)
        + len(sfb_long_bytes) + len(sfb_short_bytes) + len(huff_tabs_bytes)
        + len(huff_idx_bytes) + len(huff_lin_bytes) + len(huff_t32_bytes)
        + len(huff_t33_bytes) + len(is_bytes)
    )
    print(f"Wrote {out_path} ({total_bytes} raw table bytes)")

if __name__ == "__main__":
    main()
