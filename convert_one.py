#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""单公司年报处理: 官网查年报 -> 下载PDF -> GNN结构化转MD -> 清洗 -> 产出 PDF+MD 到 workdir。

单一职责: 只做转换, 不碰网盘。产物由 collect job 打包发 Release, 网盘上传由沙箱侧完成。
用法: python3 convert_one.py <company_cd> [--workdir ./work]
"""
import argparse, json, os, re, sys, time

import requests
import pymupdf4llm

# ---- 官网参数 (与沙箱一致) ----
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36'
H = {'User-Agent': UA,
     'Referer': 'https://www.neeq.com.cn/disclosureInfoController/disclosure.html',
     'X-Requested-With': 'XMLHttpRequest', 'Accept': '*/*'}
API = 'https://www.neeq.com.cn/disclosureInfoController/productInfoResult.do'
KW = '2018年年度报告'
DOMAIN = 'https://www.neeq.com.cn'


def log(msg):
    print(f'[{time.strftime("%H:%M:%S")}] {msg}', flush=True)


# ---- 清洗: 与沙箱 md_2018_pipeline.py 一字不差 ----
_PIC_BLOCK = re.compile(r'\s*<!-- Start of picture text -->.*?<!-- End of picture text -->\s*', re.S)
_CN_SPACE = re.compile(
    r'(?<=[\u4e00-\u9fff]) +(?=[\u4e00-\u9fff\d])'
    r'|(?<=[\d]) +(?=[\u4e00-\u9fff])'
)


def clean_md(md):
    md = _PIC_BLOCK.sub('\n', md)
    md = re.sub(r'~~2~~\s*018', '2018', md)
    md = md.replace('~~', '')
    md = re.sub(r'</?mark>', '', md)
    md = _CN_SPACE.sub('', md)
    return md


def newsession():
    s = requests.Session()
    try:
        s.get('https://www.neeq.com.cn/disclosureInfoController/disclosure_type.do?type=1&callback=cb',
              headers=H, timeout=20)
    except Exception:
        pass
    return s


def query_annual(s, code):
    """查某公司的年报。返回 (info, reason)。
    reason: None=命中; 'NOMATCH'=官网正常返回但无该年报; 'ERR'=请求/解析异常(可重试)"""
    data = [('callback', 'cb'), ('startTime', ''), ('endTime', ''), ('page', '0'),
            ('companyCd', code), ('keyword', KW), ('siteId', '1'),
            ('sortfield', 'publishDate'), ('sorttype', 'asc'), ('keyword1', ''),
            ('disclosureType[]', '9503'), ('newThreeArray[]', '0'),
            ('newThreeArray[]', '1'), ('newThreeArray[]', '2')]
    try:
        r = s.post(API, data=data, headers=H, timeout=20)
    except Exception:
        return None, 'ERR'
    if r.status_code != 200:
        return None, 'ERR'
    txt = r.text.strip()
    if '(' not in txt:
        return None, 'ERR'
    try:
        j = json.loads(txt[txt.find('(') + 1:txt.rfind(')')])
        lst = j[0]['listInfo']['content']
    except Exception:
        return None, 'ERR'
    annual = [x for x in lst
              if KW in (x.get('disclosureTitle') or '')
              and '摘要' not in x['disclosureTitle']
              and '英文' not in x['disclosureTitle']
              and x.get('destFilePath')]
    if not annual:
        return None, 'NOMATCH'
    annual.sort(key=lambda x: x.get('publishDate') or '9999')
    return annual[0], None


def resolve_annual(code, attempts=6, nomatch_needed=3):
    """带重试地解析年报。返回 (info, status)。NOMATCH 连续3次才判真无; ERR_QUERY 非终态。"""
    nm_streak = 0
    for i in range(attempts):
        s = newsession()
        info, reason = query_annual(s, code)
        if info:
            return info, 'OK'
        if reason == 'NOMATCH':
            nm_streak += 1
            if nm_streak >= nomatch_needed:
                return None, 'NOMATCH'
        else:
            nm_streak = 0
        log(f'  查询第 {i+1}/{attempts} 次: {reason}')
        time.sleep(1.5 * (i + 1))
    return None, 'ERR_QUERY'


def make_filename(code, info):
    title = info.get('disclosureTitle') or ''
    m = re.search(r']?([^:\]]+):' + re.escape(KW), title)
    short = m.group(1).strip() if m else ''
    short = re.sub(r'[\\/:*?"<>|\s]', '', short)
    date = info.get('publishDate') or ''
    return f'{code}_2018_{short}_{KW}_{date}.pdf'


def download_pdf(info, out_path, attempts=6):
    """下载PDF。403 时重试并重建session。"""
    url = DOMAIN + info['destFilePath']
    for i in range(attempts):
        try:
            resp = requests.get(url, headers={'User-Agent': UA,
                                             'Referer': 'https://www.neeq.com.cn/'},
                                timeout=180)
            if resp.status_code == 200 and len(resp.content) > 1000 \
                    and resp.content[:4] == b'%PDF':
                with open(out_path, 'wb') as f:
                    f.write(resp.content)
                return True, len(resp.content)
            log(f'  下载第 {i+1}/{attempts} 次: HTTP {resp.status_code}, '
                f'{len(resp.content)} 字节')
        except Exception as e:
            log(f'  下载第 {i+1}/{attempts} 次异常: {type(e).__name__}')
        time.sleep(2 + i * 2)
    return False, 0


def write_manifest(workdir, code, status, filename='', detail=''):
    p = os.path.join(workdir, f'result_{code}.json')
    with open(p, 'w', encoding='utf-8') as f:
        json.dump({'code': code, 'status': status, 'file': filename,
                   'detail': detail}, f, ensure_ascii=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('code')
    ap.add_argument('--workdir', default='./work')
    args = ap.parse_args()
    code = args.code.strip()
    os.makedirs(args.workdir, exist_ok=True)

    t_all = time.time()
    log(f'=== 处理 {code} ===')

    info, qstatus = resolve_annual(code)
    if not info:
        log(f'RESULT code={code} status={qstatus}')
        write_manifest(args.workdir, code, qstatus)
        # NOMATCH 正常业务结果退出0; ERR_QUERY 非终态退出8
        return 0 if qstatus == 'NOMATCH' else 8

    fn = make_filename(code, info)
    log(f'文件名: {fn}')

    pdf_path = os.path.join(args.workdir, fn)
    ok, size = download_pdf(info, pdf_path)
    if not ok:
        log(f'RESULT code={code} status=ERR_DL')
        write_manifest(args.workdir, code, 'ERR_DL', fn)
        return 4
    log(f'PDF下载完成 {size/1e6:.2f}MB')

    t0 = time.time()
    md = pymupdf4llm.to_markdown(pdf_path, show_progress=False, use_ocr=False)
    conv_s = time.time() - t0
    if not md or not md.strip():
        log(f'RESULT code={code} status=ERR_CONV (MD为空)')
        write_manifest(args.workdir, code, 'ERR_CONV', fn)
        return 5
    md = clean_md(md)
    md_path = os.path.join(args.workdir, fn[:-4] + '.md')
    with open(md_path, 'w', encoding='utf-8') as f:
        f.write(md)
    log(f'GNN转换+清洗完成 {conv_s:.1f}s, MD {len(md)} 字符 -> {os.path.basename(md_path)}')

    log(f'RESULT code={code} status=OK conv={conv_s:.1f}s total={time.time()-t_all:.1f}s')
    write_manifest(args.workdir, code, 'OK', fn, f'conv={conv_s:.1f}s')
    return 0


if __name__ == '__main__':
    sys.exit(main())
