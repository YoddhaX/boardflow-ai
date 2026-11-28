"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, ProjectMetadata } from "@/services/api";

const CACHE_TTL_MS = 2500;
const POLL_INTERVAL_MS = 4000;

interface CacheEntry<T> {
  data: T;
  ts: number;
}

const inflight = new Map<string, Promise<unknown>>();
let listCache: CacheEntry<ProjectMetadata[]> | null = null;
const projectCache = new Map<string, CacheEntry<ProjectMetadata>>();

export function invalidateProjectCache(projectId?: string) {
  listCache = null;
  if (projectId) {
    projectCache.delete(projectId);
  } else {
    projectCache.clear();
  }
}

export async function fetchProjectsDeduped(force = false): Promise<ProjectMetadata[]> {
  const now = Date.now();
  if (!force && listCache && now - listCache.ts < CACHE_TTL_MS) {
    return listCache.data;
  }
  const key = "GET:/api/projects";
  const existing = inflight.get(key) as Promise<ProjectMetadata[]> | undefined;
  if (existing) {
    return existing;
  }

  const req = api
    .listProjects()
    .then((data) => {
      listCache = { data, ts: Date.now() };
      for (const p of data) {
        projectCache.set(p.project_id, { data: p, ts: Date.now() });
      }
      return data;
    })
    .finally(() => {
      inflight.delete(key);
    });

  inflight.set(key, req);
  return req;
}

export async function fetchProjectDeduped(
  projectId: string,
  force = false
): Promise<ProjectMetadata> {
  const now = Date.now();
  const cached = projectCache.get(projectId);
  if (!force && cached && now - cached.ts < CACHE_TTL_MS) {
    return cached.data;
  }

  const key = `GET:/api/projects/${projectId}`;
  const existing = inflight.get(key) as Promise<ProjectMetadata> | undefined;
  if (existing) {
    return existing;
  }

  const req = api
    .getProject(projectId)
    .then((data) => {
      projectCache.set(projectId, { data, ts: Date.now() });
      return data;
    })
    .finally(() => {
      inflight.delete(key);
    });

  inflight.set(key, req);
  return req;
}

export function useProjects() {
  const [projects, setProjects] = useState<ProjectMetadata[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const mountedRef = useRef(true);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const refresh = useCallback(async (force = false) => {
    setError(null);
    try {
      const data = await fetchProjectsDeduped(force);
      if (mountedRef.current) {
        setProjects(data);
      }
    } catch (e) {
      if (mountedRef.current) {
        setError(e instanceof Error ? e.message : "Failed to load projects");
      }
    } finally {
      if (mountedRef.current) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    refresh(false);
    return () => {
      mountedRef.current = false;
      if (timerRef.current) {
        clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    };
  }, [refresh]);

  // Poll ONLY while at least one project is actively PROCESSING
  useEffect(() => {
    const hasProcessing = projects.some((p) => p.status === "PROCESSING");
    if (!hasProcessing) {
      if (timerRef.current) {
        clearTimeout(timerRef.current);
        timerRef.current = null;
      }
      return;
    }

    timerRef.current = setTimeout(() => {
      refresh(true);
    }, POLL_INTERVAL_MS);

    return () => {
      if (timerRef.current) {
        clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    };
  }, [projects, refresh]);

  return { projects, setProjects, loading, error, setError, refresh };
}

export function useProject(projectId: string) {
  const [project, setProject] = useState<ProjectMetadata | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const mountedRef = useRef(true);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const refresh = useCallback(
    async (force = false) => {
      setError(null);
      try {
        const data = await fetchProjectDeduped(projectId, force);
        if (mountedRef.current) {
          setProject(data);
        }
      } catch (e) {
        if (mountedRef.current) {
          setError(e instanceof Error ? e.message : "Failed to load project");
        }
      } finally {
        if (mountedRef.current) {
          setLoading(false);
        }
      }
    },
    [projectId]
  );

  useEffect(() => {
    mountedRef.current = true;
    refresh(false);
    return () => {
      mountedRef.current = false;
      if (timerRef.current) {
        clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    };
  }, [refresh]);

  // Poll ONLY while this project's status is PROCESSING
  useEffect(() => {
    if (project?.status !== "PROCESSING") {
      if (timerRef.current) {
        clearTimeout(timerRef.current);
        timerRef.current = null;
      }
      return;
    }

    timerRef.current = setTimeout(() => {
      refresh(true);
    }, POLL_INTERVAL_MS);

    return () => {
      if (timerRef.current) {
        clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    };
  }, [project?.status, refresh]);

  return { project, setProject, loading, error, setError, refresh };
}
