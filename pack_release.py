#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把各 job 的 artifact 合并成 PDF zip + MD zip + manifest.jsonl, 供 Release 发布。

用法: python3 pack_release.py <parts_dir> <out_dir> <tag>
产出: out/pdf_<tag>.zip, out/md_<tag>.zip, out/manifest_<tag>.jsonl
"""
import glob, json, os, sys, zipfile

parts_dir, out_dir, tag = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(out_dir, exist_ok=True)

# --- 合并清单 ---
manifest = []
for p in sorted(glob.glob(os.path.join(parts_dir, '*', 'result_*.json'))):
    try:
        with open(p, encoding='utf-8') as f:
            manifest.append(json.load(f))
    except Exception as e:
        print(f'[pack] 跳过坏清单 {p}: {e}')
manifest.sort(key=lambda x: x.get('code', ''))
mpath = os.path.join(out_dir, f'manifest_{tag}.jsonl')
with open(mpath, 'w', encoding='utf-8') as f:
    for m in manifest:
        f.write(json.dumps(m, ensure_ascii=False) + '\n')

# --- 打包 PDF / MD ---
pdfs = sorted(glob.glob(os.path.join(parts_dir, '*', '*.pdf')))
mds = sorted(glob.glob(os.path.join(parts_dir, '*', '*.md')))


def zipup(paths, zpath):
    with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in paths:
            z.write(p, arcname=os.path.basename(p))


pzip = os.path.join(out_dir, f'pdf_{tag}.zip')
mzip = os.path.join(out_dir, f'md_{tag}.zip')
zipup(pdfs, pzip)
zipup(mds, mzip)

ok = sum(1 for m in manifest if m.get('status') == 'OK')
nomatch = sum(1 for m in manifest if m.get('status') == 'NOMATCH')
err = len(manifest) - ok - nomatch
print(f'[pack] PDF {len(pdfs)} 个 -> {os.path.basename(pzip)} '
      f'({os.path.getsize(pzip)/1e6:.2f}MB)')
print(f'[pack] MD  {len(mds)} 个 -> {os.path.basename(mzip)} '
      f'({os.path.getsize(mzip)/1e6:.2f}MB)')
print(f'[pack] 清单 {len(manifest)} 条: OK={ok} NOMATCH={nomatch} 其他={err} '
      f'-> {os.path.basename(mpath)}')
