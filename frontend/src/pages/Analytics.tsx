import { useState } from 'react';
import { GenreNetwork, GenreRadar, GenreRing, Heatmap, RankList, Timeline } from '../charts/MusicCharts';
import { Empty, ErrorLine, Header, Loading, Panel } from '../components/ui';
import { useData } from '../hooks/useData';
import { params } from '../services/api';
import { sourceNames, type Analytics, type Source } from '../types/music';

export function AnalyticsPage() {
  const [start, setStart] = useState('');
  const [end, setEnd] = useState('');
  const [source, setSource] = useState('');
  const [window, setWindow] = useState('month');
  const result = useData<Analytics>('/analytics/profile' + params({ start, end, source, granularity: window }));
  return <><Header title="音乐分析" description="按时间及来源探索收藏和播放事件。"/>
    <Panel><div className="filters">
      <label>起始日期<input type="date" value={start} onChange={(e) => setStart(e.target.value)}/></label>
      <label>结束日期<input type="date" value={end} onChange={(e) => setEnd(e.target.value)}/></label>
      <label>数据来源<select value={source} onChange={(e) => setSource(e.target.value)}>
        <option value="">全部可分析来源</option><option value="local">本地文件</option><option value="netease">网易云文件</option>
      </select></label>
      <label>时间粒度<select value={window} onChange={(e) => setWindow(e.target.value)}>
        <option value="day">日</option><option value="week">周</option><option value="month">月</option><option value="year">年</option>
      </select></label>
    </div></Panel>
    <ErrorLine error={result.error}/>{result.isPending && <Loading/>}
    {result.data && <AnalyticsResults value={result.data}/>}</>;
}

function AnalyticsResults({value}: {value: Analytics}) {
  const sources = Object.entries(value.sources).map(([source, count]) => `${sourceNames[source as Source] ?? source} ${count} 首`);
  return <>
    <Panel title="收藏与播放时间线" note={sources.length ? sources.join(' · ') + ' · UTC' : '所选范围内暂无收藏来源 · UTC'}>
      <Timeline values={value.timeline}/>
      <p className="muted">{value.counts.plays === null ? '所选范围内没有经过验证时间格式的播放事件。'
        : `播放事件 ${value.counts.plays} 次，重复播放事件 ${value.counts.repeat_plays} 次。`}</p></Panel>
    <div className="two-grid">
      <Panel title="收藏艺术家"><RankList ranks={value.artists}/></Panel>
      <Panel title="收藏专辑" note="目录总曲目数未提供，完整度暂不可算。"><RankList ranks={value.albums}/></Panel>
      <Panel title="流派分布" note="同一曲目可能带有多个流派标签。"><GenreRing ranks={value.genres}/></Panel>
      <Panel title="主要流派"><GenreRadar ranks={value.genres}/></Panel>
      <Panel title="发行年代"><RankList ranks={value.decades}/></Panel>
      <Panel title="曲目语言"><RankList ranks={value.languages}/></Panel>
    </div>
    <Panel title="播放活动热力图" note="按星期和小时聚合用户提供的播放时间 · UTC"><Heatmap events={value.heatmap}/></Panel>
    <div className="three-grid"><Panel title="播放艺人"><RankList ranks={value.top_played_artists}/></Panel>
      <Panel title="播放曲目"><RankList ranks={value.top_played_tracks}/></Panel><Panel title="播放专辑"><RankList ranks={value.top_played_albums}/></Panel>
    </div>
    <div className="two-grid">
      <Panel title="流派共现网络" note="连线宽度代表两个标签出现在同一收藏曲目的次数，展示前 12 项。">
        <GenreNetwork links={value.genre_links}/>
      </Panel>
      <Panel title="近期发现" note="所选范围内首次出现的收藏艺人">
        {value.latest_discoveries.length ? <ul className="simple-list">{value.latest_discoveries.map((item) =>
          <li key={item.artist}><span>{item.artist}</span><small>{item.first_collection_in_range.slice(0, 10)}</small></li>)}</ul>
          : <Empty title="暂无近期发现"/>}</Panel>
    </div>
  </>;
}
