import sys
N = [10_000, 100_000, 1_000_000]
def fmt(sec):
    h = sec / 3600
    if h < 1: return f"{sec/60:.0f} min"
    if h < 48: return f"{h:.1f} h"
    return f"{h/24:.1f} d"
# name: (pp tok/s, tg tok/s, source)
rows = {
 "CPU i7-1065G7 Qwen3.5-2B Q4 [M clean]": (77.0, 7.3),
 "CPU i7-1065G7 Qwen3.5-2B Q4 [M loaded]": (33.2, 3.6),
 "CPU i7-1065G7 Gemma4 E4B Q4 [M]": (40.7, 5.6),
 "CPU i7-1065G7 Qwen3.5-4B Q4 [M]": (float(sys.argv[1]) if len(sys.argv) > 1 else 11.2, float(sys.argv[2]) if len(sys.argv) > 2 else 1.3),
 "GPU 12GB (3060-class) 9B Q4 [estimate]": (2000.0, 40.0),
 "GPU 24GB (3090) Gemma4 26B-A4B Q4 [tg S, pp est]": (3000.0, 128.0),
 "Apple Mac mini M4 32GB Qwen3.5-4B [tg S, pp est]": (400.0, 35.0),
}
print("variant A: 800 in + 100 out, no prefix reuse; sequential")
for k, (pp, tg) in rows.items():
    per = 800 / pp + 100 / tg
    print(f"{k}: {per:.1f} s/call ->", [fmt(per * n) for n in N])
print("variant B: 5k prefix, KV prefix reuse within doc (6 chunks/doc): per call = (5000/6+800)/pp + 100/tg")
for k, (pp, tg) in rows.items():
    per = (5000 / 6 + 800) / pp + 100 / tg
    perno = 5800 / pp + 100 / tg
    print(f"{k}: {per:.1f} s/call (no reuse {perno:.1f}) ->", [fmt(per * n) for n in N])
