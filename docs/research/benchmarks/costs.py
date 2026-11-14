N = [10_000, 100_000, 1_000_000]
IN, OUT = 800, 100
PREFIX = 5000
CHUNKS_PER_DOC = 6  # 5k-token doc / ~800-token chunks

def money(x): return f"${x:,.2f}"

# name: (in, out, cache_read, cache_write_5m)  per 1M tokens
models = {
 "Claude Haiku 5.5": (0.10, 0.50, 0.01, 0.125),
 "Gemini 3.1 Flash-Lite (paid)": (0.25, 1.50, 0.025, None),
 "Gemini 3.5 Flash-Lite (paid)": (0.30, 2.50, 0.03, None),
 "gpt-5-nano": (0.05, 0.40, 0.005, None),
 "gpt-6-luna": (0.10, 0.50, 0.01, None),
 "DeepSeek flash (peak)": (0.30, 1.20, 0.006, None),
 "DeepSeek flash (off-peak)": (0.15, 0.60, 0.003, None),
 "Mistral Small 4 (unverified)": (0.15, 0.60, None, None),
}
print("== Variant A: 800 in + 100 out, no cache")
for name, (pi, po, cr, cw) in models.items():
    per = (IN*pi + OUT*po)/1e6
    row = [money(per*n) for n in N]
    batch = [money(per*n*0.5) for n in N]
    print(name, "sync", row, "batch50%", batch)

print("== Variant B: 5k cached prefix + 800 in + 100 out")
for name, (pi, po, cr, cw) in models.items():
    if cr is None:
        continue
    # sync, cache write amortised over CHUNKS_PER_DOC (1 write, rest reads)
    if cw is None:
        cw_eff = pi  # no write premium (implicit caching) -> treat write as normal input
    else:
        cw_eff = cw
    prefix = (PREFIX*cw_eff/CHUNKS_PER_DOC + PREFIX*cr*(CHUNKS_PER_DOC-1)/CHUNKS_PER_DOC)/1e6
    per = prefix + (IN*pi + OUT*po)/1e6
    nocache = ((PREFIX+IN)*pi + OUT*po)/1e6
    print(name, "cached", [money(per*n) for n in N], "uncached-ref", [money(nocache*n) for n in N], "batch+cache", [money(per*n*0.5) for n in N])

# Rate limited wall clock (Anthropic Haiku 5.5): per-minute caps from docs
tiers = {"Start": (4000, 2_000_000, 400_000), "Build": (10_000, 5_000_000, 1_000_000), "Scale": (13_000, 10_000_000, 2_000_000)}
print("== Haiku 5.5 sync throughput (calls/min) and wall-clock")
for t, (rpm, itpm, otpm) in tiers.items():
    # variant A: input uncached 800
    a = min(rpm, itpm/IN, otpm/OUT)
    # variant B: ITPM counts uncached input + cache writes. writes happen 1/6 of calls (5000 tokens), + 800 uncached
    itok = IN + PREFIX/CHUNKS_PER_DOC
    b = min(rpm, itpm/itok, otpm/OUT)
    print(t, "A calls/min", round(a), [f"{n/a/60:.1f} h" for n in N], "| B calls/min", round(b), [f"{n/b/60:.1f} h" for n in N])
