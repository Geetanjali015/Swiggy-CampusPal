import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { Campus, User } from "@/lib/types";
import { useAuth } from "@/store/auth";

export function useMe() {
  const token = useAuth((s) => s.token);
  const setUser = useAuth((s) => s.setUser);
  return useQuery({
    queryKey: ["me"],
    enabled: !!token,
    queryFn: async () => {
      const u = await api<User>("/api/me");
      setUser(u);
      return u;
    },
  });
}

export function useCampuses() {
  return useQuery({ queryKey: ["campuses"], queryFn: () => api<Campus[]>("/api/campuses"), staleTime: 5 * 60_000 });
}
