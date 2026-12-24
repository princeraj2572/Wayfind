"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch, jsonBody } from "./api";
import { streamAsk } from "./ask";
import type { AskSource, Doc, IndexStatus, Me, Member, Period, Role, Space, SpaceAnalytics } from "./types";

export const qk = {
  me: ["me"] as const,
  spaces: ["spaces"] as const,
  docs: (spaceId: number) => ["docs", spaceId] as const,
  doc: (docId: number) => ["doc", docId] as const,
  members: (spaceId: number) => ["members", spaceId] as const,
  analytics: (spaceId: number, days: number) => ["analytics", spaceId, days] as const,
};

export function indexPollDelay(status: IndexStatus | undefined, poll: boolean, ms = 2000): number | false {
  return status === "pending" && poll ? ms : false;
}

/** Keep refreshing the list only for documents that were saved recently (a lost task must not poll forever). */
export function hasFreshPending(docs: Doc[] | undefined, now: Date = new Date()): boolean {
  return (docs ?? []).some(
    (d) => d.index_status === "pending" && now.getTime() - new Date(d.updated_at).getTime() < 120_000,
  );
}

export const useMe = () => useQuery({ queryKey: qk.me, queryFn: () => apiFetch<Me>("/auth/me") });

export const useSpaces = () => useQuery({ queryKey: qk.spaces, queryFn: () => apiFetch<Space[]>("/spaces") });

export const useDocuments = (spaceId: number) =>
  useQuery({
    queryKey: qk.docs(spaceId),
    queryFn: () => apiFetch<Doc[]>(`/spaces/${spaceId}/documents`),
    refetchInterval: (query) => (hasFreshPending(query.state.data) ? 3000 : false),
  });

/** Identifies one save of one document; a new save (new updated_at) gives a new key. */
export const docKey = (doc: Doc) => `${doc.id}:${doc.updated_at}`;

/**
 * Polls while the document is pending. `stuckFor` is the docKey of a save that has been pending too long:
 * polling stops for that save only, and resumes automatically for the next save.
 */
export function useDocument(
  docId: number | null,
  opts: { poll?: boolean; pollMs?: number; stuckFor?: string | null } = {},
) {
  const { poll = true, pollMs = 2000, stuckFor = null } = opts;
  return useQuery({
    queryKey: qk.doc(docId ?? -1),
    queryFn: () => apiFetch<Doc>(`/documents/${docId}`),
    enabled: docId !== null,
    refetchInterval: (query) => {
      const doc = query.state.data;
      const stuck = doc !== undefined && stuckFor === docKey(doc);
      return indexPollDelay(doc?.index_status, poll && !stuck, pollMs);
    },
  });
}

export function useCreateSpace() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (name: string) => apiFetch<Space>("/spaces", { method: "POST", body: jsonBody({ name }) }),
    onSuccess: () => client.invalidateQueries({ queryKey: qk.spaces }),
  });
}

interface AskInput {
  question: string;
  spaceId: number | null;
  previous: string[];
  onProgress: (sources: AskSource[], text: string) => void;
}

export function useAsk() {
  return useMutation({
    mutationFn: ({ question, spaceId, previous, onProgress }: AskInput) =>
      streamAsk(
        { question, previous_questions: previous, space_ids: spaceId === null ? undefined : [spaceId] },
        onProgress,
      ),
  });
}

type DocInput = { title: string; body_md: string };

export function useCreateDoc(spaceId: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: DocInput) =>
      apiFetch<Doc>(`/spaces/${spaceId}/documents`, { method: "POST", body: jsonBody(input) }),
    onSuccess: (doc) => {
      client.setQueryData(qk.doc(doc.id), doc);
      return client.invalidateQueries({ queryKey: qk.docs(spaceId) });
    },
  });
}

export function useSaveDoc(docId: number, spaceId: number) {
  const client = useQueryClient();
  return useMutation({
    // base_updated_at makes the server refuse the save (409) if the document changed since that version.
    mutationFn: (input: DocInput & { base_updated_at?: string }) =>
      apiFetch<Doc>(`/documents/${docId}`, { method: "PUT", body: jsonBody(input) }),
    onSuccess: (doc) => {
      client.setQueryData(qk.doc(docId), doc);
      return client.invalidateQueries({ queryKey: qk.docs(spaceId) });
    },
  });
}

export function useDeleteDoc(docId: number, spaceId: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => apiFetch<void>(`/documents/${docId}`, { method: "DELETE" }),
    onSuccess: () => {
      client.removeQueries({ queryKey: qk.doc(docId) });
      void client.invalidateQueries({ queryKey: qk.docs(spaceId) });
    },
  });
}

export function useUploadDoc(spaceId: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return apiFetch<Doc>(`/spaces/${spaceId}/documents/upload`, { method: "POST", body: form });
    },
    onSuccess: () => client.invalidateQueries({ queryKey: qk.docs(spaceId) }),
  });
}

export const useMembers = (spaceId: number) =>
  useQuery({
    queryKey: qk.members(spaceId),
    queryFn: () => apiFetch<Member[]>(`/spaces/${spaceId}/members`),
    retry: false,
  });

export function useSetMemberRole(spaceId: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: { email: string; role: Role }) =>
      apiFetch<{ user_id: number; email: string; role: Role }>(`/spaces/${spaceId}/members`, {
        method: "PUT",
        body: jsonBody(input),
      }),
    onSuccess: (member) => {
      // Show the new role at once; the refetch below then confirms it.
      client.setQueryData<Member[]>(qk.members(spaceId), (old) => {
        if (!old) return old;
        return old.some((m) => m.user_id === member.user_id)
          ? old.map((m) => (m.user_id === member.user_id ? { ...m, role: member.role } : m))
          : [...old, member];
      });
      void client.invalidateQueries({ queryKey: qk.members(spaceId) });
      void client.invalidateQueries({ queryKey: qk.spaces });
    },
  });
}

export function useRemoveMember(spaceId: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (userId: number) => apiFetch<void>(`/spaces/${spaceId}/members/${userId}`, { method: "DELETE" }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: qk.members(spaceId) });
      void client.invalidateQueries({ queryKey: qk.spaces });
    },
  });
}

export const useSpaceAnalytics = (spaceId: number, days: Period, enabled = true) =>
  useQuery({
    queryKey: qk.analytics(spaceId, days),
    queryFn: () => apiFetch<SpaceAnalytics>(`/spaces/${spaceId}/analytics?days=${days}`),
    enabled,
    retry: false,
    placeholderData: keepPreviousData,
  });
