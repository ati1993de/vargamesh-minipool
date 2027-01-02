# Standalone VMESH PPLNS in Miningcore — developer integration notes

**Scope:** VargaMesh Core v0.3.3, SHA-256d, standalone VMESH-only work. This is an integration design and a reproducible node-level interface description, **not a drop-in Miningcore patch, verified Miningcore release, or production payout audit**.

A Miningcore operator can run a VMESH-only PPLNS pool with one VMESH full node and Miningcore's own Stratum service and payout database. Neither Bitcoin Core, a BTC wallet, CKPool nor a separate bridge process is intrinsically required. Miningcore itself must implement the synthetic AuxPoW parent job and proof submission. VMESH requires AuxPoW from mainnet block height 1; directly hashing an ordinary child block header with a rolling child nonce is not valid.

## 1. Confirm the software and network

Use the [official Core v0.3.3 release](https://github.com/ati1993de/vargamesh-core/releases/tag/v0.3.3) and check the published checksums. Before modifying Miningcore, identify its repository URL, exact commit SHA/tag, .NET/OS version and the compile/runtime errors from the previous patch, with credentials removed.

The [original Miningcore repository](https://github.com/oliverw/miningcore) was archived in October 2023; its maintainer explicitly [reported AuxPoW unsupported](https://github.com/oliverw/miningcore/discussions/861). Forks differ. For example, [NINJAK1DD's coin integration notes](https://github.com/NINJAK1DD/miningcore/blob/dev/docs/scrypt-coin-definitions.md) document a specific Litecoin/Dogecoin parent-child coordinator and explicitly require new contracts/tests before adding other auxiliary chains. Its [pooled merged-accounting work](https://github.com/NINJAK1DD/miningcore/issues/117) is not evidence that VMESH standalone mode is implemented. A `coins.json` SHA-256 entry or a generic DOGE merged-mining configuration alone does not provide that mode.

| Mainnet parameter | Value |
|---|---|
| PoW | SHA256d of the AuxPoW parent 80-byte header |
| AuxPoW required | Height 1 onwards |
| Child fixed `nNonce` and chain ID | 22093 = `0x564d` |
| AuxPoW version bit | `1 << 8` (`0x100`) |
| Target spacing / difficulty | 120 s; ASERT, changing per block |
| Initial subsidy / halving | 25 VMESH / 1,051,200 blocks |
| Coinbase maturity | 100 confirmations, consensus maturity; pool may use a more conservative settlement rule |
| Address | VMESH mainnet address, e.g. Bech32 prefix `vm1`; not BTC |
| VMESH Core RPC / P2P | 29667 / 29666, RPC must remain private |

Testnet uses a different chain ID (22094) and address prefix. Do not mix networks or hard-code mainnet data into a testnet operation.

## 2. Prefer the cached native AuxPoW RPC contract

The native methods were added in v0.3.1 and retained in v0.3.3. Existing `getblocktemplate` / `submitblock` remains an alternative for software that constructs an entire child block. For a custodial PPLNS pool where the reward goes to a single dedicated pool wallet first, `createauxblock` is simpler: Core constructs the actual native child coinbase, witness commitment, transactions and final immutable child header. The pool does **not** separately construct or modify that child coinbase.

Use a dedicated pool node/wallet, backed up and kept separate from unrelated funds. Configure authenticated RPC on loopback or a protected private network; never expose node RPC or wallet methods through Stratum or the public web API. For legacy `getauxblock` requests, configure the node with:

```ini
server=1
rpcbind=127.0.0.1
auxpowaddress=vm1REPLACE_WITH_YOUR_POOL_WALLET_ADDRESS
```

Replace the visibly invalid placeholder with a valid receiving address of the pool's VMESH wallet. If using the explicit-address method, the `auxpowaddress` setting is not needed. Use the actual node's authenticated local configuration. Only authorized pool services may issue templates.

Read-only diagnostics and a template request (RPC work creation, not a transaction):

```bash
vargamesh-cli getblockchaininfo
vargamesh-cli getvmeshminingstatus
vargamesh-cli validateaddress "vm1REPLACE_WITH_YOUR_POOL_WALLET_ADDRESS"
vargamesh-cli createauxblock "vm1REPLACE_WITH_YOUR_POOL_WALLET_ADDRESS"
# Legacy work request if auxpowaddress is configured:
vargamesh-cli getauxblock
```

The exact current JSON-RPC method and parameter shape, with placeholders rather than a live job:

```json
{"jsonrpc":"2.0","id":"job-1","method":"createauxblock","params":["vm1REPLACE_WITH_YOUR_POOL_WALLET_ADDRESS"]}
```

The returned object contains `hash`, `chainid`, `previousblockhash`, `coinbasevalue`, `bits`, `height`, `target`, and `_target`. The two target fields are **32-byte little-endian** hex aliases in the native AuxPoW RPC. `hash` and `previousblockhash` are usual RPC display-order hashes. `coinbasevalue` is integer atomic units (100,000,000 per VMESH), including the selected transaction fees. Validate `chainid == 22093`, current tip, height, exact target decoded from `bits`, target range, and mainnet identity before issuing jobs. Do not confuse these LE fields with GBT's human-readable big-endian target.

The node caches at most 128 jobs, 64 MiB combined serialized-template budget and 15-minute monotonic expiry; it rejects stale tip jobs. A node restart loses the cache. Use a shared job per pool payout address and refresh on tip change, mempool update as appropriate or before cache expiry; do not generate one cached child per miner. Explicitly invalidate old jobs on new tip/reorg, and request a new child after restart/expiry.

## 3. Miningcore job manager and Stratum work

The following source class names are from the archived [BitcoinJobManager](https://github.com/oliverw/miningcore/blob/master/src/Miningcore/Blockchain/Bitcoin/BitcoinJobManager.cs), [BitcoinJob](https://github.com/oliverw/miningcore/blob/master/src/Miningcore/Blockchain/Bitcoin/BitcoinJob.cs) and [BitcoinPayoutHandler](https://github.com/oliverw/miningcore/blob/master/src/Miningcore/Blockchain/Bitcoin/BitcoinPayoutHandler.cs); forks require inspection before choosing actual extension points.

Implement a dedicated VMESH standalone-AuxPoW mode rather than changing the default Bitcoin job path:

1. Fetch the native child template through `createauxblock` (or legacy `getauxblock`). Treat the returned child hash and payout as immutable. A reconstructed RPC target must equal the compact target obtained from the child's `bits`.
2. Construct a synthetic parent coinbase with one coinbase input (zero prevout hash, index `0xffffffff`), normal BIP34-style height push for ASIC display compatibility, a short tag, unique connection extranonces and the valid one-chain merged-mining commitment in the coinbase scriptSig. Enforce coinbase scriptSig and serialized proof size bounds. A synthetic parent output may be zero-value OP_RETURN; it is not a BTC reward.
3. For one auxiliary chain, the commitment bytes are `fabe6d6d || child_hash_display_bytes || uint32_le(1) || uint32_le(0)`. The root is reversed relative to the raw internal SHA256d child digest; since the native RPC `hash` is already display order, use those decoded bytes directly (do not reverse them twice). Exactly one marker must immediately precede the root. Tree size 1, tree nonce 0, chain index 0. No true BTC parent chain is involved.
4. Issue conventional SHA-256d Stratum V1 parent work through `mining.notify`: job ID, synthetic prevhash bound to current child tip, coinbase split, parent merkle branch (empty in the one-transaction synthetic construction), version, nBits, time and clean-jobs flag. The full ASIC-hashed message is a **parent** 80-byte header. Store the immutable child hash, proof target and job generation alongside each issued job. Reconstruct the parent coinbase exactly as `coinb1 + extranonce1 + extranonce2 + coinb2`, compute its non-witness txid (raw SHA256d), use the exact parent merkle root, and preserve standard Stratum byte-order conventions. Only the parent nonce/time/negotiated safe version bits may vary; never roll child nonce or child header.
5. On `mining.submit`, validate authorized wallet/worker, extranonce sizes and job ownership, timestamp/version bounds and stale/duplicate status. Evaluate the reconstructed parent-header hash as an unsigned little-endian integer. An eligible share satisfies its **assigned share target**, a candidate independently satisfies the exact VMESH network target. Use full-precision targets, not a floating-point network-difficulty approximation. Count each valid share once at its assigned difficulty; do not infer a candidate from accepted work alone.

The [VargaMesh MiniPool](https://github.com/ati1993de/vargamesh-minipool) implements a standalone synthetic-parent Stratum path as its own SOLO-focused reference. Its payout design/fee are not a ready-made PPLNS implementation.

### Candidate submission

For the single synthetic parent coinbase, the serialized `CAuxPow` bytes must be in this order (native [auxpow.h](https://github.com/ati1993de/vargamesh-core/blob/v0.3.3/src/auxpow.h)):

| Field | Encoding |
|---|---|
| Parent coinbase transaction | Canonical serialized CTransaction, witness-aware if present; for the minimal parent use no witness |
| Legacy hashBlock | 32 zero bytes; not trusted by consensus |
| Parent coinbase merkle branch | CompactSize count 0 for coinbase-only parent |
| Parent coinbase index | signed int32 little-endian 0 |
| Auxiliary merkle branch | CompactSize count 0 for one auxiliary chain |
| Auxiliary chain index | signed int32 little-endian 0 |
| Parent header | Exactly 80 bytes, with merkle root of the actual parent coinbase and actual winning nonce |

Serialize only this proof, **not** a complete child block or the synthetic parent block. Limit 128 KiB. Use the exact child hash associated with the submitted job; the parent's header hash is a different identifier. The native API is:

```json
{"jsonrpc":"2.0","id":"candidate-1","method":"submitauxblock","params":["CHILD_HASH_FROM_JOB","SERIALIZED_CAUXPOW_HEX"]}
```

The legacy equivalent is `getauxblock` with these same two arguments. This is only an interface illustration; the placeholders cannot submit anything. Native success is **boolean true**, false is failure, malformed/unknown/stale input may return a JSON-RPC error. Do not apply the usual Bitcoin `submitblock` success interpretation (JSON null) to this method. On timeout, ambiguous outcome or duplicate, reconcile against the native child block before any new accounting event. Never send a synthetic parent to Bitcoin Core or credit a BTC block.

If the implementation instead uses GBT with custom direct multi-recipient coinbase, GBT requires the AuxPoW bit and fields `auxpow:true`, `auxpow_chainid:22093`, `auxpow_childnonce:22093`, `auxpow_submit:"submitblock"`. That path must serialize the complete child, correct witness commitment, selected native transactions, exact target and attached proof; submitblock uses different response semantics. This is a separate implementation and not required for the single-wallet PPLNS topology.

## 4. Keep PPLNS financial accounting separate

For ordinary Miningcore PPLNS, the native child coinbase pays the dedicated pool address specified by `createauxblock`, with the full native output including fees. Core enforces consensus, not an operator fee or share-based distribution percentage; the MiniPool reference's 1% fee is a MiniPool application policy, **not** a mandatory VMESH network fee. Configure and disclose the pool's own fees explicitly. Never credit the synthetic parent's zero/reward output as VMESH.

- Record accepted work durably in one VMESH pool namespace, in integer/exact units weighted by each accepted share's assigned difficulty; invalid, duplicate and stale shares earn no work credit. Use a reviewed PPLNS window with precise boundaries, not equal per address or simple unweighted share counts.
- On successful native submission, record the **child** height/hash/coinbase txid and exact pool-owned output. Distinguish candidate, accepted, canonical, immature, mature and orphan/reorg outcomes; require a fresh canonical hash at height, verify amount/script, and wait for consensus maturity (100 confirmations; use conservative extra confirmation if policy requires). Do not count repeat submissions as new rewards.
- Payout processing must use only eligible matured funds and exact balances; explicitly account for operator fee, transaction costs, minimum payout and dust carry; ensure conservation, durable/idempotent transactions and reorg/ambiguous-send handling. Check Miningcore's VMESH wallet/address validation, native block classification and wallet send RPC support in the **actual fork**. No payouts until a dedicated test wallet, audited fixtures and full lifecycle tests pass.
- A standard PPLNS pool wallet is custodial. A direct-coinbase PPLNS scheme needs a different immutable multi-recipient child-template and allocation system. Do not advertise one as the other.

## 5. Acceptance checklist and evidence

Before any mainnet rollout: review exact Miningcore code, build with its normal test suite, use disposable offline test-only VMESH regtest or supported testnet, verify a real ASIC's accepted work separately, prove actual native submission and exact payout, then test node restart, job-cache expiry/eviction, bad targets, invalid proof, stale and duplicate candidates, tip change/reorg, maturity and end-to-end PPLNS payment accounting. No force submission of test work to mainnet. Production-ready requires the operator's own end-to-end evidence.

**Verified 2 January 2027, node-level isolated evidence:** an existing VMESH Core v0.3.3 test-only low-PoW regtest build (same native consensus implementation, fixture-specific regtest AuxPoW activation, chain ID 22093, subsidy 25 and halving interval 1,051,200; stock regtest does not enable VMESH AuxPoW) ran with networking disabled. At height 102, native `createauxblock` and `submitauxblock` accepted a genuine solved proof with a witness transaction. Native child nonce was 22093; the single pool wallet received 2,500,002,820 atomic units (25 VMESH + 2,820 fee units), and the witness commitment had zero value. An above-target proof returned false, malformed trailing bytes were rejected, stale/repeated work was rejected. The two-argument native `getauxblock` alias accepted a second solved proof. Canonical output was verified at 100 confirmations. No stock mainnet block, actual Miningcore adapter or physical mining hardware/PPLNS payout lifecycle was tested by this fixture. A legacy zero-argument `getauxblock` request is supported by source with configured `auxpowaddress`; this positive fixture used the explicit-address request, not the zero-argument alias.

### What the operator should provide next

Exact Miningcore repository URL and commit/tag, original Merge Patch and redacted first compile/runtime error, Core version, network, and the intended PPLNS model (wallet-based or direct coinbase). These determine safe patch targets. No pool password, RPC credentials, seed phrase or wallet file is needed for review.

## Deutsch — Kurzfassung

VMESH kann ohne BTC-Node, CKPool oder separaten Bridge-Dienst betrieben werden, aber Miningcore muss selbst ein synthetisches AuxPoW-Parent-Job- und Submit-Modul implementieren. Der native VMESH-Child hat ab Mainnet-Höhe 1 zwingend AuxPoW, feste Nonce/Chain-ID 22093. `createauxblock` erstellt den unveränderlichen Child mit Auszahlung an die Pool-Wallet; `submitauxblock` nimmt den serialisierten Parent-Nachweis entgegen. Der native Zielwert ist in beiden AuxPoW-Target-Feldern little-endian. PPLNS-Anteile, Gebühren, Reife, Reorg und Auszahlungen müssen separat implementiert/geprüft werden. Ein konkreter Miningcore-Patch benötigt zuerst den exakten Fork/Commit und die ursprüngliche Fehlermeldung. Native Offline-Testblöcke sind bestätigt, nicht Miningcore-End-to-End oder Mainnet-Produktion.

## Source and public references

- [VMESH Core v0.3.3 native RPC implementation](https://github.com/ati1993de/vargamesh-core/blob/v0.3.3/src/rpc/mining.cpp), [proof serialization/consensus](https://github.com/ati1993de/vargamesh-core/blob/v0.3.3/src/auxpow.cpp), [template cache](https://github.com/ati1993de/vargamesh-core/blob/v0.3.3/src/rpc/auxpow_template_cache.h), [native RPC documentation](https://github.com/ati1993de/vargamesh-core/blob/v0.3.3/doc/native-auxpow-rpc.md)
- [Stock functional RPC negative tests](https://github.com/ati1993de/vargamesh-core/blob/v0.3.3/test/functional/feature_vmesh_auxpow_rpc.py)
- [VMESH Explorer](https://mempool.vargamesh.com/) for independently reviewing actual canonical blocks.
- [MiningHashPool](https://mininghashpool.com/) is a separate public VMESH mining option and publishes separate SOLO/Together terms; it is not evidence of Miningcore integration or a required external dependency.
