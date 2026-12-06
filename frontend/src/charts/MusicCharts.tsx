import { Area, AreaChart, CartesianGrid, Cell, Pie, PieChart, PolarAngleAxis, PolarGrid,
  Radar, RadarChart, ResponsiveContainer, Sankey, Tooltip, XAxis, YAxis } from 'recharts';
import { Empty } from '../components/ui';
import type { Analytics, Rank } from '../types/music';

const palette = ['#b4a1fe', '#8d72ff', '#6389fd', '#55b6c8', '#de8bbd', '#8f9cb9'];

export function Timeline({ values }: { values: Analytics['timeline'] }) {
  if (!values.length) return <div className="chart-empty"><Empty title="还没有活动数据" detail="导入音乐后，这里会显示收藏与播放事件。" /></div>;
  return <div className="chart-area" role="img" aria-label="收藏与实际播放时间序列">
    <ResponsiveContainer width="100%" height="100%" minWidth={0}>
      <AreaChart data={values} margin={{ top: 16, right: 12, left: -28, bottom: 0 }}>
        <defs><linearGradient id="collection-fill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#ac92ff" stopOpacity={0.32}/><stop offset="100%" stopColor="#ac92ff" stopOpacity={0.02}/>
        </linearGradient></defs>
        <CartesianGrid stroke="var(--line)" vertical={false} strokeDasharray="4 4"/>
        <XAxis dataKey="date" tick={{ fill: 'var(--muted)', fontSize: 11 }} tickLine={false} axisLine={false} />
        <YAxis allowDecimals={false} tick={{ fill: 'var(--muted)', fontSize: 11 }} tickLine={false} axisLine={false}/>
        <Tooltip contentStyle={{background: 'var(--panel)', borderColor: 'var(--line)', borderRadius: '10px'}}/>
        <Area name="收藏曲目" type="monotone" dataKey="collections" stroke="#b4a1fe" strokeWidth={2}
          fill="url(#collection-fill)" dot={values.length <= 2} isAnimationActive={false}/>
        {values.some((entry) => entry.plays !== null) && <Area name="播放事件" type="monotone" dataKey="plays"
          stroke="#55b6c8" strokeWidth={2} fill="transparent" dot={values.length <= 2} isAnimationActive={false}/>}
      </AreaChart>
    </ResponsiveContainer>
  </div>;
}

export function GenreRing({ ranks }: { ranks: Rank[] }) {
  if (!ranks.length) return <div className="ring-empty"><span aria-hidden="true"/><p>暂无流派数据</p></div>;
  const groups = ranks.slice(0, 5);
  const rest = ranks.slice(5).reduce((sum, item) => sum + item.count, 0);
  if (rest) groups.push({ name: '其他已列出流派', count: rest, share: 0 });
  return <div className="ring-chart">
    <div className="ring-plot" role="img" aria-label="收藏流派分布图">
      <ResponsiveContainer width="100%" height="100%" minWidth={0}>
        <PieChart><Pie data={groups} dataKey="count" nameKey="name" innerRadius="64%" outerRadius="92%"
          stroke="var(--panel)" strokeWidth={3} isAnimationActive={false}>
          {groups.map((value, index) => <Cell key={value.name} fill={palette[index % palette.length]}/>)}
        </Pie><Tooltip contentStyle={{background: 'var(--panel)', color: 'var(--text)', borderColor: 'var(--line)'}}/></PieChart>
      </ResponsiveContainer>
    </div>
    <ul>{groups.map((item, index) => <li key={item.name}><i style={{ background: palette[index % palette.length] }}/>
      <span>{item.name}</span><strong>{item.count}</strong></li>)}</ul>
  </div>;
}

export function RankList({ ranks, empty = '暂无统计' }: { ranks: Rank[]; empty?: string }) {
  if (!ranks.length) return <Empty title={empty}/>;
  return <ol className="rank-list">{ranks.map((entry, index) => <li key={entry.name}>
    <span className="rank-index">{String(index + 1).padStart(2, '0')}</span><span className="rank-label">{entry.name}
      <span className="meter"><i style={{width: `${entry.count / ranks[0].count * 100}%`}}/></span></span>
    <strong>{entry.count}</strong></li>)}</ol>;
}

export function GenreRadar({ ranks }: { ranks: Rank[] }) {
  if (ranks.length < 3) return <Empty title="至少需要 3 个流派"/>
  return <div className="chart-area" role="img" aria-label="主要流派雷达图"><ResponsiveContainer width="100%" height="100%" minWidth={0}>
    <RadarChart data={ranks.slice(0, 6)}><PolarGrid stroke="var(--line)"/>
      <PolarAngleAxis dataKey="name" tick={{ fill: 'var(--muted)' }}/><Tooltip/>
      <Radar name="标签出现次数" dataKey="count" stroke="#a98cff" fill="#a98cff" fillOpacity={0.3} isAnimationActive={false}/>
    </RadarChart>
  </ResponsiveContainer></div>;
}

export function Heatmap({ events }: { events: Analytics['heatmap'] }) {
  if (!events.length) return <Empty title="暂无可用于热力图的播放事件" detail="导入带明确时区的 played_at 字段后可查看。"/>;
  const counts = new Map(events.map((event) => [event.day * 24 + event.hour, event.count]));
  const max = Math.max(...counts.values());
  return <div className="heat-scroll"><div className="heatmap">
    <span></span>{Array.from({length: 24}, (_, hour) => <small key={hour}>{hour % 3 === 0 ? hour : ''}</small>)}
    {['一', '二', '三', '四', '五', '六', '日'].map((day, index) =>
      <div className="heat-row" key={day}><span>周{day}</span>
      {Array.from({length: 24}, (_, hour) => {
        const value = counts.get(index * 24 + hour) ?? 0;
        return <span key={hour} title={`周${day} ${hour}:00 UTC · ${value} 次`}
          className="heat-cell" style={{opacity: 0.12 + 0.88 * value / max}}/>;
      })}</div>)}
  </div></div>;
}

export function GenreNetwork({ links }: { links: Analytics['genre_links'] }) {
  if (!links.length) return <Empty title="暂无流派共现"/>;
  const selected = links.slice(0, 12);
  const names = [...new Set(selected.flatMap(({from, to}) => [from, to]))];
  const data = { nodes: names.map((name) => ({ name })),
    links: selected.map(({from, to, count}) => ({source: names.indexOf(from), target: names.indexOf(to), value: count})) };
  return <div className="chart-area network" role="img" aria-label="收藏流派的共现关系">
    <ResponsiveContainer width="100%" height="100%" minWidth={0}>
      <Sankey data={data} nodeWidth={10} nodePadding={12} iterations={16}
        margin={{left: 8, top: 6, right: 100, bottom: 6}} link={{stroke: '#a98cff', strokeOpacity: 0.32}}>
        <Tooltip contentStyle={{background: 'var(--panel)', color: 'var(--text)', borderColor: 'var(--line)'}}/>
      </Sankey>
    </ResponsiveContainer>
  </div>;
}
