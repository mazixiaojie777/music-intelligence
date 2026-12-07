import { Album, AudioLines, ChartNoAxesCombined, ChevronRight, Compass, FolderOpen,
  Layers3, LibraryBig, Music2, Sparkles, Upload, Users } from 'lucide-react';
import { Link } from 'react-router-dom';
import { GenreRing, RankList, Timeline } from '../charts/MusicCharts';
import { GenreLookup, type GenreLookupStatus } from '../components/GenreLookup';
import { Empty, ErrorLine, Header, Loading, Panel } from '../components/ui';
import { useData } from '../hooks/useData';
import { formatDate } from '../services/api';
import { useSession } from '../stores/session';
import type { AiStatus, Analytics, ProviderStatus, RecommendationResult } from '../types/music';

const stats = [
  { key: 'tracks', label: '收藏曲目', icon: Music2, note: '来自已导入资料库' },
  { key: 'artists', label: '收藏艺术家', icon: Users, note: '按艺术家名称统计' },
  { key: 'albums', label: '收藏专辑', icon: Album, note: '基于专辑元数据' },
] as const;

export function Dashboard() {
  const user = useSession((state) => state.user)!;
  const result = useData<Analytics>('/analytics/overview');
  const sources = useData<ProviderStatus>('/providers/status');
  const ideas = useData<RecommendationResult>('/recommendations?limit=3');
  const ai = useData<AiStatus>('/ai/status');
  const genreLookup = useData<GenreLookupStatus>('/analytics/genres/lookup');
  return <>
    <Header title="音乐总览" description="查看你的收藏和歌单动态。" actions={
      <Link className="button secondary" to="/analytics"><ChartNoAxesCombined size={16}/> 打开分析</Link>}/>
    <section className="hero"><div className="hero-copy">
      <p className="hero-kicker"><AudioLines size={17}/> 个人音乐档案</p>
      <h2>{user.name}，欢迎回来</h2>
      <p>从你的歌单与收藏出发，探索自己的音乐品味。</p>
      <div className="actions"><Link className="button primary" to="/netease"><Upload size={16}/> 导入音乐</Link></div>
    </div><div className="hero-record" aria-hidden="true"><div className="record-orbit"/><div className="record-disc">
      <span><AudioLines size={42} strokeWidth={1.6}/></span></div></div></section>
    <ErrorLine error={result.error || sources.error || ideas.error || ai.error}/>
    {result.isPending && <Loading/>}
    <div className="stat-grid">{stats.map(({key, icon: Icon, label, note}, index) => <article className="stat-card" key={key}>
      <span className={`stat-icon stat-${index}`}><Icon size={18}/></span><p>{label}</p>
      <strong>{result.data?.counts[key]?.toLocaleString('zh-CN') ?? '—'}</strong><small>{note}</small>
    </article>)}</div>
    <div className="dashboard-grid">
      <Panel title="收藏活动" note="按月汇总收藏曲目" action={<Link className="icon-link" to="/analytics" aria-label="查看收藏活动详情"><ChevronRight size={19}/></Link>}>
        <Timeline values={result.data?.timeline ?? []}/>
      </Panel>
      <Panel title="收藏流派" note="按已保存的曲目流派统计">
        <GenreRing ranks={result.data?.genres ?? []}/>
        <ErrorLine error={genreLookup.error}/>
        {genreLookup.data && <GenreLookup key={user.id} status={genreLookup.data}/>}
      </Panel>
    </div>
    <div className="dashboard-grid">
      <Panel title="最常收藏的艺术家" note="按收藏曲目数量排序">
        <RankList ranks={result.data?.artists.slice(0, 5) ?? []} empty="导入后查看艺术家排名"/>
      </Panel>
      <Panel title="数据来源" note="查看各来源的导入数量">
        <div className="source-list">
          <Link to="/netease"><span className="source-icon netease-icon"><AudioLines size={18}/></span>
            <div><strong>网易云音乐</strong><small>{sources.isPending ? '读取状态中' : `已导入 ${sources.data?.netease.tracks ?? '—'} 首`}</small></div>
            <ChevronRight size={17}/></Link>
          <Link to="/import"><span className="source-icon local-icon"><LibraryBig size={18}/></span>
            <div><strong>本地音乐文件</strong><small>{sources.isPending ? '读取状态中' : `已导入 ${sources.data?.local.tracks ?? '—'} 首`}</small></div>
            <ChevronRight size={17}/></Link>
        </div>
      </Panel>
    </div>
    <div className="three-grid">
      <Panel title="歌单动态" action={<FolderOpen size={18}/>}>{result.data?.recent_changes.length
        ? <ul className="simple-list">{result.data.recent_changes.map((change) => <li key={change.id}>
          <Link to={`/playlists/${change.playlist_id}`}>{change.playlist}</Link><small>{formatDate(change.created_at)}</small></li>)}</ul>
        : <Empty title="暂无歌单变化" to="/playlists" label="查看歌单"/>}</Panel>
      <Panel title="音乐发现" action={<Compass size={18}/>}>{ideas.data?.items.length
        ? <ul className="simple-list">{ideas.data.items.map(({track}) => <li key={track.id}><Link to="/discovery">{track.title}</Link>
          <small>{track.artist}</small></li>)}</ul>
        : <Empty title="暂无推荐" detail="使用收藏与授权候选库生成相似作品。" to="/discovery" label="打开音乐发现"/>}</Panel>
      <Panel title="AI 音乐洞察" action={<Sparkles size={18}/>}><Empty title={ai.isPending ? '读取模型状态中'
        : !ai.data?.configured ? '模型尚未配置' : !ai.data.consent ? '需要数据授权' : '可以开始分析'}
        to="/analyst" label="打开分析师"/></Panel>
    </div>
    {result.data && result.data.counts.tracks > 0 && <Panel title="收藏画像" action={<Layers3 size={18}/>}>
      <p className="muted">收藏最多的艺人 {result.data.artists[0]?.name || '暂无'} · 最常出现的流派 {result.data.genres[0]?.name || '暂无'}</p>
    </Panel>}
  </>;
}
