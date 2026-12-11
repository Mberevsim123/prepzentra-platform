/** Recruitment updates service (free editorial content, kept separate from paid materials). */

import { apiRequest } from "@/lib/api/client";
import type { Job, JobQuery, Page, Ref } from "@/lib/api/types";

export async function listJobs(query: JobQuery = {}): Promise<Page<Job>> {
  return apiRequest<Page<Job>>("/jobs", { query: { ...query }, next: { revalidate: 120 } });
}

export async function getJob(slug: string): Promise<Job | null> {
  try {
    return await apiRequest<Job>(`/jobs/${encodeURIComponent(slug)}`, { next: { revalidate: 120 } });
  } catch (error) {
    if ((error as { status?: number }).status === 404) return null;
    throw error;
  }
}

export async function listJobCategories(): Promise<Ref[]> {
  return apiRequest<Ref[]>("/job-categories", { next: { revalidate: 3600 } });
}
