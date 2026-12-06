import { useQuery } from '@tanstack/react-query';
import { api } from '../services/api';
import { useSession } from '../stores/session';

export function useData<T>(path: string, enabled = true) {
  const user = useSession((state) => state.user?.id);
  return useQuery({
    queryKey: [user, path],
    queryFn: ({ signal }) => api<T>(path, { signal }),
    enabled: Boolean(user) && enabled,
  });
}
