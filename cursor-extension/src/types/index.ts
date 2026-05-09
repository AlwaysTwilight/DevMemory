export interface ChangeEvent {
  id: string;
  event_type: string;
  file_path: string;
  element_name: string | null;
  description: string;
  before_signature: string | null;
  after_signature: string | null;
  is_breaking: boolean;
}

export interface CommitAnalysis {
  id: string;
  commit_sha: string;
  author_name: string;
  author_email: string;
  commit_message: string;
  branch: string;
  summary: string | null;
  change_type: string | null;
  is_breaking: boolean;
  impact_score: number;
  affected_areas: string[];
  migration_notes: string | null;
  api_changes: APIChange[];
  tags: string[];
  changed_files: string[];
  change_events: ChangeEvent[];
  created_at: string;
}

export interface APIChange {
  endpoint: string;
  change: string;
  before: unknown;
  after: unknown;
}

export interface FileContextResponse {
  file_path: string;
  project_id: string;
  recent_changes: CommitAnalysis[];
  related_changes: CommitAnalysis[];
  dependents_affected: string[];
}

export interface DeveloperContextResponse {
  developer_email: string;
  project_id: string;
  relevant_changes: CommitAnalysis[];
  breaking_changes: CommitAnalysis[];
  migration_needed: string[];
}

export interface ImpactAnalysis {
  commit_sha: string;
  directly_affected_files: string[];
  transitively_affected_files: string[];
  affected_developers: string[];
  is_breaking: boolean;
  migration_notes: string | null;
}

export interface NotificationMessage {
  type: 'COMMIT_ANALYZED' | 'CONNECTED' | 'pong' | 'heartbeat';
  project_id?: string;
  recipients?: string[];
  message?: string;
  data?: {
    commit_sha: string;
    author_name: string;
    summary: string;
    change_type: string;
    is_breaking: boolean;
    impact_score: number;
    affected_areas: string[];
    migration_notes: string | null;
    tags: string[];
    changed_files: string[];
  };
}

export interface DevMemoryConfig {
  serverUrl: string;
  projectId: string;
  developerEmail: string;
}
