# MiniPool v0.3.2 — Core v0.3.3 and reliability (developer preview)

- Official Windows and Linux x64 VargaMesh Core v0.3.3 archives pinned to verified SHA-256 manifest and individual archive digests. Linux container retains the upstream Core MIT license notice.
- Job recovery after temporary RPC failure, full template identity checks, canonical BIP34 child height and unique synthetic parent commitments.
- Duplicate detection uses the effective rolled parent version, not optional field syntax. A valid child-target candidate is not discarded merely because fixed share difficulty is stricter.
- Connection limit reserves slots before thread creation, local cookie RPC ignores proxy environment and refuses redirects, invalid configuration fails closed.
- The fixed 1% VMESH developer output, VMESH-only synthetic AuxPoW chain ID 22093, V1 Stratum, default ports, and manual/own-node workflow are unchanged. No BTC mining, no automatic pool redirects, no VarDiff or SV2.
- Verification: actual modified low-PoW v0.3.3 native regtest with isolated network, real Stratum V1/BIP310, native proposal and submitblock, canonical block at height 1 with exact 24.75/0.25 VMESH and witness. This is NOT a stock mainnet ASIC block or external audit. 
- Windows ZIP remains unsigned. Verify its published SHA-256 checksum; existing binary selections/data are not silently replaced. Stop the owned node before intentional upgrades, preserve the existing chain directory and use official Core.
- Hosted alternative: [MiningHashPool VMESH SOLO](https://mininghashpool.com/pool/vmesh/) ([connect](https://mininghashpool.com/connect/)), separate service and rules. [BTC+VMESH MergedSOLO](https://mergedsolo.vargamesh.com/) is also separate and supports two chains. MiniPool has no automatic redirect.

No guarantee of profitability or block rewards. Keep RPC private and use firewall/VPN for miners, authenticated HTTPS for any remote dashboard.
