import { cva, type VariantProps } from 'class-variance-authority';
import { clsx } from 'clsx';
import { AlertCircle, Music2 } from 'lucide-react';
import type { ButtonHTMLAttributes, ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { twMerge } from 'tailwind-merge';

const variants = cva('button', { variants: { tone: { primary: 'primary', secondary: 'secondary',
  quiet: 'quiet', danger: 'danger' } }, defaultVariants: { tone: 'secondary' } });
export function Button({ tone, className, ...props }: ButtonHTMLAttributes<HTMLButtonElement> & VariantProps<typeof variants>) {
  return <button type="button" className={twMerge(clsx(variants({ tone }), className))} {...props} />;
}

export function Header({ title, description, actions }: { title: string; description?: string; actions?: ReactNode }) {
  return <header className="page-heading"><div><h1>{title}</h1>{description && <p>{description}</p>}</div>{actions}</header>;
}

export function Panel({ title, note, action, children, className }: {
  title?: string; note?: string; action?: ReactNode; children: ReactNode; className?: string;
}) {
  return <section className={clsx('panel', className)}>
    {(title || action) && <header className="panel-heading"><div>{title && <h2>{title}</h2>}
      {note && <p>{note}</p>}</div>{action}</header>}
    {children}
  </section>;
}

export function Empty({ title, detail, to, label }: { title: string; detail?: string; to?: string; label?: string }) {
  return <div className="empty"><span className="empty-icon"><Music2 size={19} /></span>
    <strong>{title}</strong>{detail && <p>{detail}</p>}
    {to && <Link className="text-link" to={to}>{label ?? '开始导入'}</Link>}
  </div>;
}

export function ErrorLine({ error }: { error: unknown }) {
  if (!error) return null;
  return <div role="alert" className="error"><AlertCircle size={16} />{error instanceof Error ? error.message : '发生错误，请重试'}</div>;
}

export function Loading() {
  return <div className="loading" role="status"><span /> 正在加载</div>;
}

export function Pager({ offset, limit, total, move }: { offset: number; limit: number; total: number; move: (direction: number) => void }) {
  if (total <= limit) return null;
  return <div className="pager"><Button onClick={() => move(-limit)} disabled={offset === 0}>上一页</Button>
    <span>{offset + 1}–{Math.min(offset + limit, total)} / {total}</span>
    <Button onClick={() => move(limit)} disabled={offset + limit >= total}>下一页</Button></div>;
}
