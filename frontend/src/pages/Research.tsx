import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Download, FlaskConical } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { Button, Empty, ErrorLine, Header, Loading, Pager, Panel } from '../components/ui';
import { useData } from '../hooks/useData';
import { api, download, formatDate, params } from '../services/api';
import type { Page, Playlist } from '../types/music';

type Run = { id: string; result: {metrics: Record<string, unknown>; comparison: Record<string, unknown> | null;
  sources: Record<string, number>; playlists: unknown[];
  entities?: {name: string; dimension: string; metrics: Record<string, unknown>}[]}; created_at?: string };
const metrics = { counts:'收藏与播放计数', artists:'艺术家', albums:'专辑', genres:'流派', languages:'语言',
  decades:'发行年代', timeline:'时间序列', sources:'来源分布' };

export function Research() {
  const [offset, setOffset] = useState(0);
  const [active, setActive] = useState<Run | null>(null);
  const [dimension, setDimension] = useState('');
  const cache = useQueryClient();
  const history = useData<Page<Run>>('/research/history' + params({ limit: 10, offset }));
  const playlists = useData<Page<Playlist>>('/playlists?limit=100');
  const run = useMutation({
    mutationFn: (body: object) => api<Run>('/research/query', {method:'POST', body}),
    onSuccess: (entry) => {
      setActive(entry); return cache.invalidateQueries({predicate: (query) => String(query.queryKey[1]).startsWith('/research/history')});
    },
  });
  const save = useMutation({mutationFn: (run_id: string) => download('/research/export', 'music-research.csv',
    {method: 'POST', body: {run_id}})});
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body = Object.fromEntries([...form.entries()].filter(([key, value]) => !['metrics','playlists'].includes(key) && value));
    run.mutate({...body, metrics: form.getAll('metrics'), playlists: form.getAll('playlists').filter(Boolean)});
  }
  const sourceOptions = <><option value="">所有可分析来源</option><option value="local">本地数据</option><option value="netease">网易云文件</option></>;
  return <><Header title="研究实验室" description="组合收藏指标，比较时间范围、来源或歌单。"/>
    <div className="dashboard-grid">
      <Panel title="配置分析"><form className="stack" onSubmit={submit}>
        <div className="two-grid"><label>开始日期<input name="start" type="date"/></label>
          <label>结束日期<input name="end" type="date"/></label>
          <label>对照开始日期<input name="baseline_start" type="date"/></label>
          <label>对照结束日期<input name="baseline_end" type="date"/></label>
          <label>数据来源<select name="source">{sourceOptions}</select></label>
          <label>对照来源<select name="compare_source"><option value="">跟随主来源</option>
            <option value="local">本地数据</option><option value="netease">网易云文件</option></select></label>
          <label>时间粒度<select name="granularity" defaultValue="month"><option value="day">按日</option><option value="week">按周</option>
            <option value="month">按月</option><option value="year">按年</option></select></label></div>
        <fieldset><legend>指标</legend><div className="filters">{Object.entries(metrics).map(([key, label]) =>
          <label key={key} className="check"><input type="checkbox" name="metrics" value={key} defaultChecked={['artists','genres','timeline'].includes(key)}/>{label}</label>)}</div></fieldset>
        <div className="two-grid">{[1,2].map((index) => <label key={index}>对比歌单 {index}<select name="playlists">
          <option value="">不选择</option>{playlists.data?.items.filter((item) => item.source !== 'spotify_snapshot').map((item) =>
            <option value={item.id} key={item.id}>{item.name}</option>)}</select></label>)}</div>
        <label>实体对比<select name="entity_dimension" value={dimension} onChange={(event) => setDimension(event.target.value)}>
          <option value="">不比较</option><option value="artist">艺术家</option><option value="album">专辑</option>
          <option value="genre">流派</option></select></label>
        {dimension && <div className="two-grid">
          <label>对比名称一<input name="entity_left" required maxLength={250}/></label>
          <label>对比名称二<input name="entity_right" required maxLength={250}/></label>
        </div>}
        <ErrorLine error={run.error || playlists.error}/>
        <Button tone="primary" type="submit" disabled={run.isPending}><FlaskConical size={17}/> {run.isPending ? '计算中' : '运行并保存'}</Button>
      </form></Panel>
      <Panel title="已保存的分析方案"><ErrorLine error={history.error}/>{history.isPending && <Loading/>}
        {history.data?.items.length ? <ul className="simple-list">{history.data.items.map((item) => <li key={item.id}>
          <Button tone={active?.id === item.id ? 'primary' : 'quiet'} onClick={() => setActive(item)}>
            {item.created_at ? formatDate(item.created_at) : '查看分析'}</Button></li>)}</ul> : history.data && <Empty title="暂无已保存方案"/>}
        {history.data && <Pager offset={offset} limit={10} total={history.data.total} move={(direction) => setOffset(offset + direction)}/>}
      </Panel>
    </div>
    {active && <Panel title="分析结果" note="收藏与播放使用各自的数据来源，日期以 UTC 计算。"
      action={<Button onClick={() => save.mutate(active.id)} disabled={save.isPending}><Download size={16}/> 下载 CSV</Button>}>
      <ErrorLine error={save.error}/>
      <div className="two-grid">{Object.entries(active.result.metrics).map(([name, payload]) => <div key={name} className="version">
        <h3>{metrics[name as keyof typeof metrics] ?? name}</h3>
        <pre>{JSON.stringify(payload, null, 2)}</pre>
        {active.result.comparison && <details className="details"><summary>对照结果</summary>
          <pre>{JSON.stringify(active.result.comparison[name], null, 2)}</pre></details>}
      </div>)}</div>
      {active.result.playlists.length > 0 && <details className="details"><summary>歌单对照</summary>
        <pre>{JSON.stringify(active.result.playlists, null, 2)}</pre></details>}
      {Boolean(active.result.entities?.length) && <div className="two-grid">{active.result.entities?.map((item, index) =>
        <div className="version" key={index}><h3>{item.name}</h3><pre>{JSON.stringify(item.metrics, null, 2)}</pre></div>)}</div>}
    </Panel>}
  </>;
}
