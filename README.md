# Bloom Filters: Trading Memory for a Controlled Error Rate

![Domain](https://img.shields.io/badge/domain-data%20structures-blue)
![Type](https://img.shields.io/badge/type-mini--research-green)
![Language](https://img.shields.io/badge/code-Python%203-yellow)
![License](https://img.shields.io/badge/license-MIT-lightgrey)

![Bloom filter architecture](architecture.svg)

## TL;DR

A **Bloom filter** answers one question — *"have I seen this item before?"* — using
nothing but a bit array and a few hash functions. It never misses an item that was
inserted, but it occasionally claims to have seen something it hasn't. In exchange
for that small, tunable error, it uses a **fixed number of bits per item** no matter
how large the items are. In the experiment below, remembering 10,000 email addresses
takes **12.5 KB at ~0.8% false positives**, versus **209 KB** just to store the raw
strings — and the gap only widens as items get bigger.

## The question

> When is it worth answering "probably yes" instead of "definitely yes/no",
> and exactly how much memory does that uncertainty buy?

## Background, in plain words

Imagine a bouncer with a guest list. The exact way is to keep the whole list and
check every name. A Bloom filter is the bouncer who instead keeps a row of
light switches. When a guest arrives, they flip a few switches chosen by rules
based on their name. Later, to check a name, the bouncer looks at that name's
switches:

- **Any switch is off** → that guest definitely never came. *(Certain "no".)*
- **All switches are on** → the guest *probably* came — but other guests may have
  flipped those same switches by coincidence. *(Probable "yes".)*

That asymmetry — certain negatives, probable positives — is the whole trick.
It is perfect as a **pre-check** in front of something expensive: a database
lookup, a disk read, a network call. If the filter says "no", skip the expensive
work entirely. If it says "yes", do the real check; the only cost of being wrong
is one wasted lookup.

Real systems use exactly this: Cassandra and other LSM-tree databases check a
Bloom filter before touching SSTable files on disk, CDNs use them to avoid
caching one-hit-wonder objects, and browsers have used them to check URLs
against malware lists without shipping the whole list.

## How it works

| Component | Plain-words role | Technical detail |
|---|---|---|
| Bit array (`m` bits) | The row of light switches | Starts all zero; only ever flips 0 → 1 |
| Hash functions (`k` of them) | The rules that pick switches from a name | Must look random and be independent |
| Insert | Flip this item's `k` switches on | `bits[h_i(x) mod m] = 1` for each `i` |
| Query | Check this item's `k` switches | Any 0 → absent; all 1 → probably present |

Two design choices matter:

1. **Bits per item (`m/n`)** sets the error rate. More bits, fewer accidental
   collisions, lower false-positive rate.
2. **Number of hashes (`k`)** has an optimum: too few and the array is
   under-used; too many and it fills up too fast. The optimum is
   `k = (m/n) · ln 2`, which fills the array to almost exactly 50%.

The implementation here uses **double hashing** (Kirsch & Mitzenmacher, 2006):
two real hashes `h1`, `h2` are combined as `h1 + i·h2` to simulate `k`
independent hashes, which is proven to behave just as well in practice.

## Method

`bloom_filter.py` inserts 10,000 synthetic email addresses, then probes with
20,000 addresses that were never inserted, sweeping bits-per-item from 4 to 24
with `k` set to its theoretical optimum each time. Measured false-positive
rates are compared against the classic prediction:

```
p ≈ (1 − e^(−k·n/m))^k
```

It also asserts the invariant that makes the structure useful: **zero false
negatives** — every inserted item must be found.

## Findings

Measured on this repository's script (deterministic; re-run to reproduce):

| Bits/item | k | Filter size | Array fill | Measured FPR | Theory FPR |
|---:|---:|---:|---:|---:|---:|
| 4 | 3 | 5,000 B | 52.6% | 14.58% | 14.69% |
| 6 | 4 | 7,500 B | 48.7% | 5.59% | 5.61% |
| 8 | 6 | 10,000 B | 52.8% | 2.26% | 2.16% |
| **10** | **7** | **12,500 B** | **50.5%** | **0.84%** | **0.82%** |
| 12 | 8 | 15,000 B | 48.7% | 0.35% | 0.31% |
| 16 | 11 | 20,000 B | 49.7% | 0.055% | 0.046% |
| 24 | 17 | 30,000 B | 50.8% | 0.005% | 0.001% |

Three observations:

1. **Theory predicts reality well.** Measured rates track the formula closely
   at every size, so you can size a filter on paper before building it.
2. **~10 bits/item is the classic sweet spot** — roughly 1% false positives.
   Each extra ~4.8 bits/item buys another factor of 10 in accuracy
   (the `−log2(p) / ln 2` rule), which is why 16 bits/item lands near 0.05%.
3. **The saving scales with item size, not item count.** The raw strings here
   cost 208,890 bytes before any hash-set overhead — already 16.7× the
   10-bit filter. For 1 KB keys the same filter would be ~800× smaller,
   because its cost per item never changes.

## Code

```python
from bloom_filter import BloomFilter

bf = BloomFilter(num_bits=100_000, num_hashes=7)  # ~10k items @ 10 bits/item
bf.add("user-42@example.com")

"user-42@example.com" in bf   # True  (always, for inserted items)
"nobody@example.com" in bf    # False (~99.2% of the time at this sizing)
```

Run the full experiment:

```bash
python3 bloom_filter.py
```

## Best practices

- **Size for the final `n`, not today's.** A filter that overfills degrades
  fast: doubling the inserted items at fixed `m` roughly squares the error
  term. If `n` is unknown, use a scalable/counting variant.
- **Use it as a gate, not an oracle.** "Probably present" must always fall
  through to an exact check when correctness matters.
- **Pick hash seeds deliberately** if inputs are adversarial — a known hash
  lets an attacker craft false positives on purpose.
- **Budget `k` against CPU.** Every probe costs `k` hash computations; at
  24 bits/item here, `k = 17` — accuracy bought with latency.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| FPR far above theory | Array overfilled (`n` grew past design) | Rebuild with larger `m`; monitor fill ratio |
| FPR far above theory at low fill | Correlated/weak hashes | Use double hashing from a strong digest |
| False negatives appear | Bug — or bits were cleared | Never clear bits; use a counting filter for deletes |
| Need deletions | Plain Bloom filters can't delete | Counting Bloom filter or cuckoo filter |

## Limitations

- **No deletion, no counting, no enumeration** in the classic form — you cannot
  list what was inserted or remove an item (clearing its bits could evict others).
- **Capacity must be known in advance** for the target error rate.
- This study uses synthetic, uniform keys; skewed real workloads and cache
  effects (blocked Bloom filters) change constants, not the shape of the trade-off.
- Alternatives worth knowing: **cuckoo filters** (deletable, often more
  space-efficient at low FPR) and **quotient filters** (cache-friendly).

## References

- B. H. Bloom, "Space/Time Trade-offs in Hash Coding with Allowable Errors",
  *Communications of the ACM*, 1970.
- A. Kirsch & M. Mitzenmacher, "Less Hashing, Same Performance: Building a
  Better Bloom Filter", *ESA 2006*.
- M. Mitzenmacher & E. Upfal, *Probability and Computing*, ch. 5 (hashing).
