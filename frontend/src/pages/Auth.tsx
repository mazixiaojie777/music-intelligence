import { useMutation, useQueryClient } from '@tanstack/react-query';
import { LockKeyhole } from 'lucide-react';
import type { FormEvent } from 'react';
import { Link, Navigate, useNavigate } from 'react-router-dom';
import { Button, ErrorLine } from '../components/ui';
import { Brand } from '../layouts/Workspace';
import { api } from '../services/api';
import { useSession } from '../stores/session';
import type { Session } from '../types/music';

export function Auth({ register }: { register: boolean }) {
  const user = useSession((state) => state.user);
  const setSession = useSession((state) => state.setSession);
  const cache = useQueryClient();
  const navigate = useNavigate();
  const mutation = useMutation({
    mutationFn: (body: object) => api<Session>(register ? '/auth/register' : '/auth/login',
      { method: 'POST', body, public: true }),
    onSuccess: (session) => { cache.clear(); setSession(session); navigate('/', { replace: true }); },
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    mutation.mutate(Object.fromEntries(new FormData(event.currentTarget)));
  }
  if (user) return <Navigate to="/" replace />;
  return <main className="auth-screen">
    <div className="auth-art"><Brand/><div className="auth-orbit" aria-hidden="true"><img src="/brand-logo.svg" alt="" width={112} height={112}/></div>
      <div><h1>听见你的音乐品味</h1><p>整理音乐收藏，理解偏好，发现下一首喜欢的歌。</p></div></div>
    <div className="auth-side"><div className="auth-form"><span className="empty-icon"><LockKeyhole size={20}/></span>
      <h2>{register ? '创建账户' : '欢迎回来'}</h2>
      <p>{register ? '创建你的个人音乐工作区。' : '登录你的音乐数据工作区。'}</p>
      <form key={register ? 'register' : 'login'} onSubmit={submit} className="stack">
        {register && <label>显示名称<input name="name" required maxLength={100} autoComplete="nickname"/></label>}
        <label>电子邮件<input type="email" name="email" required maxLength={320} autoComplete="username"/></label>
        <label>密码<input type="password" name="password" required minLength={12} maxLength={128}
          autoComplete={register ? 'new-password' : 'current-password'}/></label>
        {register && <small>至少 12 个字符。</small>}
        <ErrorLine error={mutation.error}/>
        <Button type="submit" tone="primary" disabled={mutation.isPending}>{register ? '注册' : '登录'}</Button>
      </form>
      <p className="auth-alt">{register ? '已有账户？' : '还没有账户？'} <Link className="text-link" to={register ? '/login' : '/register'}>
        {register ? '登录' : '创建账户'}</Link></p>
    </div></div>
  </main>;
}
