import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Download, ShieldCheck } from 'lucide-react';
import type { FormEvent } from 'react';
import { Button, ErrorLine, Header, Panel } from '../components/ui';
import { api, download } from '../services/api';
import { useSession } from '../stores/session';
import type { User } from '../types/music';

export function SettingsPage() {
  const user = useSession((state) => state.user)!;
  const setUser = useSession((state) => state.setUser);
  const setSession = useSession((state) => state.setSession);
  const cache = useQueryClient();
  const profile = useMutation({
    mutationFn: (body: object) => api<User>('/users/me', {method:'PATCH', body}),
    onSuccess: (value) => {setUser(value); return cache.invalidateQueries();},
  });
  function onSessionEnd() { setSession(null); cache.clear(); }
  const password = useMutation({
    mutationFn: (body: object) => api('/users/me/password', {method:'POST', body}),
    onSuccess: onSessionEnd,
  });
  const remove = useMutation({
    mutationFn: (body: object) => api('/users/me', {method:'DELETE', body}),
    onSuccess: onSessionEnd,
  });
  const exportData = useMutation({mutationFn: () => download('/users/me/export', 'music-account.json')});
  function submit(event: FormEvent<HTMLFormElement>, action: (form: FormData) => void) {
    event.preventDefault(); action(new FormData(event.currentTarget));
  }
  return <><Header title="设置" description="管理账户资料、使用权限和备份。"/>
    <div className="two-grid">
      <Panel title="个人资料">
        <form className="stack" onSubmit={(event) => submit(event, (form) => profile.mutate({
          name: form.get('name'), avatar: form.get('avatar') || null, theme: form.get('theme'),
        }))}>
          <label>电子邮件<input value={user.email} readOnly/></label>
          <label>显示名称<input name="name" required maxLength={100} defaultValue={user.name}/></label>
          <label>头像文字或表情<input name="avatar" maxLength={20} defaultValue={user.avatar ?? ''}/></label>
          <label>主题<select name="theme" key={user.theme} defaultValue={user.theme}><option value="dark">深色</option><option value="light">浅色</option></select></label>
          <Button type="submit" tone="primary" disabled={profile.isPending}>保存资料</Button>
          <ErrorLine error={profile.error}/>{profile.isSuccess && <p role="status" className="success">已保存</p>}
        </form>
      </Panel>
      <Panel title="权限与资料" action={<ShieldCheck size={19}/>}>
        <div className="stack"><label className="check"><input type="checkbox" checked={user.ai_consent}
          disabled={profile.isPending} onChange={(event) => profile.mutate({ ai_consent: event.target.checked })}/>
          允许配置的外部模型处理符合条件的文件与问题</label>
          <p className="muted">此设置可随时关闭。网易云导入和 Spotify 快照不发送至外部模型。</p>
          <Button onClick={() => exportData.mutate()} disabled={exportData.isPending}><Download size={17}/> 导出账户数据</Button>
          <ErrorLine error={exportData.error}/>
        </div>
      </Panel>
      <Panel title="修改密码" note="保存后需要重新登录。">
        <form className="stack" onSubmit={(event) => submit(event, (form) => password.mutate(Object.fromEntries(form)))}>
          <label>当前密码<input name="password" type="password" maxLength={128} required autoComplete="current-password"/></label>
          <label>新密码<input name="new_password" type="password" minLength={12} maxLength={128} required autoComplete="new-password"/></label>
          <Button type="submit" disabled={password.isPending}>更新密码</Button><ErrorLine error={password.error}/>
        </form>
      </Panel>
      <Panel title="删除账户" note="将永久删除账户和工作区中的私人数据。">
        <form className="stack" onSubmit={(event) => submit(event, (form) => {
          if (window.confirm('永久删除这个账户及其私人数据？')) remove.mutate(Object.fromEntries(form));
        })}>
          <label>确认当前密码<input name="password" type="password" maxLength={128} required autoComplete="current-password"/></label>
          <Button type="submit" tone="danger" disabled={remove.isPending}>永久删除账户</Button><ErrorLine error={remove.error}/>
        </form>
      </Panel>
    </div></>;
}
