"""Publish measured trial results and all actual/refusal video links, 2026-10-13.

Local lab analysis page only. Does not infer success or suppress failed trials.
"""
import argparse,html,json,sys,time
from pathlib import Path


def urls(value):
    if isinstance(value,dict):
        for key,item in value.items():
            if key in ('animation_url','video_url') and isinstance(item,str):yield item
            else:yield from urls(item)
    elif isinstance(value,list):
        for item in value:yield from urls(item)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--metrics',type=Path,required=True);p.add_argument('--runs',type=Path,nargs='+',required=True)
    a=p.parse_args();sys.path.insert(0,str(a.hub_root));from hub import registry,identity
    metrics=json.loads(a.metrics.read_text());actual=[];predicted={}
    for run in a.runs:
        for path in run.rglob('report.json'):
            try:r=json.loads(path.read_text())
            except (ValueError,OSError):continue
            label=str(path.parent.relative_to(run.parent))
            if r.get('kind')=='actual_camera_primitive_recording':
                actual.append((r['started_unix_s'],label,r))
            for url in urls(r):predicted.setdefault(url,label)
    esc=html.escape
    body=['<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
      '<title>フラスコ移動・再把持の試験記録</title><style>body{font:17px system-ui;max-width:960px;margin:24px auto;padding:0 16px;background:#f6f7f9;color:#18212b}a{color:#0752a0}li{margin:12px 0}pre{white-space:pre-wrap;background:white;padding:16px;border-radius:12px}table{border-collapse:collapse}td,th{border-bottom:1px solid #ccc;padding:10px;text-align:left}</style>',
      '<h1>フラスコ移動・再把持</h1>',
      f'<p>目視確認した完了サイクル: {metrics["verified_complete_cycles"]} / {metrics["attempts"]}。把持試行の持ち上げ確認: {metrics["visually_successful_grasps"]} / {metrics["grasp_attempts"]}。</p>',
      '<p>同じ机での監督付き試験です。途中の修正を含み、他施設での成功率やゼロ姿勢からの再現性は未検証です。</p>',
      '<table><tr><th>試行</th><th>結果</th><th>フラスコ位置の水平変化</th></tr>']
    for trial in metrics['trials']:
        distance=trial.get('object_reference_displacement',{}).get('horizontal_m')
        body.append(f'<tr><td>{esc(trial["id"])}</td><td>{esc(trial["status"])}</td><td>{"未測定" if distance is None else f"{distance*1000:.1f} mm"}</td></tr>')
    body+=['</table><h2>実写動画（成功・失敗を含む）</h2><ol>']
    for _,label,r in sorted(actual):
        body.append(f'<li><a href="{esc(r["url"],quote=True)}">{esc(label)}</a> — 処理 {r["elapsed_s"]:.1f} 秒 / 終了コード {r["exit_code"]}</li>')
    body+=['</ol><p>処理時間は計画・監視・終了処理を含み、試行間の開発・目視確認時間を含みません。復路の空手退避録画1件は書き出し中断で欠測です。</p><h2>拒否された予測経路（実写ではありません）</h2><ul>']
    for url,label in sorted(predicted.items()):body.append(f'<li><a href="{esc(url,quote=True)}">{esc(label)} · {esc(url.rsplit(".",1)[-1])}</a></li>')
    body+=['</ul><h2>介入と測定記録</h2><pre>'+esc(json.dumps(metrics,ensure_ascii=False,indent=2))+'</pre>']
    name='flask-cycles-20261013.html';target=registry.ROOT/'state/analysis'/identity.current_member()/name
    target.write_text('\n'.join(body));print(json.dumps({'url':f'{registry.MONITOR_URL}/analysis/{identity.current_member()}/{name}','actual_videos':len(actual),'predicted_links':len(predicted)}))


if __name__=='__main__':main()
