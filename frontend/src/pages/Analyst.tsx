import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Download, Send, Sparkles } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { Button, Empty, ErrorLine, Header, Loading, Pager, Panel } from '../components/ui';
import { useData } from '../hooks/useData';
import { api, download, formatDate, params } from '../services/api';
import type { AiStatus, Page, Playlist } from '../types/music';

type Item = { id: string; title: string; created_at: string };
type Message = { id: string; role: 'user' | 'assistant'; content: string; usage: number | null;
  evidence: {tool: string; sources: string[]; data: unknown}[] };
type NewReport = { id: string; title: string; markdown: string };

export function Analyst() {
  const [conversation, setConversation] = useState('');
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState(0);
  const [reportsOffset, setReportsOffset] = useState(0);
  const [question, setQuestion] = useState('');
  const [playlistIds, setPlaylistIds] = useState(['', '']);
  const [kind, setKind] = useState('profile');
  const cache = useQueryClient();
  const state = useData<AiStatus>('/ai/status');
  const list = useData<Page<Item>>('/ai/conversations' + params({limit: 10, offset}));
  const reports = useData<Page<Item>>('/ai/reports' + params({limit: 10, offset: reportsOffset}));
  const messages = useData<Page<Message>>(`/ai/conversations/${conversation}` + params({offset: page}), Boolean(conversation));
  const playlists = useData<Page<Playlist>>('/playlists?limit=100');
  const chat = useMutation({
    mutationFn: (localProfile: boolean) => api<Message & {conversation_id: string}>('/ai/chat', {method:'POST', body: {
      question: localProfile ? '看看我的音乐画像' : question,
      local_profile: localProfile, conversation_id: conversation || null,
      playlist_ids: localProfile ? [] : [...new Set(playlistIds.filter(Boolean))],
    }}),
    onSuccess: (response, localProfile) => {
      setConversation(response.conversation_id);
      if (!localProfile) setQuestion('');
      if (messages.data) setPage(Math.floor(messages.data.total / 50) * 50);
      return cache.invalidateQueries({predicate: (query) => String(query.queryKey[1]).startsWith('/ai/conversations')});
    },
  });
  const report = useMutation({
    mutationFn: (form: FormData) => api<NewReport>('/ai/reports' + params({ start: String(form.get('start') ?? ''),
      end: String(form.get('end') ?? '') }), {method:'POST', body: { title: form.get('title'), kind,
      ai: form.has('ai'), playlist_id: form.get('playlist') || null }}),
    onSuccess: () => cache.invalidateQueries({predicate: (query) => String(query.queryKey[1]).startsWith('/ai/reports')}),
  });
  const save = useMutation({mutationFn: (id: string) => download(`/ai/reports/${id}/download`, 'music-report.md')});
  const ready = state.data?.configured && state.data.consent;
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); chat.mutate(false);
  }
  function submitReport(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); report.mutate(new FormData(event.currentTarget));
  }
  return <><Header title="AI 音乐分析师" description="从授权业务工具获取数据依据，生成音乐问答和报告。"/>
    <div className="dashboard-grid">
      <Panel title="音乐问答" action={<Sparkles size={19}/>}>
        <ErrorLine error={state.error || messages.error || playlists.error}/>
        {state.isPending && <Loading/>}
        {state.data && !state.data.configured && <p className="muted">管理员尚未配置模型。统计报告仍可生成。</p>}
        {state.data && !state.data.consent && <p className="muted">模型处理有权提供的本地文件和另行授权的推荐候选。
          <Link className="text-link" to="/settings"> 前往设置授权</Link></p>}
        {messages.data?.items.length ? <div className="messages">{messages.data.items.map((message) =>
          <article className={`message ${message.role}`} key={message.id}>
            <strong>{message.role === 'user' ? '你'
              : message.evidence.some((item) => item.tool === '站内收藏统计') ? '站内统计' : '分析师'}</strong><p>{message.content}</p>
            {message.evidence.length > 0 && <details className="details"><summary>工具与数据依据{message.usage !== null
              && ` · ${message.usage} tokens`}</summary>{message.evidence.map((item, index) => <div key={index}>
                <code>{item.tool} · {item.sources.join(', ')}</code><pre>{JSON.stringify(item.data, null, 2)}</pre>
              </div>)}</details>}
          </article>)}
          <Pager offset={page} limit={50} total={messages.data.total} move={(direction) => setPage(page + direction)}/>
        </div> : ready && <Empty title="从一个问题开始" detail="例如：我的收藏主要有哪些流派？"/>}
        <form className="stack" onSubmit={submit}>
          <label>你的问题<textarea required value={question} maxLength={2000} rows={3}
            onChange={(event) => setQuestion(event.target.value)} placeholder="我的音乐品味有什么特点？"/></label>
          {ready && <div className="two-grid">{playlistIds.map((id, index) =>
            <label key={index}>歌单 {index + 1}（可选）<select value={id}
              onChange={(event) => setPlaylistIds(playlistIds.map((value, cursor) => cursor === index ? event.target.value : value))}>
              <option value="">请选择</option>{playlists.data?.items.filter((item) => item.source === 'local').map((item) =>
                <option value={item.id} key={item.id}>{item.name}</option>)}</select></label>)}</div>}
          <ErrorLine error={chat.error}/>
          <div className="actions">
            <Button type="submit" tone="primary" disabled={!ready || !question.trim() || chat.isPending}>
              <Send size={15}/> {chat.isPending && !chat.variables ? '分析中' : '发送'}</Button>
            <Button onClick={() => chat.mutate(true)} disabled={chat.isPending}>
              {chat.isPending && chat.variables ? '读取收藏中' : '查看本地音乐画像'}</Button>
          </div>
        </form>
      </Panel>
      <Panel title="历史对话" action={<Button onClick={() => {setConversation(''); setQuestion(''); setPage(0); chat.reset();}}>新对话</Button>}>
        <ErrorLine error={list.error}/>
        {list.data?.items.length ? <ul className="simple-list">{list.data.items.map((item) => <li key={item.id}>
          <Button tone={item.id === conversation ? 'primary' : 'quiet'} onClick={() => {setConversation(item.id); setPage(0);}}>
            {item.title}</Button></li>)}</ul> : list.data && <Empty title="暂无历史对话"/>}
        {list.data && <Pager offset={offset} limit={10} total={list.data.total} move={(direction) => setOffset(offset + direction)}/>}
      </Panel>
    </div>
    <div className="two-grid"><Panel title="生成音乐报告" note="报告分列实际数据、统计结果与模型推断。">
      <form className="stack" onSubmit={submitReport}>
        <label>报告标题<input name="title" defaultValue="我的音乐报告" required maxLength={160}/></label>
        <label>类型<select value={kind} onChange={(event) => setKind(event.target.value)}>
          {Object.entries({profile:'音乐画像', monthly:'月度报告', annual:'年度报告', playlist:'歌单分析', artist:'艺术家分析',
            genre:'流派分析', discovery:'音乐发现'}).map(([key, label]) => <option value={key} key={key}>{label}</option>)}</select></label>
        {kind === 'playlist' && <label>选择歌单<select name="playlist" required defaultValue="">
          <option value="">请选择</option>{playlists.data?.items.filter((item) => item.source !== 'spotify_snapshot').map((item) =>
            <option value={item.id} key={item.id}>{item.name}</option>)}</select></label>}
        <div className="two-grid"><label>开始日期<input type="date" name="start"/></label><label>结束日期<input type="date" name="end"/></label></div>
        {ready && <label className="check"><input type="checkbox" name="ai"/>附加模型推断（授权本地文件）</label>}
        <ErrorLine error={report.error}/>
        <Button type="submit" tone="primary" disabled={report.isPending}>{report.isPending ? '生成中' : '生成报告'}</Button>
      </form>
    </Panel><Panel title="已保存报告">
      <ErrorLine error={reports.error || save.error}/>
      {reports.data?.items.length ? <ul className="simple-list">{reports.data.items.map((item) => <li key={item.id}>
        <div><strong>{item.title}</strong><small>{formatDate(item.created_at)}</small></div>
        <Button onClick={() => save.mutate(item.id)} disabled={save.isPending}><Download size={15}/> Markdown</Button></li>)}</ul>
        : reports.data && <Empty title="暂无已保存的报告"/>}
      {reports.data && <Pager offset={reportsOffset} limit={10} total={reports.data.total} move={(direction) => setReportsOffset(reportsOffset + direction)}/>}
    </Panel></div>
    {report.data && <Panel title={report.data.title} action={<Button onClick={() => save.mutate(report.data.id)}><Download size={16}/> 导出</Button>}>
      <pre>{report.data.markdown}</pre></Panel>}
  </>;
}
