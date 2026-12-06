import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MotionConfig } from 'framer-motion';
import { lazy, Suspense, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Link, Navigate, Route, Routes } from 'react-router-dom';
import { Button, ErrorLine, Loading } from './components/ui';
import { Workspace } from './layouts/Workspace';
import { Auth } from './pages/Auth';
import { ApiError, refreshSession } from './services/api';
import { useSession } from './stores/session';
import './styles.css';

const Dashboard = lazy(() => import('./pages/Dashboard').then((page) => ({default: page.Dashboard})));
const AnalyticsPage = lazy(() => import('./pages/Analytics').then((page) => ({default: page.AnalyticsPage})));
const Analyst = lazy(() => import('./pages/Analyst').then((page) => ({default: page.Analyst})));
const Discovery = lazy(() => import('./pages/Discovery').then((page) => ({default: page.Discovery})));
const ImportPage = lazy(() => import('./pages/Import').then((page) => ({default: page.ImportPage})));
const CollectionEntities = lazy(() => import('./pages/Library').then((page) => ({default: page.CollectionEntities})));
const EntityTracks = lazy(() => import('./pages/Library').then((page) => ({default: page.EntityTracks})));
const Library = lazy(() => import('./pages/Library').then((page) => ({default: page.Library})));
const Notifications = lazy(() => import('./pages/Playlists').then((page) => ({default: page.Notifications})));
const PlaylistPage = lazy(() => import('./pages/Playlists').then((page) => ({default: page.PlaylistPage})));
const Playlists = lazy(() => import('./pages/Playlists').then((page) => ({default: page.Playlists})));
const Research = lazy(() => import('./pages/Research').then((page) => ({default: page.Research})));
const SettingsPage = lazy(() => import('./pages/Settings').then((page) => ({default: page.SettingsPage})));

const cache = new QueryClient({ defaultOptions: { queries: { staleTime: 15_000,
  retry: (failureCount, error) => failureCount < 1 && (!(error instanceof ApiError) || error.status >= 500),
  refetchOnWindowFocus: false } } });

function App() {
  const user = useSession((state) => state.user);
  const ready = useSession((state) => state.ready);
  const [bootError, setBootError] = useState<unknown>(null);
  function initialize() {
    setBootError(null);
    void refreshSession().catch(setBootError);
  }
  useEffect(() => { void refreshSession().catch(setBootError); }, []);
  useEffect(() => { document.documentElement.dataset.theme = user?.theme ?? 'dark'; }, [user?.theme]);
  if (!ready) return <main className="launch">
    {bootError ? <><ErrorLine error={bootError}/><Button onClick={initialize}>重试</Button></> : <Loading/>}</main>;
  return <Suspense fallback={<main className="launch"><Loading/></main>}><Routes>
    <Route path="/login" element={<Auth register={false}/>}/>
    <Route path="/register" element={<Auth register/>}/>
    <Route element={user ? <Workspace/> : <Navigate to="/login" replace/>}>
      <Route index element={<Dashboard/>}/>
      <Route path="music" element={<Library/>}/>
      <Route path="playlists" element={<Playlists/>}/>
      <Route path="playlists/:id" element={<PlaylistPage/>}/>
      <Route path="discovery" element={<Discovery/>}/>
      <Route path="analytics" element={<AnalyticsPage/>}/>
      <Route path="artists" element={<CollectionEntities key="artists" kind="artists"/>}/>
      <Route path="artists/:id" element={<EntityTracks key="artists" kind="artists"/>}/>
      <Route path="albums" element={<CollectionEntities key="albums" kind="albums"/>}/>
      <Route path="albums/:id" element={<EntityTracks key="albums" kind="albums"/>}/>
      <Route path="analyst" element={<Analyst/>}/>
      <Route path="research" element={<Research/>}/>
      <Route path="netease" element={<ImportPage key="netease" source="netease"/>}/>
      <Route path="import" element={<ImportPage key="local" source="local"/>}/>
      <Route path="candidates" element={<ImportPage key="candidate" source="candidate"/>}/>
      <Route path="sga" element={<ImportPage key="sga" source="spotify_snapshot"/>}/>
      <Route path="notifications" element={<Notifications/>}/>
      <Route path="settings" element={<SettingsPage/>}/>
      <Route path="*" element={<section className="panel"><h1>页面不存在</h1><Link className="text-link" to="/">返回总览</Link></section>}/>
    </Route>
  </Routes></Suspense>;
}

createRoot(document.getElementById('root')!).render(
  <QueryClientProvider client={cache}><MotionConfig reducedMotion="user"><BrowserRouter><App/></BrowserRouter></MotionConfig></QueryClientProvider>,
);
