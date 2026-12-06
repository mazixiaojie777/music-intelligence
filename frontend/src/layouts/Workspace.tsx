import { useQueryClient } from '@tanstack/react-query';
import { Album, AudioLines, Bell, ChartNoAxesCombined, ChevronDown, Compass, FlaskConical, FolderOpen,
  Grid2X2, LibraryBig, LogOut, Menu, Moon, Settings, Sparkles, Sun, Users, X } from 'lucide-react';
import { useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { Button, ErrorLine } from '../components/ui';
import { api } from '../services/api';
import { useSession } from '../stores/session';
import type { User } from '../types/music';

const navigation = [
  { name: '工作区', items: [
    { path: '/', label: '总览', icon: Grid2X2 }, { path: '/music', label: '音乐资料库', icon: LibraryBig },
    { path: '/playlists', label: '歌单', icon: FolderOpen }, { path: '/discovery', label: '音乐发现', icon: Compass },
  ] },
  { name: '分析', items: [
    { path: '/analytics', label: '音乐分析', icon: ChartNoAxesCombined }, { path: '/artists', label: '艺术家', icon: Users },
    { path: '/albums', label: '专辑', icon: Album },
    { path: '/analyst', label: 'AI 音乐分析师', icon: Sparkles }, { path: '/research', label: '研究实验室', icon: FlaskConical },
  ] },
  { name: '数据来源', items: [
    { path: '/netease', label: '网易云音乐', icon: AudioLines },
  ] },
];
const extra = [
  { path: '/notifications', label: '通知', icon: Bell }, { path: '/settings', label: '设置', icon: Settings },
];

export function Brand() {
  return <span className="brand"><img className="brand-icon" src="/brand-logo.svg" alt="" width={33} height={33}/>
    <span>MUSIC<strong> INTELLIGENCE</strong></span></span>;
}

export function Workspace() {
  const user = useSession((state) => state.user)!;
  const setSession = useSession((state) => state.setSession);
  const setUser = useSession((state) => state.setUser);
  const navigate = useNavigate();
  const location = useLocation();
  const cache = useQueryClient();
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const active = [...navigation.flatMap((section) => section.items), ...extra]
    .find((entry) => entry.path === location.pathname || entry.path !== '/' && location.pathname.startsWith(entry.path + '/'));
  async function logout() {
    try {
      await api('/auth/logout', { method: 'POST', public: true });
      setSession(null);
      cache.clear();
      navigate('/login', { replace: true });
    } catch (err) { setError(err); }
  }
  async function toggleTheme() {
    try {
      setUser(await api<User>('/users/me', { method: 'PATCH', body: { theme: user.theme === 'dark' ? 'light' : 'dark' } }));
    } catch (err) { setError(err); }
  }
  return <div className="shell">
    {open && <button className="overlay" aria-label="关闭导航" onClick={() => setOpen(false)} />}
    <aside id="workspace-navigation" className={open ? 'sidebar sidebar-open' : 'sidebar'}>
      <Link to="/" className="brand-link" onClick={() => setOpen(false)}><Brand /></Link>
      <nav aria-label="工作区导航">
        {navigation.map((section) => <div className="nav-group" key={section.name}><p>{section.name}</p>
          {section.items.map(({ path, label, icon: Icon }) =>
            <NavLink end={path === '/'} key={path} to={path} onClick={() => setOpen(false)}><Icon size={17} /> {label}</NavLink>)}
        </div>)}
      </nav>
      <div className="sidebar-bottom">{extra.map(({path, label, icon: Icon}) => <NavLink key={path} to={path}
        onClick={() => setOpen(false)}><Icon size={17} />{label}</NavLink>)}
        <Button tone="quiet" onClick={logout}><LogOut size={17} />退出登录</Button>
      </div>
    </aside>
    <div className="shell-main">
      <header className="topbar">
        <div className="crumb"><Button className="mobile-menu" tone="quiet" aria-controls="workspace-navigation"
          aria-expanded={open} aria-label="打开导航" onClick={() => setOpen(!open)}>{open ? <X size={20} /> : <Menu size={20} />}</Button>
          <span className="crumb-base">个人工作区</span><span className="crumb-divider">/</span><strong>{active?.label ?? '页面'}</strong></div>
        <div className="top-actions"><Button className="icon-only" tone="quiet" onClick={toggleTheme} aria-label="切换主题">
          {user.theme === 'dark' ? <Sun size={18}/> : <Moon size={18}/>}</Button>
          <Link to="/notifications" className="button quiet icon-only" aria-label="通知"><Bell size={18}/></Link>
          <Link to="/settings" className="identity"><span>{user.avatar || user.name.slice(0, 1).toUpperCase()}</span>
            <strong>{user.name}</strong><ChevronDown size={14}/></Link></div>
      </header>
      <main className="content"><ErrorLine error={error}/><Outlet /></main>
    </div>
  </div>;
}
