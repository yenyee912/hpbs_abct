"""Wall-clock comparison at the published reduced-round endpoint/weight settings."""
import argparse
import csv
import hashlib
import importlib.util
import io
import json
import math
import platform
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1]
BUDGET = 60
clock = time.monotonic
MODELS = {
    "SPARX": ("sparxroundBoom.py", "SPARXRoundCipher", "zero1switch", ["X0","X1","Y0","Y1"], ["wl","wr"]),
    "CHAM": ("chamBoom.py", "CHAMCipher", "zero2switch", ["X0","X1","X2","X3"], ["w"]),
}

def pattern(cipher, upper):
    if cipher == "SPARX":
        assert upper == 6
        return ["Y06[10:7] = 0bin0000", "Y16[3:0] = 0bin0010", "Y07[1:1] = BVXOR(Y07,Y17)[3:3]"]
    lower = upper + 1
    if upper % 2:
        return [f"X0{upper}[3:0] = 0bin0000", f"X1{upper}[11:8] = 0bin0010",
                f"X3{lower}[2:2] = X0{lower}[9:9]"]
    # ROL1 input: low nibble 0010 requires source bits 2..0 = 001 and bit 15 = 0.
    return [f"X0{upper}[3:0] = 0bin0000", f"X1{upper}[2:0] = 0bin001",
            f"X1{upper}[15:15] = 0bin0", f"X3{lower}[9:9] = X0{lower}[0:0]"]

def ror(word, count):
    return ((word >> count) | (word << (16-count))) & 0xffff

def local_inputs(cipher, upper, lower, round_index):
    if cipher == "CHAM":
        if round_index % 2 == 0:
            return [(upper[0],ror(upper[1],15),ror(lower[3],8),ror(lower[0],15))]
        return [(upper[0],ror(upper[1],8),ror(lower[3],1),ror(lower[0],8))]
    return [(ror(upper[i],7),upper[i+1],lower[i],ror(lower[i]^lower[i+1],2))
            for i in (0,2)]

def build_query(folder, cipher, on, case):
    filename, cls, selector, words, weight_words = MODELS[cipher]
    module_path = SOURCE/"cryptosmt/ciphers"/filename
    module_spec = importlib.util.spec_from_file_location("cipher_model",module_path)
    implementation = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(implementation)
    model = getattr(implementation,cls)()
    def predicate(stream,*_):
        if on:
            for exp in pattern(cipher, upper):
                stream.write(f"ASSERT({exp});\n")
    setattr(model,selector,predicate)
    u,l = case
    upper = u["rounds"]
    lower = l["rounds"]
    rounds = upper+lower+1
    indices = (upper,upper+1)
    fixed = {f"{w}{i}":"0hex"+v for i,vs in [(0,u["input"]),(rounds,l["output"])]
             for w,v in zip(words,vs)}
    weights = [u["weight_cap"],l["weight_cap"]]
    q = folder/"instance.cvc"
    model.createSTP(q,dict(wordsize=16,rounds=rounds,sweight=sum(weights),skipround=99,
                           switchround=upper+1,uppertrail=upper,lowertrail=lower,
                           fixedVariables=fixed,blockedCharacteristics=[],iterative=False))
    extra = [f"ASSERT({w}{upper} = 0hex0000);" for w in weight_words]
    for name,rr,wt in zip(["uw","lw"],[range(upper),range(upper+1,rounds)],weights):
        extra.extend([name+": BITVECTOR(16);",
            stpcommands.getWeightString([f"{w}{i}" for w in weight_words for i in rr],16,1,name),
            f"ASSERT({name} = 0hex{wt:04x});"])
    header,query = q.read_text().split("QUERY(FALSE);")
    return q,header+"\n".join(extra)+"\n","QUERY(FALSE);"+query,words,indices,fixed,weights

def execute(folder,cipher,on,case):
    start = clock()
    deadline = start+BUDGET
    def call(args,**kwargs):
        left = deadline-clock()
        if left <= 0:
            raise subprocess.TimeoutExpired(args,0)
        return subprocess.run(args,capture_output=True,text=True,check=True,timeout=left,**kwargs)
    if on:
        call([folder/"filter"],cwd=folder)
        with (folder/"HPBS_results.csv").open() as src:
            rows = csv.reader(src)
            next(rows)
            pairs = {(b,d) for a,p,b,d in ([int(v,16) for v in row] for row in rows) if (a,p)==(0,2)}
        assert pairs == {(b,d) for b in range(16) for d in range(16) if (b&2)==(d&2)}
    filtered = clock()
    q,header,query,words,indices,fixed,weights = build_query(folder,cipher,on,case)
    hash_input = hashlib.sha256((header+query).encode()).hexdigest()
    initial = clock()
    blocks = io.StringIO()
    seen = set()
    positive_weights = []
    checked = 0
    first_valid = None
    stage = "solve"
    try:
        while True:
            stage = "solve"
            q.write_text(header+blocks.getvalue()+query)
            output = call(["stp","--CVC","--threads","1",q]).stdout
            if "Invalid." not in output:
                assert "Valid." in output
                status = "exhausted"
                break
            vals = {k:int(v,16) for k,v in re.findall(r"ASSERT\(\s*(\w+)\s*=\s*0(?:x|hex)([0-9a-fA-F]+)\s*\)",output)}
            assert all(vals[k]==int(v[4:],16) for k,v in fixed.items())
            assert weights == [vals["uw"],vals["lw"]]
            names = [f"{w}{i}" for i in indices for w in words]
            key = tuple(vals[k] for k in names)
            assert key not in seen
            seen.add(key)
            tuples = local_inputs(cipher,key[:4],key[4:],indices[0])
            if on:
                a,p,b,d = tuples[-1]
                assert (a&15,p&15)==(0,2) and (b&2)==(d&2)
            stage = "local validation"
            args = [str(x) for t in tuples for x in t]
            probs = list(map(float,call([folder/"local",*args]).stdout.split()))
            assert len(probs)==len(tuples) and all(0<=p<=1 for p in probs)
            if clock()>deadline:
                raise subprocess.TimeoutExpired("local",BUDGET)
            checked += 1
            if math.prod(probs)>0:
                positive_weights.append(2*sum(weights)-math.log2(math.prod(probs)))
                if first_valid is None:
                    first_valid = clock()-start
            identity = {k:f"0hex{vals[k]:04x}" for k in names}
            stpcommands.blockCharacteristic(blocks,SimpleNamespace(characteristic_data=identity),16)
            blocks.write("\n")
    except subprocess.TimeoutExpired:
        status = f"budget reached during {stage}"
    return dict(cipher=cipher,on=on,status=status,returned=len(seen),checked=checked,
                positive=len(positive_weights),best_weight=min(positive_weights,default=None),
                first_positive_s=first_valid,filter_s=filtered-start,model_s=initial-filtered,
                total_s=clock()-start,initial_query_sha256=hash_input)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cryptosmt", required=True, type=Path, help="Root of the CryptoSMT fork")
    parser.add_argument("--suite", choices=["reference", "cham35"], required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new output file for this run.")
    sys.path.insert(0, str(args.cryptosmt.resolve()))
    global stpcommands
    from parser import stpcommands

    entries = json.loads((HERE/"cases.json").read_text())
    names = ["CHAM-35-17","CHAM-35-16"] if args.suite=="cham35" else ["SPARX-13","CHAM-36"]
    cases = {name:entries[name]["segments"] for name in names}
    reference_tuples = {
        "SPARX-13": [(0x8a04,0x0747,0,0),(0x8000,0x0542,0x0a20,0x5209)],
        "CHAM-36": [(0x400,0x400,0x4000,0x82)],
        "CHAM-35-17": [(0x0100,0x8102,0x1000,0x8000)],
        "CHAM-35-16": [(0x0002,0x0402,0x0040,0x2001)],
    }
    for name,(u,l) in cases.items():
        upper = [int(x,16) for x in u["output"]]
        lower = [int(x,16) for x in l["input"]]
        assert local_inputs(entries[name]["cipher"],upper,lower,u["rounds"]) == reference_tuples[name]
    report = dict(budget_s=BUDGET,solver=subprocess.check_output(["stp","--version"],text=True).splitlines()[0],
        threads=1,chip=subprocess.check_output(["sysctl","-n","machdep.cpu.brand_string"],text=True).strip(),
        ram_bytes=int(subprocess.check_output(["sysctl","-n","hw.memsize"])),macOS=platform.mac_ver()[0],
        cases={c:dict(input=u["input"],output=l["output"],split=[u["rounds"],1,l["rounds"]],
                      weights=[u["weight_cap"],l["weight_cap"]]) for c,(u,l) in cases.items()},
        rule="(0,2) on normalized addition inputs, with equal beta/beta-prime bit 1. Only outer endpoints fixed. Distinct candidates project to the eight switch-boundary words. No cross-trial pooling.",
        trials=[])
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        wrapper=folder/"wrapper.cpp"
        wrapper.write_text('#include <cstdio>\n#include <cstdlib>\n#include "abct_prob.hpp"\nint main(int n,char **v){for(int i=1;i+3<n;i+=4)std::printf("%.20Lg\\n",abct_prob(std::atoi(v[i]),std::atoi(v[i+1]),std::atoi(v[i+2]),std::atoi(v[i+3])));}\n')
        cpp=SOURCE/"cryptosmt/abct_cpp"
        subprocess.run(["clang++","-O3","-std=c++17","-I",cpp,wrapper,cpp/"abct_prob.cpp","-o",folder/"local"],check=True)
        subprocess.run(["clang++","-O2","-std=c++17",SOURCE/"paper/algo1.cpp","-o",folder/"filter"],check=True)
        for rep in [1,2]:
            for c in (names if rep==1 else reversed(names)):
                for on in ([True,False] if (c==names[0])==(rep==1) else [False,True]):
                    result=execute(folder,entries[c]["cipher"],on,cases[c])
                    result["case"]=c
                    result["rep"]=rep
                    report["trials"].append(result)
                    dest=args.output
                    tmpfile=dest.with_suffix(".partial")
                    tmpfile.write_text(json.dumps(report,indent=2)+"\n")
                    tmpfile.replace(dest)
                    print(c,on,rep,result["status"],result["checked"],result["positive"],flush=True)

if __name__=="__main__":
    main()
