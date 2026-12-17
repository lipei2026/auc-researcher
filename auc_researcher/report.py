"""Standalone Chinese report. All numerical text comes from a completed run."""
from fractions import Fraction
from html import escape


def pretty(x):
    return f'{x} ≈ {float(Fraction(x)):.4f}'


def table(headers, rows):
    def row(cells, tag):
        return '<tr>' + ''.join(f'<{tag}>{escape(str(c))}</{tag}>' for c in cells) + '</tr>'
    return ('<div class="scroll"><table><thead>' + row(headers, 'th') + '</thead><tbody>'
            + ''.join(row(cells, 'td') for cells in rows) + '</tbody></table></div>')


def render(data):
    cfg, summary = data['config'], data['summary']
    modes = {'equal': '两组阳性率相同', 'free': '各组均有两类，阳性率不限', 'band':
             f"阳性率在 [{cfg['band']}, {1-Fraction(cfg['band'])}]"}
    names = {'local': '本地策略', 'bridge': '外部逐轮输入', 'chat': '模型接口'}
    labels = {'expand': '扩大范围', 'bisect': '二分搜索', 'stop': '停止搜索'}
    experiments, scans, probes, audit = [], [], [], []
    for e in data['events']:
        cmd, r = e['action'], e['result']
        t, a = cmd['tool'], cmd['args']
        if t == 'scan':
            best = r['best']
            finding = modes[r['mode']] + '，最大值 ' + best['global']
            scans.append([modes[r['mode']], r['splits'], best['a'], best['b'],
                          pretty(best['global']), best['order']])
        elif t == 'challenge':
            w = r['witness']
            finding = (f"{modes[a['mode']]}，猜想上界 {a['upper']}。"
                       + (f"反例 n={w['n']}，阳性数 ({w['a']}, {w['b']})，AUC={w['global']}"
                          if r['verdict'] == 'refuted' else
                          f"在 n=2 至 {r['through_n']} 的可行组合中未被推翻。"))
        elif t == 'locate':
            finding = f"尝试 {len(r['trace'])} 次，首次满足阈值的最小 m 为 {r['minimum_m']}。"
            for idx, p in enumerate(r['trace'], 1):
                probes.append([idx, p['m'], pretty(p['global_auc']), p['within_auc'],
                               p['low'], p['high'] or '未知', labels[p['next_action']]])
        elif t == 'audit':
            finding = '动态规划复核通过。每组超过 10 个样本时跳过穷举。'
            for m, v in r.items():
                enum = v['enumeration'] or {}
                audit.append([m, pretty(v['dp']), enum.get('rankings', '超出预算'),
                              enum.get('maximum', '未穷举')])
        else:
            finding = '完成证据核对。'
        experiments.append([e['step'], t, cmd['purpose'], finding])
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AUC-Researcher 实验记录</title><style>
body{{font:17px/1.6 system-ui,sans-serif;margin:4vw auto;padding:0 4%;max-width:1100px;color:#18364b}}
h1,h2{{line-height:1.25}}h2{{margin:2em 0 .6em}}h1,b,a{{color:#006f64}}
.scroll{{overflow:auto}}table{{border-collapse:collapse;width:100%;font-size:.95em}}
td,th{{padding:.55em .75em;text-align:left;border-bottom:1px solid #adc9c8}}
th{{background:#18364b;color:white;white-space:nowrap}}tr:nth-child(even){{background:#e9f5f2}}
summary{{cursor:pointer;color:#006f64;font-size:1.1em;font-weight:600}}
details{{margin:1.6em 0}}@media print{{body{{font-size:11pt}}tr,h2{{break-inside:avoid}}h2{{break-after:avoid}}}}
</style><main><b>AUC-Researcher　/　{names[data['planner']]}</b>
<h1>两组内部全排错时，总体 AUC 可以有多高？</h1>
<p>模拟数据，每组 {cfg['n']} 个样本，两组均有正负样本，得分无并列。
固定组内 AUC 为 0。放开阳性率后，最大总体 AUC 为 <b>{pretty(summary['maxima_at_n']['free'])}</b>。</p>
<h2>三种约束下的最优排列</h2>
<p>按得分从高到低读。A、B 为两组阳性，a、b 为两组阴性。并列最优时只列一种。</p>
{table(['限制','阳性数方案','A 阳性数','B 阳性数','总体 AUC','最优排列'],scans)}
<h2>外层研究决策</h2>{table(['步','工具','实验目的','可复算的结果'],experiments)}
<h2>内层参数搜索</h2><p>两组各有 m+1 个样本，阳性数为 m 和 1。A 组在前，每组阴性先出现。
目标为总体 AUC ≥ {cfg['target']}，最小 m = {summary['minimum_m']}。</p>
{table(['轮次','m','总体 AUC','组内 AUC','下界','上界','下一步'],probes)}
<h2>临界点复核</h2>{table(['m','动态规划最大值','穷举排列数','穷举最大值'],audit)}
<p>穷举只核对指定阳性数的两组交错排列。有限搜索不能代替一般证明。
<a href="trace.json">查看完整 JSON 记录</a></p></main></html>"""
