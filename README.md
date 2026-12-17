# hpbs_abct
The repository for Paper: Highly-Probable Boomerang Switch (HPBS) Pattern


# 🔍 ARX Boomerang Trail Search: CHAM-64 & SPARX-64

This repository contains all necessary files to launch a boomerang trail search on two ARX-based block ciphers: **CHAM-64** and **SPARX-64**, using the CryptoSMT framework.

---

## 🚀 Getting Started

### 1. Install Dependencies

- Clone and install [**CryptoSMT**](https://github.com/username/CryptoSMT) along with its required solvers.
- Follow the installation instructions provided in the CryptoSMT repository.

---

### 2. Integrate Files into CryptoSMT

After setting up CryptoSMT, copy the following files and folders into the appropriate directories:

| Source Path                          | Destination Path within CryptoSMT         | Description                                             |
|-------------------------------------|-------------------------------------------|---------------------------------------------------------|
| `abct_cpp/`                         | `CryptoSMT/abct_cpp/`  (root directory)  | C++ code for ABCT probability evaluation                |
| `ciphers/sparxroundBoom.py`         | `CryptoSMT/ciphers/`                      | SMT model for SPARX with HPBS patterns                  |
| `ciphers/chamBoom.py`              | `CryptoSMT/ciphers/`                      | SMT model for CHAM with HPBS patterns                   |
| `cryptanalysis/newBoom.py`         | `CryptoSMT/cryptanalysis/`               | Boomerang search logic                                  |
| `newcryptosmt-arx.py`              | `CryptoSMT/` (root directory)             | Entry point script to launch ARX boomerang search       |
| `examples/chamBoom.yaml`           | `CryptoSMT/examples/`                     | Configuration for CHAM-64 search                        |
| `examples/sparxroundBoom.yaml`     | `CryptoSMT/examples/`                     | Configuration for SPARX-64 search                       |
| `paper/verify_cham_components.cpp` | Standalone C++ program                    | Experimental verification of practical CHAM-64 component differentials |
| `paper/verify_sparx_components.cpp` | Standalone C++ program                   | Experimental verification of practical SPARX-64 component differentials |

---

### 3. Launching the Boomerang Trail Search

Run the following command from the root of your CryptoSMT directory:

```bash
python newcryptosmt-arx.py --inputfile chamBoom.yaml
```

### Matched search comparison (Table 11)

The four fixed endpoint and component-weight settings are in [cases.json](paper/matched-search/cases.json). The runner leaves both switch boundaries free. It applies the paper's (0,2) rule at the modular-addition inputs in the filtered arm and uses the same model, weights and validation procedure in the unfiltered arm. Each arm has 60 seconds per run. The reported runs used Python 3, STP 2.3.3 (one solver thread), Apple Clang and macOS on an Apple M3 Pro. The runner uses macOS `sysctl` for hardware reporting.

Use the [CryptoSMT fork at the tested revision](https://github.com/yenyee912/cryptosmt/tree/003834dba92838fa4b07b687c1a9b92e081daeeb) for the supporting Python modules. From this repository's root, with `stp` and `clang++` on your path, run:

```sh
python3 -B paper/matched-search/run.py --cryptosmt /path/to/cryptosmt --suite reference --output reference-replay.json
python3 -B paper/matched-search/run.py --cryptosmt /path/to/cryptosmt --suite cham35 --output cham35-replay.json
```

The measured [13-round SPARX and 36-round CHAM runs](paper/matched-search/reference.json) and [both 35-round CHAM runs](paper/matched-search/cham35.json) contain the per-repetition counts, best single-pair weight, time to first valid pair, and total wall time including filtering and validation. A null first-hit time with an exhausted status means that no valid pair exists under that arm's constraints.

### Experimental Verification

The practical CHAM-64 component trails used in the paper can be sampled with:

```bash
g++ -O3 -std=c++17 paper/verify_cham_components.cpp -o paper/verify_cham_components
./paper/verify_cham_components 4194304 16 0x485042535f414243
```

The first argument is the number of plaintext pairs per key, the second is the number of random keys, and the third is the random seed.

The practical SPARX-64 component trails can be sampled with:

```bash
g++ -O3 -std=c++17 paper/verify_sparx_components.cpp -o paper/verify_sparx_components
./paper/verify_sparx_components 67108864 0x53504152585f4850
```

The lower SPARX component starts at round 1, matching the `X01/Y01 -> X07/Y07` indexing in `examples/sparxroundBoom.yaml`.

The random-sampling check used for Algorithm 2 can be reproduced with:

```bash
g++ -O3 -std=c++17 paper/algo2.cpp -o paper/algo2
./paper/algo2
```

The script first generates complete 16-bit words and then injects the corresponding 4-bit HPBS pattern into the least significant bits. For the archived `(alpha, alpha') = (0x0, 0x2)` sample in `paper/verification-0x0-0x2.txt`, 79 valid switches were found from 384 samples (20.57%). This rate is pattern-dependent and should be interpreted as an empirical filter result, not as a universal HPBS probability.

## 📌 Notes
chamBoom.py and sparxroundBoom.py are SMT models that integrate Highly Probable Boomerang Switch (HPBS) patterns.

- To apply this technique to a different ARX cipher:

1. Build the cipher's SMT model.

2. Integrate suitable HPBS patterns.

3. Add corresponding code/function to analyse and extract your cipher trail in `cryptanalysis/newBoom.py`.

4. Refer to the related research article for guidance on how to replicate step 1-3.

## 📚 Citation
If you use this tool in your work, please consider citing the associated paper (link/article to be added here).
