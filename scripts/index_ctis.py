"""Validate local CTIS subset; build JSONL/SQLite indexes and a Chinese report."""
import collections
import hashlib
import json
import re
import sqlite3
import wave
import zlib
from pathlib import Path

from collect_ctis import OUT, URL, REV, save

def main():
    labels=json.loads((OUT/'labels.json').read_text(encoding='utf-8'))
    selection=json.loads((OUT/'selection.json').read_text(encoding='utf-8'))
    inventory=json.loads((OUT/'archive_inventory.json').read_text(encoding='utf-8'))
    expected=[r for r in inventory if r['member'].split('/')[-2] in selection['download_codes'] and r['member'].endswith('.wav')]
    rows=[]
    for src in expected:
        code=src['member'].split('/')[-2]
        name=src['member'].split('/')[-1]
        path=OUT/'audio'/code/name
        data=path.read_bytes()
        assert len(data)==src['bytes'] and zlib.crc32(data)==src['crc32'],path
        with wave.open(str(path),'rb') as wav:
            frames=wav.getnframes(); rate=wav.getframerate(); channels=wav.getnchannels(); bits=wav.getsampwidth()*8
            assert len(wav.readframes(frames))==frames*channels*(bits//8),path
        group='core_plucked' if code in selection['core_codes'] else 'extended_struck' if code in selection['extended_struck_codes'] else 'reference_bowed' if code in ['L0313','L0314'] else 'review_friction'
        tags=[t for t in ['乐曲片段','音阶','空弦音','自然衰减','演奏技法','演奏技巧'] if t in name]
        rep=re.search(r'第([一二三四五六七八九十0-9]+)遍',name)
        dynamics=re.search(r'力度(中强|中弱|很强|很弱|强|弱|中)',name)
        tempo=re.search(r'(?:速度)?(慢速|中速|快速|慢|快)',name)
        work=re.findall(r'《([^》]+)》',name)
        description=re.sub(r'^.*?[】〗]\s*','',path.stem)
        desc_group=re.sub(r'第[一二三四五六七八九十0-9]+遍','',description)
        row={'id':hashlib.sha256(src['member'].encode()).hexdigest()[:20], 'code':code,
             'cname':labels[code][0], 'pinyin':labels[code][1], 'subset':group,
             'relative_path':path.relative_to(OUT).as_posix(), 'filename':name,
             'duration_s':frames/rate,'sample_rate_hz':rate,'channels':channels,'bits_per_sample':bits,
             'frames':frames,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest(),
             'zip_crc32':f"{src['crc32']:08x}",'archive_member':src['member'],
             'source_url':URL,'source_revision':REV,'tags':tags,'description_from_filename':description,
             'repeat_from_filename':rep.group(1) if rep else None,
             'dynamics_from_filename':dynamics.group(1) if dynamics else None,
             'tempo_from_filename':tempo.group(1) if tempo else None,
             'works_from_filename':work,
             'has_decay_keyword':'自然衰减' in name,
             'has_bow_keyword':bool(re.search('拉弓|推弓|跳弓|顿弓|长弓',name)),
             'needs_content_review':not tags or bool(re.search('击板|敲|拍板|拉弓|推弓|跳弓|顿弓',name)),
             'suggested_repeat_group':code+':'+re.sub(r'\s+',' ',desc_group).strip()}
        rows.append(row)
    rows.sort(key=lambda r:(r['code'],r['filename']))
    (OUT/'manifest.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows),encoding='utf-8')
    (OUT/'SHA256SUMS.txt').write_text(''.join(r['sha256']+'  '+r['relative_path']+'\n' for r in rows),encoding='utf-8')
    db=sqlite3.connect(OUT/'catalog.sqlite3')
    with db:
        db.execute('DROP TABLE IF EXISTS recordings')
        numeric={'duration_s':'REAL','sample_rate_hz':'INTEGER','channels':'INTEGER','bits_per_sample':'INTEGER','frames':'INTEGER','bytes':'INTEGER','has_decay_keyword':'INTEGER','has_bow_keyword':'INTEGER','needs_content_review':'INTEGER'}
        db.execute('CREATE TABLE recordings ('+', '.join('"'+k+'" '+numeric.get(k,'TEXT') for k in rows[0])+')')
        db.executemany('INSERT INTO recordings VALUES ('+','.join('?' for _ in rows[0])+')',[[json.dumps(v,ensure_ascii=False) if isinstance(v,list) else v for v in r.values()] for r in rows])
        db.execute('CREATE INDEX by_subset_code ON recordings(subset,code)')
    assert db.execute('SELECT COUNT(*) FROM recordings').fetchone()[0]==len(rows)
    db.close()
    stats=[]
    for code in selection['download_codes']:
        rr=[r for r in rows if r['code']==code]
        stats.append({'code':code,'cname':labels[code][0],'subset':rr[0]['subset'],'count':len(rr),
                      'duration_s':sum(r['duration_s'] for r in rr),'bytes':sum(r['bytes'] for r in rr),
                      'decay_keyword_count':sum(r['has_decay_keyword'] for r in rr),
                      'sample_rates_hz':sorted(set(r['sample_rate_hz'] for r in rr)),
                      'channels':sorted(set(r['channels'] for r in rr)),
                      'bits_per_sample':sorted(set(r['bits_per_sample'] for r in rr))})
    save('instruments.json',stats)
    hashes=collections.defaultdict(list)
    for r in rows:hashes[r['sha256']].append(r['relative_path'])
    dup=[v for v in hashes.values() if len(v)>1]
    groupstats={g:{'labels':len(set(r['code'] for r in rows if r['subset']==g)),
                   'files':sum(r['subset']==g for r in rows),
                   'hours':sum(r['duration_s'] for r in rows if r['subset']==g)/3600,
                   'bytes':sum(r['bytes'] for r in rows if r['subset']==g)} for g in sorted(set(r['subset'] for r in rows))}
    quality={'expected_files':len(expected),'verified_files':len(rows),'crc32_pass':len(rows),'wav_full_frame_read_pass':len(rows),
             'duplicate_sha256_groups':dup,'sample_rates':dict(collections.Counter(r['sample_rate_hz'] for r in rows)),
             'channels':dict(collections.Counter(r['channels'] for r in rows)),
             'bits_per_sample':dict(collections.Counter(r['bits_per_sample'] for r in rows)),
             'subset_statistics':groupstats,'validation_scope':'CRC32、字节数、SHA256、WAV头和全部帧可读性；未逐条人工听审，未做主观音色标注。'}
    save('validation.json',quality)
    report(rows,stats,quality)
    print(json.dumps(quality,ensure_ascii=True,indent=2))

def report(rows,stats,quality):
    names={'core_plucked':'严格拨弦类','extended_struck':'广义弹拨编制：击弦','reference_bowed':'拉弦参考（排除）','review_friction':'擦弦边界（待复核）'}
    text=['# CCMusic CTIS 弹拨类子集整理说明','',
          '整理日期：2026-11-08。本次整理的是官方 ModelScope 镜像 `data/audio.zip` 中的完整 WAV；不等同于早期 287 件乐器原始档案的全量复制。音频原名、内容均保留，没有重采样、归一化、去静音或裁切。','',
          '## 结果','', '| 范围 | 标签数 | WAV 数 | 总时长（小时） | 大小（GB，十进制） |','| --- | ---: | ---: | ---: | ---: |']
    for g,s in quality['subset_statistics'].items():text.append(f"| {names[g]} | {s['labels']} | {s['files']} | {s['hours']:.3f} | {s['bytes']/1e9:.3f} |")
    text += ['', '## 分类口径与研究范围','',
             '严格子集按乐器通常的弦激励方式筛选；它是本次整理的工作分类，不是上游新提供的层级标签。纳入某种拨弦乐器，并不意味着该乐器每个文件都只有单音拨弦：扫弦、轮指、打板、乐曲、多音与特殊技法仍须按文件内容复核。',
             '', '27 个严格标签包括陶布舒尔、雅托嘎、四股弦、玄琴、伽倻琴及改良型、三弦及变体、八角月琴、双清、月琴、大阮、箜篌、古筝、中阮、柳琴、琵琶、南音琵琶、南音三弦、澜沧小三弦、玎、傈僈族奇奔、独弦琴、弹拨尔、低音热瓦普、民间热瓦普、都它尔。保留上游名称与拼写，不将“傈僈”自行改名。',
             '', '扬琴的 D0015、T0088、T0089、T0267 共四个标签单列为 `extended_struck`。民族乐队的广义弹拨编制通常包含扬琴，但其主要激励为击弦；做拨弦攻击与衰减建模时宜与严格子集分开。D0015 也说明不能仅凭 T 前缀收集广义弹拨编制。',
             '', 'T0087 雅筝作为擦弦边界资料单列 `review_friction`；不直接当作古筝式拨弦样本。L0313 佤族独弦琴、L0314 葫芦琴的上游文件名直接出现“拉弓、推弓、连跳弓、连顿弓”等，故整类标为 `reference_bowed` 并从严格子集排除，其中个别拨弦技法可另行人工筛选。同名葫芦琴可能对应不同民族的不同乐器，不能套用别处同名乐器的分类。',
             '', 'T0078 四股弦采用拨弦类工作分类（与晋剧四股弦相符），不与同名剧种所用的四胡混同；正式建模前建议听审其“长音”等样本。',
             '', '项目 README 中提及的秦琴，在此镜像的 219 项官方标签映射中未检出独立“秦琴”标签；古琴亦未检出。不能把双清、月琴或玄琴改名充作秦琴/古琴。都塔尔对应上游名称“都它尔”T0323，弹拨尔对应 T0318。',
             '', '## 每类统计（实际读取 WAV）','',
             '| 代码 | 上游中文名 | 范围 | 文件数 | 分钟 | MB | 自然衰减关键词文件数 |',
             '| --- | --- | --- | ---: | ---: | ---: | ---: |']
    for s in stats:text.append(f"| {s['code']} | {s['cname']} | {names[s['subset']]} | {s['count']} | {s['duration_s']/60:.2f} | {s['bytes']/1e6:.2f} | {s['decay_keyword_count']} |")
    text += ['', '## 文件与字段','',
             '- `audio/<代码>/<原始文件名>.wav`：音频，34 个代码目录；按 manifest 的 subset 字段筛选严格子集。',
             '- `manifest.jsonl`：每行一个录音，含类别、相对路径、时长、采样率、声道、位深、SHA256、ZIP CRC32、源地址、原压缩包成员名及从文件名提取的描述。',
             '- `instruments.json`：逐类汇总；`catalog.sqlite3`：同一清单的 SQLite 查询版。',
             '- `selection.json`：分类清单；`labels.json`：官方完整代码与中文名/拼音映射；`archive_inventory.json`：全部 4,956 个原包成员的目录索引（不代表全部已下载）。',
             '- `validation.json`、`SHA256SUMS.txt`：校验与去重结果；`sources/`：官方数据卡、标签构建代码及 Hugging Face 仓库元信息快照。',
             '', '`duration_s`、`sample_rate_hz`、`channels`、`bits_per_sample` 来自实际 WAV；不会把数据加载器声明的 44,100 Hz 误写成每个源文件的采样率。`tags` 可以多选，音阶文件也可同时含自然衰减。',
             '', '`description_from_filename`、`repeat_from_filename`、`dynamics_from_filename`、`tempo_from_filename`、`works_from_filename`、`has_decay_keyword` 都是文件名规则提取；缺失值为 null 或空列表。编码式文件名（例如部分南音录音）没有被猜测解码。`needs_content_review` 只是关键词提醒，不是听审结论。`suggested_repeat_group` 仅去掉第几遍供重复录制分组参考，不代表真实演奏员/录制场次。',
             '', '## 完整性与技术检查','',
             f"选中 {quality['expected_files']} 个文件，{quality['verified_files']} 个通过字节数与原 ZIP CRC32 校验、WAV 头解析及全部音频帧读取。逐文件 SHA256 已记录。完全相同字节的重复组数：{len(quality['duplicate_sha256_groups'])}（详见 validation.json）。CRC 校验保证与所取 ZIP 条目一致；未下载整个 6.47 GB 原包，因此不声称验证过原包整体 SHA256。",
             '', f"实际采样率分布（Hz: 文件数）：`{quality['sample_rates']}`；声道分布：`{quality['channels']}`；位深分布：`{quality['bits_per_sample']}`。",
             '', '本次没有逐条人工听审，也没有检测削波、信噪比、音高、单音起止或主观音色。所有“自然衰减”文件仍可能包含多个依次演奏的音，不能直接把整段视作一个衰减事件。',
             '', '## 面向本项目的使用建议','',
             '先用严格子集中的自然衰减、空弦音、力度明确样本建立候选池，再听审、定位每个音的起点与结束，按音高、力度、演奏技法控制比较条件。保留原始 WAV，分析派生文件另存；统一采样率时记录处理参数。明亮度/尖锐感可研究谱质心与高频能量随时间的变化，颗粒感可研究攻击斜率和短时包络，余韵可研究分频带衰减；这些是研究建议，尚未计算，也不代表指标已能替代主观评价。',
             '', '不要把原录音切成多个片段后随机分到训练和测试；应先按原录音、重复演奏组划分，再切片。上游没有在这些文件中提供可核实的演奏员或录音场次字段，无法据此声称完成跨演奏员验证。相同名称的多个上游代码保持独立，避免将器型差异与录音差异混在一起。',
             '', '## 本地查询与复现','',
             '在项目根目录执行（Python 3，仅标准库）：','',
             '```powershell','python scripts/collect_ctis.py prepare','python scripts/collect_ctis.py download','python scripts/index_ctis.py','```','',
             '已有文件在重跑下载时会校验大小与 CRC32，正确文件直接跳过。prepare 保存固定镜像版本的目录和标签；selection.json 为本次人工整理的分类配置。',
             '', 'SQLite 查询严格子集的自然衰减候选：','',
             '```sql',"SELECT code, cname, relative_path, duration_s, dynamics_from_filename",'FROM recordings',"WHERE subset = 'core_plucked' AND has_decay_keyword = 1",'ORDER BY code, filename;','```','',
             '## 来源、版本与使用条件','',
             f'- [官方 ModelScope 仓库](https://modelscope.cn/datasets/ccmusic-database/CTIS)：固定提交 `{REV}`；[音频包]('+URL+')。下载通过 HTTP Range 提取选中 ZIP 成员，解压后与条目 CRC32 对照。',
             '- [官方 Hugging Face 数据卡](https://huggingface.co/datasets/ccmusic-database/CTIS)：声明 CC BY-NC-ND 4.0；镜像标注 CC-BY-NC-ND。请保留来源、作者与原许可；涉及公开分发改编音频或商业用途时应先核实许可及权利人授权。本整理不为上游音频授予额外权利。',
             '- [CTIS 原项目介绍](https://ccmusic-database.github.io/database/ctis.html)：说明早期录音背景；不要把该页的原始采集条件当作每个镜像文件均有独立证据的属性。',
             '- [北京大学扬琴讲座](https://hall.pku.edu.cn/zxdt/jtxw/f32d78a0c03f4fe9b1f284fd1b954714.htm)：支持扬琴击弦工具的区分。',
             '- [上海音乐学院东方乐器博物馆](https://bowuguan.shcmusic.edu.cn/2026/0413/c551a60957/page.htm)：可见“葫芦琴”另有弹拨器型，解释同名异器为何需要回看 CTIS 文件本身。',
             '', '原论文引用：Xiaojing Liang, Zijin Li, Jingyu Liu, Wei Li, Jiaxing Zhu, Baoqiang Han. Constructing a Multimedia Chinese Musical Instrument Database. Proceedings of the 6th Conference on Sound and Music Technology (CSMT), 2019, pp. 53–60. DOI: [10.1007/978-981-13-8707-4_5](https://doi.org/10.1007/978-981-13-8707-4_5)。','']
    (OUT/'README_zh.md').write_text('\n'.join(text),encoding='utf-8')

if __name__=='__main__':main()
