import { create } from 'zustand';
import type { Session, User } from '../types/music';

type State = { access: string | null; user: User | null; ready: boolean;
  setSession: (session: Session | null) => void; setUser: (user: User) => void };
export const useSession = create<State>((set) => ({
  access: null, user: null, ready: false,
  setSession: (session) => set({
    access: session?.access_token ?? null, user: session?.user ?? null, ready: true,
  }),
  setUser: (user) => set({ user }),
}));
